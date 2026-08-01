"""流式思考过程事件构建（图1 技术元数据 + 图2 分层推理）。"""
from __future__ import annotations

from typing import Any, Iterator


def evt(event: str, **data: Any) -> dict[str, Any]:
    return {"event": event, "data": data}


def thinking_step(index: int, title: str, items: list[dict[str, str]] | None = None) -> dict[str, Any]:
    return evt(
        "thinking_step",
        index=index,
        title=title,
        items=items or [],
    )


def thinking_item(step_index: int, label: str, text: str) -> dict[str, Any]:
    return evt("thinking_item", step_index=step_index, label=label, text=text)


def iter_items_as_events(
    step_index: int, items: list[dict[str, str]]
) -> Iterator[dict[str, Any]]:
    for it in items:
        yield thinking_item(step_index, it.get("label") or "", it.get("text") or "")
