#!/usr/bin/env python
"""对已构建的 RAG 知识库做相似度检索演示。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config
from src.embedding import encode_queries
from src.milvus_store import search


def _safe_print(text: str) -> None:
    """避免 Windows 控制台 GBK 遇到特殊字符崩溃。"""
    try:
        print(text)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "utf-8"
        print(text.encode(enc, errors="replace").decode(enc, errors="replace"))


def run_search(query: str, top_k: int = config.SEARCH_TOP_K) -> None:
    _safe_print(f"查询: {query}")
    print("-" * 60)
    q_vec = encode_queries([query])[0]
    hits = search(q_vec, top_k=top_k)
    if not hits:
        print("无命中结果。请先运行: python scripts/build_kb.py")
        return

    for i, hit in enumerate(hits, 1):
        preview = hit["text"].replace("\n", " ")
        if len(preview) > 200:
            preview = preview[:200] + "..."
        _safe_print(f"\n#{i}  score={hit['score']:.4f}")
        _safe_print(f"  来源: {hit['source']}")
        _safe_print(f"  章节: {hit['heading_path'] or '(无标题)'}")
        _safe_print(f"  内容: {preview}")


def main() -> None:
    parser = argparse.ArgumentParser(description="RAG 检索演示")
    parser.add_argument("-q", "--query", required=True, help="用户问题")
    parser.add_argument("-k", "--top-k", type=int, default=config.SEARCH_TOP_K, help="返回条数")
    args = parser.parse_args()
    run_search(args.query, top_k=args.top_k)


if __name__ == "__main__":
    main()
