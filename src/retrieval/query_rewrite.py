"""DeepSeek：Query 重写 + 多拓展查询。"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from src.llm.deepseek import DeepSeekError, chat_json

_REWRITE_SYSTEM = """你是讯飞智能办公本知识库的检索优化助手。
任务：将用户问题改写成适合产品说明书检索的中文查询，并给出若干同义拓展查询。
约束：
1. rewrite：一条标准检索问句，保留机型（T2/Air3/X5/X3）、功能名，去掉口语与废话；
2. expansions：至多 {n} 条拓展，覆盖同义说法、部件名、场景词；
3. 不要回答问题本身，只做检索改写；
4. 严格输出 JSON：{{"rewrite":"...","expansions":["...","..."]}}"""


def _rule_rewrite(query: str) -> dict[str, Any]:
    q = re.sub(r"\s+", " ", (query or "").strip())
    q = re.sub(r"^(请问|你好|帮我|想问一下|麻烦)", "", q).strip(" ，,。?")
    if not q:
        q = query.strip()
    expansions = []
    if "客服" in q or "售后" in q:
        expansions.append("售后服务 客服电话 退换货")
    if "开机" in q or "电源" in q:
        expansions.append("电源键 开机 关机 充电")
    if "同屏" in q:
        expansions.append("投屏 同屏 连接电脑")
    return {"rewrite": q or query, "expansions": expansions[: config.RETRIEVAL_EXPAND_N]}


def rewrite_and_expand(
    query: str,
    *,
    expand_n: int | None = None,
    history_text: str = "",
) -> dict[str, Any]:
    """返回 {rewrite, expansions, used_llm}。

    history_text：滑动窗口对话摘要，用于消歧（指代、机型、上一轮主题）。
    """
    q = (query or "").strip()
    if not q:
        return {"rewrite": "", "expansions": [], "used_llm": False}

    n = expand_n if expand_n is not None else config.RETRIEVAL_EXPAND_N
    if not config.RETRIEVAL_ENABLE_REWRITE and not config.RETRIEVAL_ENABLE_MULTI_QUERY:
        return {"rewrite": q, "expansions": [], "used_llm": False}

    hist = (history_text or "").strip()
    user_content = f"用户问题：{q}"
    if hist:
        user_content = (
            f"最近对话摘要（仅用于消歧，不要把闲聊写进检索句）：\n{hist[:280]}\n\n"
            f"用户当前问题：{q}"
        )

    try:
        obj = chat_json(
            [
                {
                    "role": "system",
                    "content": _REWRITE_SYSTEM.format(n=max(1, n)),
                },
                {"role": "user", "content": user_content},
            ]
        )
        rewrite = str(obj.get("rewrite") or q).strip() or q
        expansions_raw = obj.get("expansions") or []
        expansions: list[str] = []
        seen = {rewrite.lower()}
        for item in expansions_raw:
            s = str(item).strip()
            if not s or s.lower() in seen:
                continue
            seen.add(s.lower())
            expansions.append(s)
            if len(expansions) >= n:
                break
        if not config.RETRIEVAL_ENABLE_MULTI_QUERY:
            expansions = []
        if not config.RETRIEVAL_ENABLE_REWRITE:
            rewrite = q
        return {"rewrite": rewrite, "expansions": expansions, "used_llm": True}
    except DeepSeekError as exc:
        print(f"[Retrieval] Query 重写降级：{exc}")
        fallback = _rule_rewrite(q)
        fallback["used_llm"] = False
        if not config.RETRIEVAL_ENABLE_MULTI_QUERY:
            fallback["expansions"] = []
        return fallback
