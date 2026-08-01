"""从 Markdown 切块结果中抽取图片记录并生成图注。"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from src.image_assets import (
    assets_rel_path,
    is_valid_image_file,
    iter_md_image_refs,
    make_image_id,
    new_record,
    resolve_image_path,
    write_images_jsonl,
    write_manifest,
)
from src.image_ocr import ocr_image

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_IMG_ONLY_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")


def _context_around(markdown: str, pos: int, *, radius: int = 180) -> str:
    start = max(0, pos - radius)
    end = min(len(markdown), pos + radius)
    snippet = markdown[start:end]
    # 去掉其它图片语法，保留文字
    snippet = _IMG_ONLY_RE.sub(" ", snippet)
    snippet = re.sub(r"[#>*`]+", " ", snippet)
    snippet = re.sub(r"\s+", " ", snippet).strip()
    return snippet


def _heading_at(markdown: str, pos: int) -> str:
    before = markdown[:pos].splitlines()
    stack: list[tuple[int, str]] = []
    for line in before:
        m = HEADING_RE.match(line)
        if not m:
            continue
        level = len(m.group(1))
        title = m.group(2).strip()
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
    return " > ".join(t for _, t in stack)


def _image_size(path: Path) -> tuple[int, int]:
    try:
        from PIL import Image

        with Image.open(path) as im:
            return int(im.size[0]), int(im.size[1])
    except Exception:  # noqa: BLE001
        return 0, 0


def build_caption(
    *,
    heading_path: str,
    alt: str,
    context: str,
    ocr_text: str,
    max_chars: int | None = None,
) -> str:
    max_chars = max_chars or config.IMAGE_CAPTION_MAX_CHARS
    parts = [p for p in (heading_path, alt, context, ocr_text) if (p or "").strip()]
    # 去重保序
    seen: set[str] = set()
    uniq: list[str] = []
    for p in parts:
        p = p.strip()
        if p and p not in seen:
            seen.add(p)
            uniq.append(p)
    cap = " | ".join(uniq)
    if len(cap) > max_chars:
        cap = cap[:max_chars]
    return cap


def extract_image_records_from_markdown(
    markdown: str,
    *,
    md_path: Path,
    text_chunks: list[dict[str, Any]] | None = None,
    run_ocr: bool = True,
) -> list[dict[str, Any]]:
    """扫描 Markdown，产出图片记录；并尽量关联 parent_chunk_id。"""
    records: list[dict[str, Any]] = []
    text_chunks = text_chunks or []
    doc_stem = md_path.stem
    source = str(md_path.relative_to(ROOT) if md_path.is_relative_to(ROOT) else md_path)

    for alt, url, pos in iter_md_image_refs(markdown):
        path = resolve_image_path(url, md_path)
        if path is None or not is_valid_image_file(path):
            continue
        image_id = make_image_id(doc_stem, path.name)
        heading = _heading_at(markdown, pos)
        context = _context_around(markdown, pos)
        ocr_text = ocr_image(path) if run_ocr else ""
        caption = build_caption(
            heading_path=heading, alt=alt, context=context, ocr_text=ocr_text
        )
        w, h = _image_size(path)

        parent_id = ""
        # 优先：包含该图片 URL/文件名的文本块
        needle = path.name
        for c in text_chunks:
            t = c.get("text") or ""
            if needle in t or url in t:
                parent_id = str(c.get("chunk_id") or "")
                if not heading:
                    heading = str(c.get("heading_path") or "")
                break
        if not parent_id and text_chunks:
            # 回退：同标题路径
            for c in text_chunks:
                if (c.get("heading_path") or "") == heading and heading:
                    parent_id = str(c.get("chunk_id") or "")
                    break

        rel = assets_rel_path(path)
        records.append(
            new_record(
                image_id=image_id,
                rel_path=rel,
                abs_path=str(path),
                source_doc=source,
                md_name=md_path.name,
                alt=alt,
                caption=caption,
                ocr_text=ocr_text,
                heading_path=heading,
                parent_chunk_id=parent_id,
                width=w,
                height=h,
            )
        )
    return records


def attach_image_refs_to_chunks(
    chunks: list[dict[str, Any]], image_records: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """给文本 chunk 写入 image_refs 列表。"""
    by_parent: dict[str, list[str]] = {}
    for r in image_records:
        pid = str(r.get("parent_chunk_id") or "")
        if not pid:
            continue
        by_parent.setdefault(pid, []).append(str(r.get("image_id") or ""))

    out: list[dict[str, Any]] = []
    for c in chunks:
        row = dict(c)
        refs = by_parent.get(str(c.get("chunk_id") or ""), [])
        # 也扫描正文中的文件名
        text = c.get("text") or ""
        for r in image_records:
            name = Path(str(r.get("rel_path") or "")).name
            iid = str(r.get("image_id") or "")
            if name and name in text and iid and iid not in refs:
                refs.append(iid)
        row["image_refs"] = refs
        out.append(row)
    return out


def build_image_records_for_files(
    md_files: list[Path],
    text_chunks: list[dict[str, Any]],
    *,
    run_ocr: bool | None = None,
) -> list[dict[str, Any]]:
    run_ocr = config.ENABLE_IMAGE_OCR if run_ocr is None else run_ocr
    # 按 source 分组文本块，加速 parent 匹配
    by_source: dict[str, list[dict[str, Any]]] = {}
    for c in text_chunks:
        by_source.setdefault(str(c.get("source") or ""), []).append(c)

    all_recs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for md in md_files:
        text = md.read_text(encoding="utf-8", errors="replace")
        source = str(md.relative_to(ROOT) if md.is_relative_to(ROOT) else md)
        local_chunks = by_source.get(source) or text_chunks
        recs = extract_image_records_from_markdown(
            text, md_path=md, text_chunks=local_chunks, run_ocr=run_ocr
        )
        for r in recs:
            iid = r["image_id"]
            if iid in seen:
                continue
            seen.add(iid)
            all_recs.append(r)
        print(f"[Image] {md.name}: {len(recs)} 张有效插图")
    return all_recs


def persist_image_records(records: list[dict[str, Any]]) -> None:
    write_images_jsonl(records)
    write_manifest(records)
    print(f"[Image] 共 {len(records)} 张 → {config.IMAGES_JSONL}")
