"""图片资产：落盘路径、manifest、有效性过滤。"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import uuid
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config

IMG_MD_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}


def assets_rel_path(abs_path: Path) -> str:
    """相对项目根的 POSIX 路径。"""
    try:
        return abs_path.resolve().relative_to(config.ROOT).as_posix()
    except ValueError:
        return abs_path.as_posix()


def image_api_url(rel_or_abs: str) -> str:
    """前端可访问的资产 URL。"""
    p = (rel_or_abs or "").replace("\\", "/").lstrip("/")
    if p.startswith("data/assets/"):
        p = p[len("data/assets/") :]
    elif p.startswith("assets/"):
        p = p[len("assets/") :]
    return f"/api/assets/{p}"


def is_valid_image_file(path: Path) -> bool:
    if not path.is_file():
        return False
    if path.suffix.lower() not in _IMAGE_EXTS:
        return False
    try:
        size = path.stat().st_size
    except OSError:
        return False
    if size < config.IMAGE_MIN_BYTES:
        return False
    try:
        from PIL import Image

        with Image.open(path) as im:
            w, h = im.size
        return min(w, h) >= config.IMAGE_MIN_SIDE
    except Exception:  # noqa: BLE001
        # 无 Pillow 时仅按体积判断
        return size >= config.IMAGE_MIN_BYTES


def make_image_id(doc_stem: str, filename: str) -> str:
    raw = f"{doc_stem}:{filename}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:24]


def append_manifest(records: list[dict[str, Any]], path: Path | None = None) -> Path:
    """追加写入 image_manifest.jsonl（同 image_id 覆盖：先读后写全量更稳，此处追加供流式）。"""
    out = Path(path or config.IMAGE_MANIFEST)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("a", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return out


def write_manifest(records: list[dict[str, Any]], path: Path | None = None) -> Path:
    out = Path(path or config.IMAGE_MANIFEST)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return out


def load_manifest(path: Path | None = None) -> list[dict[str, Any]]:
    p = Path(path or config.IMAGE_MANIFEST)
    if not p.exists():
        return []
    rows: list[dict[str, Any]] = []
    with p.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_images_jsonl(records: list[dict[str, Any]], path: Path | None = None) -> Path:
    out = Path(path or config.IMAGES_JSONL)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return out


def load_images_jsonl(path: Path | None = None) -> list[dict[str, Any]]:
    p = Path(path or config.IMAGES_JSONL)
    if not p.exists():
        return []
    rows: list[dict[str, Any]] = []
    with p.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def iter_md_image_refs(markdown: str) -> Iterator[tuple[str, str, int]]:
    """yield (alt, url, start_index)."""
    for m in IMG_MD_RE.finditer(markdown or ""):
        yield m.group(1) or "", m.group(2).strip(), m.start()


def resolve_image_path(url: str, md_path: Path) -> Path | None:
    """将 Markdown 中的图片引用解析为本地文件。"""
    u = (url or "").strip().strip('"').strip("'")
    if not u or u.startswith(("http://", "https://", "data:")):
        return None
    candidates = [
        Path(u),
        md_path.parent / u,
        config.ROOT / u,
        config.ASSETS_DIR / u.replace("data/assets/", "").replace("assets/", ""),
        config.ASSETS_IMAGES_DIR / u,
    ]
    # images/xxx.jpg 相对 markdown 旁或 assets/{stem}/
    if u.startswith("images/"):
        candidates.append(config.ASSETS_IMAGES_DIR / md_path.stem / Path(u).name)
        candidates.append(md_path.parent / "images" / Path(u).name)
    for c in candidates:
        try:
            if c.is_file():
                return c.resolve()
        except OSError:
            continue
    return None


def new_record(**kwargs: Any) -> dict[str, Any]:
    base = {
        "image_id": kwargs.get("image_id") or str(uuid.uuid4())[:24],
        "rel_path": "",
        "abs_path": "",
        "source_doc": "",
        "md_name": "",
        "alt": "",
        "caption": "",
        "ocr_text": "",
        "heading_path": "",
        "parent_chunk_id": "",
        "width": 0,
        "height": 0,
        "modality": "image",
    }
    base.update(kwargs)
    return base
