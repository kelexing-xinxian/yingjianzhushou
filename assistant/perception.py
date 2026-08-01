"""Perception：将用户输入与环境信号结构化为感知结果。"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class PerceptionResult:
    user_id: str
    intent: str  # init | build_kb | qa | note | stats | unknown
    query: str = ""
    files: list[Path] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


def perceive(
    *,
    user_id: str,
    query: str = "",
    files: list[str | Path] | None = None,
    explicit_intent: str | None = None,
) -> PerceptionResult:
    """粗粒度意图识别；也可由 UI 显式指定 intent。"""
    uid = (user_id or "web_user").strip() or "web_user"
    q = (query or "").strip()
    file_paths = [Path(f) for f in (files or []) if f]

    if explicit_intent:
        intent = explicit_intent
    elif file_paths:
        intent = "build_kb"
    elif q:
        intent = "qa"
    else:
        intent = "unknown"

    meta: dict[str, Any] = {}
    if file_paths:
        meta["file_names"] = [p.name for p in file_paths]
        meta["total_bytes"] = sum(p.stat().st_size for p in file_paths if p.exists())

    return PerceptionResult(user_id=uid, intent=intent, query=q, files=file_paths, meta=meta)
