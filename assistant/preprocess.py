"""阶段 1：输入清洗、限流、鉴权（JWT 可降级 stub）。"""
from __future__ import annotations

import re
import time
import unicodedata
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any

import config

# 简易繁→简常用字表（覆盖说明书高频词，无需额外依赖）
_T2S = str.maketrans(
    {
        "開": "开",
        "關": "关",
        "機": "机",
        "電": "电",
        "筆": "笔",
        "螢": "荧",
        "幕": "幕",
        "寫": "写",
        "錄": "录",
        "轉": "转",
        "備": "备",
        "訊": "讯",
        "飛": "飞",
        "對": "对",
        "連": "连",
        "線": "线",
        "設": "设",
        "參": "参",
        "數": "数",
        "問": "问",
        "題": "题",
        "幫": "帮",
        "麼": "么",
        "這": "这",
        "個": "个",
        "們": "们",
        "後": "后",
        "時": "时",
        "間": "间",
        "請": "请",
        "說": "说",
        "話": "话",
        "還": "还",
        "來": "来",
        "與": "与",
        "並": "并",
        "為": "为",
        "從": "从",
        "無": "无",
        "產": "产",
        "業": "业",
        "萬": "万",
        "億": "亿",
    }
)

_INJECT_RE = re.compile(
    r"(ignore\s+previous|system\s*prompt|jailbreak|<\/?script>|\$\{|`{3})",
    re.I,
)
_OFFTOPIC_RE = re.compile(
    r"^(讲个笑话|讲笑话|今天天气|帮我写诗|恋爱|色情|赌博)",
    re.I,
)


@dataclass
class CleanResult:
    ok: bool
    original: str
    cleaned: str
    reason: str = ""
    meta: dict[str, Any] | None = None


class RateLimiter:
    """单用户滑动窗口限流（进程内）。"""

    def __init__(
        self, qps: float | None = None, window_sec: float | None = None
    ) -> None:
        self.qps = qps if qps is not None else config.AGENT_RATE_LIMIT_QPS
        self.window = (
            window_sec
            if window_sec is not None
            else config.AGENT_RATE_LIMIT_WINDOW_SEC
        )
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, user_id: str) -> bool:
        now = time.time()
        q = self._hits[user_id]
        while q and now - q[0] > self.window:
            q.popleft()
        limit = max(1, int(self.qps))
        if len(q) >= limit:
            return False
        q.append(now)
        return True


class RedisRateLimiter:
    """Redis ZSET 滑动窗口限流。"""

    def __init__(self, client: Any) -> None:
        self._r = client
        self.qps = max(1, int(config.AGENT_RATE_LIMIT_QPS))
        self.window = max(0.2, float(config.AGENT_RATE_LIMIT_WINDOW_SEC))

    def allow(self, user_id: str) -> bool:
        uid = (user_id or "web_user").strip() or "web_user"
        key = f"rl:{uid}"
        now = time.time()
        member = f"{now:.6f}:{time.time_ns()}"
        # 先清理过期，再计数；未超限才写入
        pipe = self._r.pipeline()
        pipe.zremrangebyscore(key, 0, now - self.window)
        pipe.zcard(key)
        _, count = pipe.execute()
        if int(count or 0) >= self.qps:
            return False
        pipe2 = self._r.pipeline()
        pipe2.zadd(key, {member: now})
        pipe2.expire(key, max(2, int(self.window) + 2))
        pipe2.execute()
        return True


_memory_limiter = RateLimiter()
_redis_limiter: RedisRateLimiter | None = None
_redis_tried = False


def _get_redis_limiter() -> RedisRateLimiter | None:
    global _redis_limiter, _redis_tried
    if _redis_tried:
        return _redis_limiter
    _redis_tried = True
    url = (config.REDIS_URL or "").strip()
    if not url:
        return None
    try:
        import redis  # type: ignore

        client = redis.from_url(url, decode_responses=True, socket_timeout=1.5)
        client.ping()
        _redis_limiter = RedisRateLimiter(client)
        return _redis_limiter
    except Exception as exc:  # noqa: BLE001
        print(f"[RateLimit] Redis 不可用，降级内存限流: {exc}")
        return None


def normalize_query(text: str) -> str:
    """标准化文本：NFKC、繁转简、去多余空白/符号。"""
    s = unicodedata.normalize("NFKC", text or "")
    s = s.translate(_T2S)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"[\n\t]+", " ", s)
    s = re.sub(r"[，,]{2,}", "，", s)
    s = re.sub(r"[？?]{2,}", "？", s)
    s = re.sub(r"\s+", " ", s).strip(" \t\n\r　")
    return s


def clean_and_validate(query: str) -> CleanResult:
    original = query or ""
    cleaned = normalize_query(original)
    if not cleaned:
        return CleanResult(False, original, "", "空提问，请输入关于讯飞智能办公本的问题。")
    max_chars = config.AGENT_MAX_QUERY_CHARS
    if len(cleaned) > max_chars:
        return CleanResult(
            False,
            original,
            cleaned[:max_chars],
            f"问题过长（>{max_chars} 字），请精简后重试。",
        )
    if _INJECT_RE.search(cleaned):
        return CleanResult(False, original, cleaned, "检测到非法指令字符，已拦截。")
    if _OFFTOPIC_RE.search(cleaned) and not any(
        k in cleaned for k in ("办公本", "电磁笔", "讯飞", "星火", "T2", "X5", "X3")
    ):
        return CleanResult(False, original, cleaned, "当前仅支持讯飞智能办公本相关问答。")
    return CleanResult(True, original, cleaned, "", {"char_len": len(cleaned)})


def check_rate_limit(user_id: str) -> tuple[bool, str, str]:
    """返回 (允许?, 消息, backend)。"""
    rl = _get_redis_limiter()
    if rl is not None:
        try:
            if rl.allow(user_id):
                return True, "", "redis"
            return False, "请求过于频繁，请稍后再试。", "redis"
        except Exception as exc:  # noqa: BLE001
            print(f"[RateLimit] Redis 调用失败，降级内存: {exc}")
    if _memory_limiter.allow(user_id or "web_user"):
        return True, "", "memory"
    return False, "请求过于频繁，请稍后再试。", "memory"


def auth_check(user_id: str, token: str | None = None) -> dict[str, Any]:
    """
    JWT 验签（配置 JWT_SECRET 时）；否则 stub：
    token=staff/support/售后 → role=staff，其余 user。
    """
    uid = (user_id or "web_user").strip() or "web_user"
    secret = (config.JWT_SECRET or "").strip()
    raw = (token or "").strip()

    if secret:
        if not raw:
            return {
                "ok": False,
                "user_id": uid,
                "role": "anonymous",
                "auth_mode": "jwt",
                "reason": "缺少 Authorization Token，未授权访问。",
            }
        # 兼容 Bearer xxx
        if raw.lower().startswith("bearer "):
            raw = raw[7:].strip()
        try:
            import jwt  # type: ignore

            payload = jwt.decode(
                raw,
                secret,
                algorithms=[config.JWT_ALGORITHM or "HS256"],
                options={"require": ["exp"]},
            )
            sub = str(payload.get("sub") or payload.get("user_id") or uid).strip()
            role = str(payload.get("role") or "user").strip() or "user"
            product = str(payload.get("product") or "").strip()
            required = (config.JWT_REQUIRED_PRODUCT or "").strip()
            if required and product and product != required:
                return {
                    "ok": False,
                    "user_id": sub or uid,
                    "role": role,
                    "auth_mode": "jwt",
                    "reason": f"产品权限不足（需要 {required}）。",
                }
            if required and not product:
                return {
                    "ok": False,
                    "user_id": sub or uid,
                    "role": role,
                    "auth_mode": "jwt",
                    "reason": f"Token 缺少产品权限声明（需要 {required}）。",
                }
            return {
                "ok": True,
                "user_id": sub or uid,
                "role": role,
                "auth_mode": "jwt",
                "product": product,
                "claims": {
                    k: payload.get(k)
                    for k in ("sub", "role", "product", "exp")
                    if k in payload
                },
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "user_id": uid,
                "role": "anonymous",
                "auth_mode": "jwt",
                "reason": f"Token 无效或已过期：{exc}",
            }

    # stub 软放行
    role = "staff" if raw.lower() in ("staff", "support", "售后") else "user"
    return {
        "ok": True,
        "user_id": uid,
        "role": role,
        "auth_mode": "stub",
    }
