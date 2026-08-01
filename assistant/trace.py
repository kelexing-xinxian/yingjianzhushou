"""全链路 TraceID：贯穿日志与流式 final/debug。"""
from __future__ import annotations

import uuid


def new_trace_id() -> str:
    return uuid.uuid4().hex


def short_trace(trace_id: str, n: int = 8) -> str:
    tid = (trace_id or "").strip()
    return tid[:n] if tid else "-"
