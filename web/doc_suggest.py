"""从上传文件名 / 正文启发式推断标题、分类、标签、类型。"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET


TAG_KEYS = (
    "X5 Pro",
    "X3 Pro",
    "X5",
    "X3",
    "T2",
    "办公本",
    "电磁笔",
    "电源",
    "邮件",
    "笔记",
    "规格",
    "对比",
    "故障",
    "续航",
    "扫描",
    "手册",
    "讯飞",
)


def clean_stem(filename: str) -> str:
    stem = Path(filename).stem
    stem = re.sub(r"^[0-9a-f]{8}_", "", stem, flags=re.I)
    return stem.strip() or "新知识条目"


def suggest_from_name(filename: str, text_preview: str = "") -> dict:
    title = clean_stem(filename)
    blob = f"{title} {text_preview[:800]}"
    tags: list[str] = []
    for k in TAG_KEYS:
        if k.lower() in blob.lower() or k in blob:
            if k not in tags:
                tags.append(k)
    if not tags:
        tags = ["手册"]

    if any(k in blob for k in ("故障", "异常", "排障", "无法")):
        kind = "排障"
        category = "故障排查"
    elif any(k in blob for k in ("规格", "参数", "对比", "完整产品说明", "官方")):
        kind = "规格"
        category = "产品全套资料"
    elif "T2" in blob or "使用说明" in blob or "手册" in blob:
        kind = "指南"
        category = "T2 使用说明书" if "T2" in blob else "使用指南"
    else:
        kind = "指南"
        category = "使用指南"

    preview = re.sub(r"\s+", " ", text_preview).strip()
    if len(preview) > 400:
        preview = preview[:400] + "…"

    return {
        "title": title,
        "category": category,
        "tags": ",".join(tags[:8]),
        "kind": kind,
        "severity": kind,
        "content": preview,
    }


def extract_text_preview(path: Path, max_chars: int = 1200) -> str:
    suffix = path.suffix.lower()
    if suffix in {".md", ".markdown", ".txt"}:
        return path.read_text(encoding="utf-8", errors="ignore")[:max_chars]
    if suffix == ".docx":
        return _docx_preview(path, max_chars)
    return ""


def _docx_preview(path: Path, max_chars: int) -> str:
    """轻量抽取 docx 正文（不依赖 python-docx）。"""
    try:
        with zipfile.ZipFile(path) as zf:
            xml = zf.read("word/document.xml")
        root = ET.fromstring(xml)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        texts = [t.text for t in root.findall(".//w:t", ns) if t.text]
        return "".join(texts)[:max_chars]
    except Exception:  # noqa: BLE001
        return ""
