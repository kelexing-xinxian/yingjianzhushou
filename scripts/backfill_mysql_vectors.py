#!/usr/bin/env python
"""仅为 MySQL 中尚无向量的切片补写 embedding（分批，避免 Windows 崩溃）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config
from src.embedding import encode_documents
from src.mysql_store import count_chunks, ensure_database_and_tables, get_connection


def main() -> None:
    ensure_database_and_tables()
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT chunk_id, text_content FROM kb_chunks "
                "WHERE collection_name=%s AND (embedding_dim IS NULL OR embedding_dim=0 "
                " OR embedding_json IS NULL) ORDER BY id",
                (config.COLLECTION_NAME,),
            )
            pending = cur.fetchall()
        print(f"[MySQL] 待补向量: {len(pending)} / 总 {count_chunks()}")
        if not pending:
            print("[MySQL] 无需补写")
            return

        bs = 8
        for i in range(0, len(pending), bs):
            part = pending[i : i + bs]
            texts = [r["text_content"] or "" for r in part]
            vecs = encode_documents(texts)
            with conn.cursor() as cur:
                for row, vec in zip(part, vecs):
                    cur.execute(
                        "UPDATE kb_chunks SET embedding_dim=%s, embedding_json=%s, model_id=%s "
                        "WHERE chunk_id=%s",
                        (
                            len(vec),
                            json.dumps(list(vec), ensure_ascii=False, separators=(",", ":")),
                            config.BGE_MODEL_ID,
                            row["chunk_id"],
                        ),
                    )
            conn.commit()
            print(f"[MySQL] 向量进度 {min(i + bs, len(pending))}/{len(pending)}")
        print(f"[MySQL] 完成，当前 count={count_chunks()}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
