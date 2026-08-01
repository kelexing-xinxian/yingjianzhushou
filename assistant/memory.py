"""Memory：滑动窗口会话（Redis 优先）+ 澄清挂起态 + 用户笔记/统计。"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import config


@dataclass
class ChatTurn:
    role: str
    content: str
    ts: float = field(default_factory=time.time)
    meta: dict[str, Any] = field(default_factory=dict)


def _redis_client() -> Any | None:
    url = (config.REDIS_URL or "").strip()
    if not url:
        return None
    try:
        import redis  # type: ignore

        client = redis.from_url(url, decode_responses=True, socket_timeout=1.5)
        client.ping()
        return client
    except Exception as exc:  # noqa: BLE001
        print(f"[Memory] Redis 不可用，降级内存: {exc}")
        return None


class UserMemory:
    def __init__(self, root: Path | None = None, max_turns: int | None = None):
        self.root = Path(root or (config.ROOT / "data" / "assistant"))
        self.root.mkdir(parents=True, exist_ok=True)
        window = max_turns if max_turns is not None else config.AGENT_CHAT_WINDOW
        self.max_turns = max(2, int(window) * 2)
        self._sessions: dict[str, list[ChatTurn]] = {}
        self._clarify: dict[str, dict[str, Any]] = {}
        self._redis = _redis_client()
        self.backend = "redis" if self._redis is not None else "memory"

    def _user_dir(self, user_id: str) -> Path:
        d = self.root / user_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def ensure_user(self, user_id: str) -> Path:
        d = self._user_dir(user_id)
        stats_path = d / "stats.json"
        if not stats_path.exists():
            self._write_json(
                stats_path,
                {
                    "user_id": user_id,
                    "doc_count": 0,
                    "chunk_count": 0,
                    "qa_count": 0,
                    "note_count": 0,
                    "last_active": "",
                    "last_load_seconds": 0.0,
                },
            )
        notes = d / "notes.jsonl"
        if not notes.exists():
            notes.write_text("", encoding="utf-8")
        return d

    def _write_json(self, path: Path, data: dict) -> None:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _read_json(self, path: Path) -> dict:
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def touch(self, user_id: str, **inc: Any) -> dict:
        self.ensure_user(user_id)
        path = self._user_dir(user_id) / "stats.json"
        stats = self._read_json(path)
        for k, v in inc.items():
            if isinstance(v, (int, float)) and k in stats and isinstance(stats[k], (int, float)):
                stats[k] = stats[k] + v
            else:
                stats[k] = v
        stats["last_active"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self._write_json(path, stats)
        return stats

    def get_stats(self, user_id: str) -> dict:
        self.ensure_user(user_id)
        return self._read_json(self._user_dir(user_id) / "stats.json")

    def add_note(self, user_id: str, content: str) -> dict:
        self.ensure_user(user_id)
        line = {
            "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "content": content.strip(),
        }
        path = self._user_dir(user_id) / "notes.jsonl"
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
        stats = self.touch(user_id, note_count=1)
        return {"note": line, "stats": stats}

    def list_notes(self, user_id: str, limit: int = 50) -> list[dict]:
        self.ensure_user(user_id)
        path = self._user_dir(user_id) / "notes.jsonl"
        rows: list[dict] = []
        if not path.exists():
            return rows
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
        return rows[-limit:]

    def _session_key(self, user_id: str, session_id: str | None = None) -> str:
        uid = (user_id or "web_user").strip() or "web_user"
        sid = (session_id or "").strip()
        return f"{uid}::{sid}" if sid else uid

    def _chat_redis_key(self, user_id: str, session_id: str | None = None) -> str:
        return f"chat:{self._session_key(user_id, session_id)}"

    def _clarify_redis_key(self, user_id: str, session_id: str | None = None) -> str:
        return f"clarify:{self._session_key(user_id, session_id)}"

    def append_chat(
        self,
        user_id: str,
        role: str,
        content: str,
        meta: dict[str, Any] | None = None,
        *,
        session_id: str | None = None,
    ) -> None:
        turn = ChatTurn(role=role, content=content, meta=meta or {})
        key = self._session_key(user_id, session_id)
        hist = self._sessions.setdefault(key, [])
        hist.append(turn)
        if len(hist) > self.max_turns:
            self._sessions[key] = hist[-self.max_turns :]

        if self._redis is not None:
            try:
                rkey = self._chat_redis_key(user_id, session_id)
                payload = json.dumps(
                    {
                        "role": turn.role,
                        "content": turn.content,
                        "ts": turn.ts,
                        "meta": turn.meta,
                    },
                    ensure_ascii=False,
                )
                pipe = self._redis.pipeline()
                pipe.rpush(rkey, payload)
                pipe.ltrim(rkey, -self.max_turns, -1)
                pipe.expire(rkey, max(60, int(config.CHAT_MEMORY_TTL_SEC)))
                pipe.execute()
            except Exception as exc:  # noqa: BLE001
                print(f"[Memory] Redis append_chat 失败: {exc}")

    def get_chat(self, user_id: str, *, session_id: str | None = None) -> list[dict]:
        if self._redis is not None:
            try:
                rkey = self._chat_redis_key(user_id, session_id)
                rows = self._redis.lrange(rkey, 0, -1) or []
                out: list[dict] = []
                for raw in rows:
                    try:
                        obj = json.loads(raw)
                        out.append(
                            {
                                "role": obj.get("role") or "user",
                                "content": obj.get("content") or "",
                                "meta": obj.get("meta") or {},
                            }
                        )
                    except json.JSONDecodeError:
                        continue
                if out:
                    return out
            except Exception as exc:  # noqa: BLE001
                print(f"[Memory] Redis get_chat 失败: {exc}")

        key = self._session_key(user_id, session_id)
        return [
            {"role": t.role, "content": t.content, "meta": t.meta}
            for t in self._sessions.get(key, [])
        ]

    def window_rounds(self, user_id: str, *, session_id: str | None = None) -> int:
        """当前会话已完成的问答轮数（不含正在进行的本轮）。"""
        n = len(self.get_chat(user_id, session_id=session_id))
        return n // 2

    def format_history_for_prompt(
        self, user_id: str, max_chars: int = 1200, *, session_id: str | None = None
    ) -> str:
        turns = self.get_chat(user_id, session_id=session_id)
        if not turns:
            return ""
        lines: list[str] = []
        for t in turns:
            role = "用户" if t["role"] == "user" else "助手"
            content = (t.get("content") or "").strip()
            if len(content) > 200:
                content = content[:200] + "…"
            lines.append(f"{role}：{content}")
        text = "\n".join(lines)
        if len(text) > max_chars:
            text = "…\n" + text[-max_chars:]
        return text

    def clear_session(self, user_id: str, session_id: str) -> None:
        key = self._session_key(user_id, session_id)
        self._sessions.pop(key, None)
        self._clarify.pop(key, None)
        if self._redis is not None:
            try:
                self._redis.delete(
                    self._chat_redis_key(user_id, session_id),
                    self._clarify_redis_key(user_id, session_id),
                )
            except Exception as exc:  # noqa: BLE001
                print(f"[Memory] Redis clear_session 失败: {exc}")

    # ---------- Plan-and-Solve 澄清挂起态 ----------
    def set_clarify_state(
        self,
        user_id: str,
        state: dict[str, Any],
        *,
        session_id: str | None = None,
    ) -> None:
        key = self._session_key(user_id, session_id)
        payload = dict(state or {})
        payload["updated_at"] = time.time()
        self._clarify[key] = payload
        if self._redis is not None:
            try:
                rkey = self._clarify_redis_key(user_id, session_id)
                self._redis.setex(
                    rkey,
                    max(60, int(config.CLARIFY_STATE_TTL_SEC)),
                    json.dumps(payload, ensure_ascii=False),
                )
            except Exception as exc:  # noqa: BLE001
                print(f"[Memory] Redis set_clarify_state 失败: {exc}")

    def get_clarify_state(
        self, user_id: str, *, session_id: str | None = None
    ) -> dict[str, Any] | None:
        if self._redis is not None:
            try:
                rkey = self._clarify_redis_key(user_id, session_id)
                raw = self._redis.get(rkey)
                if raw:
                    return json.loads(raw)
            except Exception as exc:  # noqa: BLE001
                print(f"[Memory] Redis get_clarify_state 失败: {exc}")
        key = self._session_key(user_id, session_id)
        return self._clarify.get(key)

    def clear_clarify_state(
        self, user_id: str, *, session_id: str | None = None
    ) -> None:
        key = self._session_key(user_id, session_id)
        self._clarify.pop(key, None)
        if self._redis is not None:
            try:
                self._redis.delete(self._clarify_redis_key(user_id, session_id))
            except Exception as exc:  # noqa: BLE001
                print(f"[Memory] Redis clear_clarify_state 失败: {exc}")
