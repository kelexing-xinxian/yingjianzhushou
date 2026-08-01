from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import config


def resolve_chat_attachments(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Resolve opaque upload IDs server-side; never trust client filesystem paths."""
    resolved: list[dict[str, Any]] = []
    for item in (items or [])[: config.MAX_CHAT_ATTACHMENTS]:
        attachment_id = str(item.get("attachment_id") or item.get("id") or "").strip()
        if len(attachment_id) != 32 or not attachment_id.isalnum():
            continue
        matches = list(config.CHAT_UPLOAD_DIR.glob(f"{attachment_id}.*"))
        target = next(
            (
                p
                for p in matches
                if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
            ),
            None,
        )
        if target is None:
            continue
        rel = target.relative_to(config.ASSETS_DIR).as_posix()
        resolved.append(
            {
                "attachment_id": attachment_id,
                "name": Path(str(item.get("name") or target.name)).name,
                "path": str(target),
                "mime_type": str(
                    item.get("mime_type") or f"image/{target.suffix.lstrip('.')}"
                ),
                "size": target.stat().st_size,
                "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                "url": f"/api/assets/{rel}",
            }
        )
    return resolved
