from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import config

_lock = threading.Lock()
_STATUS: dict[str, Any] = {
    "running": False,
    "step": 0,
    "total_steps": 4,
    "percent": 0,
    "stage": "idle",
    "message": "待命",
    "detail": "",
    "files": [],
    "ok": None,
    "error": None,
    "started_at": None,
    "updated_at": None,
}


def _persist() -> None:
    path = Path(config.INGEST_STATUS_JSON)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_STATUS, ensure_ascii=False, indent=2), encoding="utf-8")


def get_status() -> dict[str, Any]:
    with _lock:
        return dict(_STATUS)


def reset() -> None:
    with _lock:
        _STATUS.update(
            {
                "running": False,
                "step": 0,
                "total_steps": 4,
                "percent": 0,
                "stage": "idle",
                "message": "待命",
                "detail": "",
                "files": [],
                "ok": None,
                "error": None,
                "started_at": None,
                "updated_at": time.time(),
            }
        )
        _persist()


def start(files: list[str]) -> None:
    with _lock:
        now = time.time()
        _STATUS.update(
            {
                "running": True,
                "step": 0,
                "total_steps": 4,
                "percent": 2,
                "stage": "queued",
                "message": "准备入库…",
                "detail": "",
                "files": files,
                "ok": None,
                "error": None,
                "started_at": now,
                "updated_at": now,
            }
        )
        _persist()


def update(
    *,
    step: int | None = None,
    percent: int | None = None,
    stage: str | None = None,
    message: str | None = None,
    detail: str | None = None,
) -> None:
    with _lock:
        if step is not None:
            _STATUS["step"] = step
        if percent is not None:
            _STATUS["percent"] = max(0, min(100, int(percent)))
        if stage is not None:
            _STATUS["stage"] = stage
        if message is not None:
            _STATUS["message"] = message
        if detail is not None:
            _STATUS["detail"] = detail
        _STATUS["updated_at"] = time.time()
        _persist()


def finish(*, ok: bool, message: str, detail: str = "", error: str | None = None) -> None:
    with _lock:
        _STATUS.update(
            {
                "running": False,
                "step": 4 if ok else _STATUS.get("step", 0),
                "percent": 100 if ok else _STATUS.get("percent", 0),
                "stage": "done" if ok else "failed",
                "message": message,
                "detail": detail,
                "ok": ok,
                "error": error,
                "updated_at": time.time(),
            }
        )
        _persist()
