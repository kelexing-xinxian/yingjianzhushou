"""按新切块规则重建库：复用 MySQL 中同正文向量，仅编码新增文本；并重建图片向量。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from src.chunking import chunk_files_in_memory, write_chunks_jsonl
from src.embedding import encode_documents
from src.image_assets import load_images_jsonl
from src.image_index import (
    attach_image_refs_to_chunks,
    build_image_records_for_files,
    persist_image_records,
)
from src.milvus_store import insert_chunks, insert_image_chunks
from src.mysql_store import load_stored_chunks
from src.parse_mineru import find_markdown_files


def _rebuild_images() -> None:
    records = load_images_jsonl()
    if not records:
        print("[Rebuild] 无图片记录，跳过 CLIP")
        return
    try:
        from src.clip_embedding import encode_images

        paths = []
        keep = []
        for r in records:
            p = Path(r.get("abs_path") or "")
            if not p.is_file():
                rel = r.get("rel_path") or ""
                p = (config.ROOT / rel).resolve() if rel else p
            if p.is_file():
                paths.append(p)
                keep.append(r)
        if not keep:
            return
        vectors = encode_images(paths)
        insert_image_chunks(keep, vectors, drop_if_exists=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[Rebuild] 图片重建失败: {exc}")


def main() -> None:
    config.ensure_dirs()
    md_files = find_markdown_files(config.MARKDOWN_DIR)
    if not md_files:
        raise SystemExit("无 Markdown 可重建")

    print(f"[Rebuild] markdown={len(md_files)}")
    chunks = chunk_files_in_memory(md_files)

    # 图片索引
    try:
        image_records = build_image_records_for_files(md_files, chunks)
        chunks = attach_image_refs_to_chunks(chunks, image_records)
        persist_image_records(image_records)
    except Exception as exc:  # noqa: BLE001
        print(f"[Rebuild] 图片索引跳过: {exc}")

    old_chunks, old_vectors = load_stored_chunks()
    cache = {c["text"]: v for c, v in zip(old_chunks, old_vectors) if c.get("text")}

    vectors: list[list[float]] = []
    miss_idx: list[int] = []
    miss_texts: list[str] = []
    for i, c in enumerate(chunks):
        text = c.get("text") or ""
        if text in cache:
            vectors.append(cache[text])
        else:
            vectors.append([])
            miss_idx.append(i)
            miss_texts.append(text)

    print(
        f"[Rebuild] chunks={len(chunks)} reuse={len(chunks)-len(miss_idx)} encode={len(miss_idx)}"
    )
    if miss_texts:
        encoded = encode_documents(miss_texts)
        for i, vec in zip(miss_idx, encoded):
            vectors[i] = vec

    insert_chunks(chunks, vectors)
    write_chunks_jsonl(chunks)
    _rebuild_images()
    print(f"[Rebuild] done → {config.CHUNKS_JSONL}")


if __name__ == "__main__":
    main()
