#!/usr/bin/env python
"""安全单文档入库：只替换指定文档的文本/图片，保留其余知识库内容。

原理：
1. 从 MySQL 读出全部已有切片+向量
2. 剔除该文档旧切片
3. MinerU 重解析该文档（含插图落盘）
4. 切块 / BGE 编码新文本
5. 合并后整库写回 Milvus+MySQL（等价于「用完整快照重建」，非 T2 数据原样保留）
6. 图片同理：保留其它文档图片向量，仅替换本文档图片

用法:
  python scripts/ingest_doc_safe.py -i "T2使用说明书.pdf"
  python scripts/ingest_doc_safe.py -i "T2使用说明书.pdf" --skip-images
  python scripts/ingest_doc_safe.py -i "T2使用说明书.pdf" --skip-ocr
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config
from src.chunking import split_markdown, write_chunks_jsonl
from src.embedding import download_bge_model, encode_documents
from src.image_assets import write_images_jsonl, write_manifest
from src.image_index import (
    attach_image_refs_to_chunks,
    build_image_records_for_files,
)
from src.milvus_store import insert_chunks, insert_image_chunks
from src.mysql_store import count_chunks, load_stored_chunks, load_stored_images
from src.parse_mineru import parse_document


def _norm(s: str) -> str:
    return (s or "").replace("\\", "/").lower()


def _is_doc_source(source: str, stem: str) -> bool:
    """判断切片/图片是否属于该文档。"""
    s = _norm(source)
    st = _norm(stem)
    name = Path(source or "").stem.lower()
    return st in s or name == st or f"{st}.md" in s


def ingest_one(
    pdf_path: Path,
    *,
    skip_images: bool = False,
    skip_ocr: bool = False,
    skip_download: bool = False,
    force_parse: bool = True,
) -> dict:
    config.ensure_dirs()
    pdf_path = pdf_path.resolve()
    if not pdf_path.exists():
        raise FileNotFoundError(pdf_path)
    stem = pdf_path.stem

    before_n = count_chunks()
    old_chunks, old_vecs = load_stored_chunks()
    print(f"[SafeIngest] MySQL 现有切片: {before_n}（可读向量 {len(old_chunks)}）")

    kept_chunks: list[dict] = []
    kept_vecs: list[list[float]] = []
    dropped = 0
    for c, v in zip(old_chunks, old_vecs):
        if _is_doc_source(str(c.get("source") or ""), stem):
            dropped += 1
            continue
        kept_chunks.append(c)
        kept_vecs.append(v)
    print(f"[SafeIngest] 保留其它文档切片 {len(kept_chunks)}，剔除旧「{stem}」{dropped} 条")

    # 1) MinerU 重解析（含图片）
    print(f"\n[SafeIngest] MinerU 解析: {pdf_path.name} (force={force_parse})")
    md_files = parse_document(
        pdf_path,
        config.MARKDOWN_DIR,
        skip_if_exists=not force_parse,
    )
    md_path = next(
        (p for p in md_files if p.stem == stem),
        config.MARKDOWN_DIR / f"{stem}.md",
    )
    if not md_path.exists():
        raise FileNotFoundError(f"解析后未找到 Markdown: {md_path}")

    assets_dir = config.ASSETS_IMAGES_DIR / stem
    n_assets = (
        len(list(assets_dir.glob("*.*"))) if assets_dir.exists() else 0
    )
    print(f"[SafeIngest] Markdown={md_path.name}  落盘插图目录文件数≈{n_assets}")

    # 2) 切块
    text = md_path.read_text(encoding="utf-8", errors="replace")
    source = str(
        md_path.relative_to(ROOT) if md_path.is_relative_to(ROOT) else md_path
    )
    new_chunk_objs = split_markdown(text, source=source)
    new_chunks = [asdict(c) for c in new_chunk_objs]
    print(f"[SafeIngest] 新切块 {len(new_chunks)} 条")

    if skip_ocr:
        os.environ["ENABLE_IMAGE_OCR"] = "0"
        # 运行时开关
        config.ENABLE_IMAGE_OCR = False

    image_records = build_image_records_for_files([md_path], new_chunks)
    new_chunks = attach_image_refs_to_chunks(new_chunks, image_records)
    print(f"[SafeIngest] 有效图片记录 {len(image_records)} 张")

    # 3) BGE
    if not skip_download:
        download_bge_model()
    new_vecs = encode_documents([c["text"] for c in new_chunks]) if new_chunks else []

    merged_chunks = kept_chunks + new_chunks
    merged_vecs = kept_vecs + new_vecs
    print(
        f"[SafeIngest] 合并后总切片 {len(merged_chunks)} "
        f"(= 保留 {len(kept_chunks)} + 新增 {len(new_chunks)})"
    )

    # 4) 写回文本库（insert_chunks 会重建 Milvus，但内容=完整合并快照，其它文档不丢）
    print("\n[SafeIngest] 写回文本向量库…")
    insert_chunks(merged_chunks, merged_vecs)
    write_chunks_jsonl(merged_chunks)

    # 5) 图片：合并其它文档已有图片 + 本文档新图
    img_report = {"kept": 0, "new": 0, "written": 0}
    if skip_images:
        print("[SafeIngest] 已跳过图片入库")
    else:
        old_imgs, old_img_vecs = load_stored_images()
        kept_imgs: list[dict] = []
        kept_img_vecs: list[list[float]] = []
        for r, v in zip(old_imgs, old_img_vecs):
            src = str(r.get("source_doc") or r.get("source") or r.get("rel_path") or "")
            if _is_doc_source(src, stem) or stem in _norm(str(r.get("rel_path") or "")):
                continue
            kept_imgs.append(r)
            kept_img_vecs.append(v)
        img_report["kept"] = len(kept_imgs)

        new_img_vecs: list[list[float]] = []
        if image_records:
            from src.clip_embedding import download_clip_model, encode_images

            if not skip_download:
                download_clip_model()
            paths = []
            keep_recs = []
            for r in image_records:
                p = Path(r.get("abs_path") or "")
                if not p.is_file():
                    rel = r.get("rel_path") or ""
                    p = (config.ROOT / rel).resolve() if rel else p
                if p.is_file():
                    paths.append(p)
                    keep_recs.append(r)
            image_records = keep_recs
            if paths:
                print(f"[SafeIngest] CLIP 编码 {len(paths)} 张图…")
                new_img_vecs = encode_images(paths)
        img_report["new"] = len(image_records)

        all_imgs = kept_imgs + image_records
        all_img_vecs = kept_img_vecs + new_img_vecs
        write_images_jsonl(all_imgs)
        write_manifest(all_imgs)
        if all_imgs:
            print(
                f"[SafeIngest] 写回图片库：保留 {len(kept_imgs)} + 新增 {len(image_records)}"
            )
            img_report["written"] = insert_image_chunks(
                all_imgs, all_img_vecs, drop_if_exists=True
            )
        else:
            print("[SafeIngest] 无图片可写")

    after_n = count_chunks()
    summary = {
        "doc": stem,
        "before_chunks": before_n,
        "after_chunks": after_n,
        "kept_other_chunks": len(kept_chunks),
        "dropped_old_doc_chunks": dropped,
        "new_doc_chunks": len(new_chunks),
        "asset_files": n_assets,
        "images": img_report,
        "markdown": str(md_path),
    }
    print("\n" + "=" * 60)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("=" * 60)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="安全单文档入库（不伤害其它知识）")
    parser.add_argument(
        "-i",
        "--input",
        type=Path,
        default=config.SAMPLE_PDF,
        help="输入 PDF/Office（默认 T2使用说明书.pdf）",
    )
    parser.add_argument("--skip-images", action="store_true")
    parser.add_argument("--skip-ocr", action="store_true", help="跳过 PaddleOCR")
    parser.add_argument("--skip-download", action="store_true")
    parser.add_argument(
        "--no-force-parse",
        action="store_true",
        help="若已有 Markdown+插图则跳过 MinerU",
    )
    args = parser.parse_args()
    ingest_one(
        args.input,
        skip_images=args.skip_images,
        skip_ocr=args.skip_ocr,
        skip_download=args.skip_download,
        force_parse=not args.no_force_parse,
    )


if __name__ == "__main__":
    main()
