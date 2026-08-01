#!/usr/bin/env python
"""将现有 chunks.jsonl 向量化并同步到 Milvus + MySQL。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.chunking import load_chunks_jsonl
from src.embedding import encode_documents
from src.milvus_store import insert_chunks
from src.mysql_store import count_chunks, ensure_database_and_tables


def main() -> None:
    ensure_database_and_tables()
    chunks = load_chunks_jsonl()
    print(f"[Sync] 切块 {len(chunks)} 条，开始向量化…")
    vectors = encode_documents([c["text"] for c in chunks])
    n = insert_chunks(chunks, vectors)
    print(f"[Sync] Milvus+MySQL 完成: {n} 条；MySQL 当前 count={count_chunks()}")


if __name__ == "__main__":
    main()
