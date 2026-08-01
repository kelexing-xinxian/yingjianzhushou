#!/usr/bin/env python
"""一键构建 RAG 知识库：MinerU → 切块 → BGE 文本向量 → CLIP 图片向量 → Milvus。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config
from src.chunking import chunk_markdown_files, load_chunks_jsonl
from src.embedding import download_bge_model, encode_documents
from src.image_assets import load_images_jsonl
from src.milvus_store import insert_chunks, insert_image_chunks
from src.parse_mineru import find_markdown_files, parse_document


def _ingest_images(*, skip_download: bool = False) -> int:
    """CLIP 编码图片并写入独立 collection；无图或失败时跳过。"""
    records = load_images_jsonl()
    if not records:
        print("[Step 5/5] 无图片记录，跳过 CLIP 入库")
        return 0
    try:
        from src.clip_embedding import download_clip_model, encode_images

        if not skip_download:
            download_clip_model()
        paths = []
        keep: list[dict] = []
        for r in records:
            p = Path(r.get("abs_path") or "")
            if not p.is_file():
                rel = r.get("rel_path") or ""
                p = (config.ROOT / rel).resolve() if rel else p
            if p.is_file():
                paths.append(p)
                keep.append(r)
            else:
                print(f"[CLIP] 缺少文件，跳过: {r.get('image_id')} {rel}")
        if not keep:
            print("[Step 5/5] 有效图片为 0，跳过")
            return 0
        print(f"\n[Step 5/5] Chinese-CLIP 图片向量化 × {len(keep)}")
        vectors = encode_images(paths)
        return insert_image_chunks(keep, vectors, drop_if_exists=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[Step 5/5] 图片入库失败（文本库已可用）: {exc}")
        return 0


def build(
    input_paths: list[Path],
    *,
    skip_parse: bool = False,
    skip_download: bool = False,
    skip_images: bool = False,
    model_version: str = config.MINERU_MODEL_VERSION,
) -> None:
    config.ensure_dirs()
    print("=" * 60)
    print("RAG 知识库构建流水线（MinerU + BGE + Chinese-CLIP + Milvus）")
    print("=" * 60)

    # 1) MinerU 云端 API
    print("\n[Step 1/5] MinerU API 文档 → Markdown + 插图落盘")
    md_files: list[Path] = []
    if skip_parse:
        md_files = find_markdown_files(config.MARKDOWN_DIR)
        if not md_files:
            raise FileNotFoundError(
                f"--skip-parse 但 {config.MARKDOWN_DIR} 下无 Markdown，请先解析文档。"
            )
        print(f"跳过解析，使用已有 {len(md_files)} 个 Markdown")
    else:
        for path in input_paths:
            files = parse_document(
                path,
                config.MARKDOWN_DIR,
                model_version=model_version,
                skip_if_exists=True,
            )
            md_files.extend(files)
        seen: set[Path] = set()
        uniq: list[Path] = []
        for p in md_files:
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                uniq.append(p)
        md_files = uniq

    print(f"待切块 Markdown: {[p.name for p in md_files]}")

    # 2) 切块（含图片索引）
    print("\n[Step 2/5] 智能切块 + 图片索引")
    chunk_markdown_files(md_files)
    chunks = load_chunks_jsonl()

    # 3) BGE
    print("\n[Step 3/5] BGE 向量化 (modelscope download)")
    if not skip_download:
        download_bge_model()
    texts = [c["text"] for c in chunks]
    vectors = encode_documents(texts)
    print(f"向量维度: {len(vectors[0]) if vectors else 0}, 条数: {len(vectors)}")

    # 4) Milvus 文本
    print("\n[Step 4/5] Milvus 文本入库")
    insert_chunks(chunks, vectors)

    # 5) CLIP 图片（在文本库重建之后，禁止整库 rm）
    if skip_images:
        print("\n[Step 5/5] 已跳过图片入库 (--skip-images)")
    else:
        _ingest_images(skip_download=skip_download)

    print("\n" + "=" * 60)
    print("构建完成。检索验证：")
    print('  python scripts/search_demo.py -q "如何开机"')
    print('  python scripts/search_demo.py -q "电磁笔怎么配对"')
    print("=" * 60)


def main() -> None:
    parser = argparse.ArgumentParser(description="构建 RAG 知识库")
    parser.add_argument(
        "-i",
        "--input",
        type=Path,
        nargs="+",
        default=[config.SAMPLE_PDF, config.SAMPLE_DOCX],
        help="一个或多个输入文档（默认: T2使用说明书.pdf + 全套资料.docx）",
    )
    parser.add_argument(
        "--skip-parse",
        action="store_true",
        help="跳过 MinerU API，直接使用 data/markdown 下已有 Markdown",
    )
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="跳过 ModelScope 下载（要求 models/ 下已有 BGE/CLIP）",
    )
    parser.add_argument(
        "--skip-images",
        action="store_true",
        help="跳过 Chinese-CLIP 图片向量入库",
    )
    parser.add_argument(
        "--model-version",
        default=config.MINERU_MODEL_VERSION,
        choices=["pipeline", "vlm"],
        help="MinerU 云端模型版本（默认 vlm）",
    )
    args = parser.parse_args()
    inputs = [p.resolve() for p in args.input]
    build(
        inputs,
        skip_parse=args.skip_parse,
        skip_download=args.skip_download,
        skip_images=args.skip_images,
        model_version=args.model_version,
    )


if __name__ == "__main__":
    main()
