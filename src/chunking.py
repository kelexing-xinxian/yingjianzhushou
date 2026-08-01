"""面向 MinerU Markdown 的智能切块：先按标题，再对超长段递归切分。"""
from __future__ import annotations

import json
import re
import sys
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


@dataclass
class Chunk:
    chunk_id: str
    text: str
    source: str
    heading_path: str
    char_len: int
    image_refs: list[str] | None = None


def _hard_cut(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """按固定窗口硬切，保证可终止。"""
    pieces: list[str] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + chunk_size, n)
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= n:
            break
        start = max(0, end - chunk_overlap)
        if start >= end:  # 防止 overlap >= chunk_size 死循环
            start = end
    return pieces


def _split_recursive(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """按段落 → 句子 → 硬切 拆分超长文本（迭代实现，避免递归爆炸）。"""
    text = text.strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    units = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(units) <= 1:
        units = [u.strip() for u in re.split(r"(?<=[。！？；.!?;\n])\s*", text) if u.strip()]
    if len(units) <= 1:
        return _hard_cut(text, chunk_size, chunk_overlap)

    chunks: list[str] = []
    buf = ""
    for unit in units:
        if len(unit) > chunk_size:
            if buf:
                chunks.append(buf)
                buf = ""
            chunks.extend(_hard_cut(unit, chunk_size, chunk_overlap))
            continue
        candidate = f"{buf}\n\n{unit}".strip() if buf else unit
        if len(candidate) <= chunk_size:
            buf = candidate
        else:
            if buf:
                chunks.append(buf)
            buf = unit
    if buf:
        chunks.append(buf)
    return [c for c in chunks if c]


def _apply_overlap(pieces: list[str], overlap: int) -> list[str]:
    """在相邻块之间附加后缀重叠，提升边界语义连续性。"""
    if overlap <= 0 or len(pieces) <= 1:
        return pieces
    out = [pieces[0]]
    for i in range(1, len(pieces)):
        prev_tail = pieces[i - 1][-overlap:]
        curr = pieces[i]
        if not curr.startswith(prev_tail):
            out.append(f"{prev_tail}{curr}" if prev_tail else curr)
        else:
            out.append(curr)
    return out


def split_markdown(
    markdown: str,
    source: str,
    *,
    chunk_size: int = config.CHUNK_SIZE,
    chunk_overlap: int = config.CHUNK_OVERLAP,
) -> list[Chunk]:
    """
    智能切块：
    1) 按 Markdown 标题层级建立语义段；
    2) 超长段递归按段落/句子/硬切拆分，并保留 heading_path。
    """
    lines = markdown.splitlines()
    heading_stack: list[tuple[int, str]] = []  # (level, title)
    sections: list[tuple[str, list[str]]] = []  # (heading_path, body_lines)
    current_body: list[str] = []
    current_path = ""

    def flush() -> None:
        nonlocal current_body
        body = "\n".join(current_body).strip()
        if body:
            sections.append((current_path, current_body.copy()))
        current_body = []

    for line in lines:
        m = HEADING_RE.match(line)
        if m:
            flush()
            level = len(m.group(1))
            title = m.group(2).strip()
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, title))
            current_path = " > ".join(t for _, t in heading_stack)
            # 把标题本身也写入正文开头，便于检索定位
            current_body = [line]
        else:
            current_body.append(line)
    flush()

    # 无标题文档：整篇作为一段
    if not sections and markdown.strip():
        sections = [("", markdown.splitlines())]

    chunks: list[Chunk] = []
    for heading_path, body_lines in sections:
        # 去掉标题行与引用元数据后，正文过短则跳过（避免「同屏/设置」等空壳卡片）
        substance_lines: list[str] = []
        for line in body_lines:
            if HEADING_RE.match(line):
                continue
            s = line.strip()
            if not s or s.startswith(">"):
                continue
            substance_lines.append(line)
        substance = "\n".join(substance_lines).strip()
        if len(substance) < getattr(config, "MIN_CHUNK_CHARS", 48):
            continue

        body = "\n".join(body_lines).strip()
        if not body:
            continue
        pieces = _split_recursive(body, chunk_size, chunk_overlap)
        pieces = _apply_overlap(pieces, chunk_overlap)
        for piece in pieces:
            # 再过滤硬切后仍然过短的片
            plain = re.sub(r"^#{1,6}\s+", "", piece, flags=re.M).strip()
            plain = re.sub(r"^>\s*.+$", "", plain, flags=re.M).strip()
            if len(plain) < getattr(config, "MIN_CHUNK_CHARS", 48):
                continue
            chunks.append(
                Chunk(
                    chunk_id=str(uuid.uuid4()),
                    text=piece,
                    source=source,
                    heading_path=heading_path,
                    char_len=len(piece),
                )
            )
    return chunks


def chunk_markdown_files(
    md_files: list[Path] | None = None,
    *,
    output_jsonl: Path | None = None,
    chunk_size: int = config.CHUNK_SIZE,
    chunk_overlap: int = config.CHUNK_OVERLAP,
) -> list[Chunk]:
    """对多个 Markdown 文件切块并写出 JSONL。"""
    config.ensure_dirs()
    output_jsonl = Path(output_jsonl or config.CHUNKS_JSONL)

    if md_files is None:
        from src.parse_mineru import find_markdown_files

        md_files = find_markdown_files(config.MARKDOWN_DIR)

    if not md_files:
        raise FileNotFoundError(f"未找到 Markdown 文件，请先运行 MinerU 解析。目录: {config.MARKDOWN_DIR}")

    all_chunks: list[Chunk] = []
    for md in md_files:
        text = md.read_text(encoding="utf-8", errors="replace")
        file_chunks = split_markdown(
            text,
            source=str(md.relative_to(ROOT) if md.is_relative_to(ROOT) else md),
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        print(f"[Chunk] {md.name}: {len(file_chunks)} 块")
        all_chunks.extend(file_chunks)

    # 图片记录 + image_refs 挂接
    chunk_dicts = [asdict(c) for c in all_chunks]
    try:
        from src.image_index import (
            attach_image_refs_to_chunks,
            build_image_records_for_files,
            persist_image_records,
        )

        image_records = build_image_records_for_files(list(md_files), chunk_dicts)
        chunk_dicts = attach_image_refs_to_chunks(chunk_dicts, image_records)
        persist_image_records(image_records)
    except Exception as exc:  # noqa: BLE001
        print(f"[Chunk] 图片索引跳过: {exc}")

    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with output_jsonl.open("w", encoding="utf-8") as f:
        for row in chunk_dicts:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"[Chunk] 共 {len(chunk_dicts)} 块 → {output_jsonl}")
    # 返回 Chunk 对象（兼容旧调用）；image_refs 写入 jsonl 即可
    return all_chunks


def load_chunks_jsonl(path: Path | None = None) -> list[dict]:
    path = Path(path or config.CHUNKS_JSONL)
    if not path.exists():
        raise FileNotFoundError(f"切块文件不存在: {path}")
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_chunks_jsonl(chunks: list[dict] | list[Chunk], path: Path | None = None) -> Path:
    """原子写出 chunks.jsonl（先写临时文件再替换，避免半成品被目录读到）。"""
    output = Path(path or config.CHUNKS_JSONL)
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_suffix(output.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for c in chunks:
            row = asdict(c) if isinstance(c, Chunk) else c
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    tmp.replace(output)
    return output


def chunk_files_in_memory(
    md_files: list[Path],
    *,
    chunk_size: int = config.CHUNK_SIZE,
    chunk_overlap: int = config.CHUNK_OVERLAP,
) -> list[dict]:
    """切块但不落盘，供增量入库后成功再统一写出。"""
    all_chunks: list[dict] = []
    for md in md_files:
        text = md.read_text(encoding="utf-8", errors="replace")
        source = str(md.relative_to(ROOT) if md.is_relative_to(ROOT) else md)
        file_chunks = [
            asdict(c)
            for c in split_markdown(
                text, source=source, chunk_size=chunk_size, chunk_overlap=chunk_overlap
            )
        ]
        print(f"[Chunk] {md.name}: {len(file_chunks)} 块")
        all_chunks.extend(file_chunks)
    return all_chunks


if __name__ == "__main__":
    chunk_markdown_files()
