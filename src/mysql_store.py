"""本地 MySQL：持久化 RAG 切片文本、来源、向量等源数据。"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config

try:
    import pymysql
except ImportError as exc:  # pragma: no cover
    raise SystemExit("请安装: pip install pymysql") from exc


DDL_CHUNKS = """
CREATE TABLE IF NOT EXISTS kb_chunks (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '自增主键',
  chunk_id VARCHAR(64) NOT NULL COMMENT '切片业务ID',
  text_content MEDIUMTEXT NOT NULL COMMENT '切片正文',
  source VARCHAR(1024) NOT NULL DEFAULT '' COMMENT '来源文件',
  heading_path VARCHAR(2048) NOT NULL DEFAULT '' COMMENT '标题路径',
  char_len INT NOT NULL DEFAULT 0 COMMENT '字符数',
  embedding_dim INT NOT NULL DEFAULT 0 COMMENT '向量维度',
  embedding_json LONGTEXT NULL COMMENT '向量 JSON 数组',
  collection_name VARCHAR(128) NOT NULL DEFAULT 'rag_kb' COMMENT '向量集合名',
  model_id VARCHAR(128) NOT NULL DEFAULT '' COMMENT '嵌入模型',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_chunk_id (chunk_id),
  KEY idx_source (source(191)),
  KEY idx_collection (collection_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
COMMENT='RAG 知识切片与向量源数据';
"""

DDL_IMAGES = """
CREATE TABLE IF NOT EXISTS kb_images (
  id BIGINT NOT NULL AUTO_INCREMENT COMMENT '自增主键',
  image_id VARCHAR(64) NOT NULL COMMENT '图片业务ID',
  image_path VARCHAR(1024) NOT NULL DEFAULT '' COMMENT '相对路径',
  caption TEXT NULL COMMENT '图注+OCR',
  ocr_text TEXT NULL COMMENT 'OCR原文',
  source VARCHAR(1024) NOT NULL DEFAULT '' COMMENT '来源文档',
  heading_path VARCHAR(2048) NOT NULL DEFAULT '' COMMENT '标题路径',
  parent_chunk_id VARCHAR(64) NOT NULL DEFAULT '' COMMENT '关联文本块',
  embedding_dim INT NOT NULL DEFAULT 0 COMMENT '向量维度',
  embedding_json LONGTEXT NULL COMMENT '向量 JSON',
  collection_name VARCHAR(128) NOT NULL DEFAULT 'officebook_images',
  model_id VARCHAR(128) NOT NULL DEFAULT '' COMMENT 'CLIP模型',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_image_id (image_id),
  KEY idx_collection (collection_name),
  KEY idx_parent (parent_chunk_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
COMMENT='RAG 操作手册图片与多模态向量';
"""


def get_connection(*, database: str | None = None):
    return pymysql.connect(
        host=config.MYSQL_HOST,
        port=config.MYSQL_PORT,
        user=config.MYSQL_USER,
        password=config.MYSQL_PASSWORD,
        database=database if database is not None else config.MYSQL_DATABASE,
        charset="utf8mb4",
        autocommit=False,
        cursorclass=pymysql.cursors.DictCursor,
    )


def ensure_database_and_tables() -> None:
    """创建库 yingjianzhushou 与 kb_chunks 表（若不存在）。"""
    conn = get_connection(database=None)
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{config.MYSQL_DATABASE}` "
                "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
            cur.execute(f"USE `{config.MYSQL_DATABASE}`")
            cur.execute(DDL_CHUNKS)
            cur.execute(DDL_IMAGES)
        conn.commit()
    finally:
        conn.close()


def replace_images(
    records: Sequence[dict[str, Any]],
    vectors: Sequence[Sequence[float]],
    *,
    collection_name: str | None = None,
    model_id: str | None = None,
) -> int:
    """全量替换写入 kb_images。"""
    if len(records) != len(vectors):
        raise ValueError(f"图片数 ({len(records)}) 与向量数 ({len(vectors)}) 不一致")
    ensure_database_and_tables()
    collection_name = collection_name or config.IMAGE_COLLECTION_NAME
    model_id = model_id or config.CLIP_MODEL_ID
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM kb_images WHERE collection_name=%s", (collection_name,)
            )
            sql = (
                "INSERT INTO kb_images "
                "(image_id, image_path, caption, ocr_text, source, heading_path, "
                " parent_chunk_id, embedding_dim, embedding_json, collection_name, model_id) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
            )
            rows = []
            for r, v in zip(records, vectors):
                rows.append(
                    (
                        str(r.get("image_id") or "")[:64],
                        str(r.get("rel_path") or r.get("image_path") or "")[:1024],
                        str(r.get("caption") or ""),
                        str(r.get("ocr_text") or ""),
                        str(r.get("source_doc") or r.get("source") or "")[:1024],
                        str(r.get("heading_path") or "")[:2048],
                        str(r.get("parent_chunk_id") or "")[:64],
                        len(v),
                        json.dumps(list(v), ensure_ascii=False),
                        collection_name,
                        model_id[:128],
                    )
                )
            if rows:
                cur.executemany(sql, rows)
        conn.commit()
        print(f"[MySQL] 图片入库完成: {len(records)} 条 → kb_images")
        return len(records)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def replace_chunks(
    chunks: Sequence[dict[str, Any]],
    vectors: Sequence[Sequence[float]],
    *,
    collection_name: str | None = None,
    model_id: str | None = None,
) -> int:
    """全量替换写入 MySQL（与 Milvus 重建入库一致）。"""
    if len(chunks) != len(vectors):
        raise ValueError(f"切块数 ({len(chunks)}) 与向量数 ({len(vectors)}) 不一致")

    ensure_database_and_tables()
    collection_name = collection_name or config.COLLECTION_NAME
    model_id = model_id or config.BGE_MODEL_ID

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(f"USE `{config.MYSQL_DATABASE}`")
            cur.execute("DELETE FROM kb_chunks WHERE collection_name=%s", (collection_name,))
            sql = (
                "INSERT INTO kb_chunks "
                "(chunk_id, text_content, source, heading_path, char_len, "
                " embedding_dim, embedding_json, collection_name, model_id) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)"
            )
            rows = []
            for c, v in zip(chunks, vectors):
                text = c.get("text") or ""
                if len(text) > 16_000_000:
                    text = text[:16_000_000]
                vec = list(v)
                rows.append(
                    (
                        str(c.get("chunk_id") or "")[:64],
                        text,
                        str(c.get("source") or "")[:1024],
                        str(c.get("heading_path") or "")[:2048],
                        int(c.get("char_len") or len(text)),
                        len(vec),
                        json.dumps(vec, ensure_ascii=False, separators=(",", ":")),
                        collection_name,
                        model_id[:128],
                    )
                )
            # 分批插入
            batch = 50
            total = 0
            for i in range(0, len(rows), batch):
                cur.executemany(sql, rows[i : i + batch])
                total += len(rows[i : i + batch])
                print(f"[MySQL] 已写入 {total}/{len(rows)}")
        conn.commit()
        print(f"[MySQL] 入库完成: {len(rows)} 条 → {config.MYSQL_DATABASE}.kb_chunks")
        return len(rows)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def load_stored_chunks(
    collection_name: str | None = None,
) -> tuple[list[dict[str, Any]], list[list[float]]]:
    """从 MySQL 读取已存切片与向量。"""
    ensure_database_and_tables()
    collection_name = collection_name or config.COLLECTION_NAME
    chunks: list[dict[str, Any]] = []
    vectors: list[list[float]] = []
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT chunk_id, text_content, source, heading_path, char_len, "
                "embedding_dim, embedding_json FROM kb_chunks "
                "WHERE collection_name=%s AND embedding_dim>0 AND embedding_json IS NOT NULL",
                (collection_name,),
            )
            for row in cur.fetchall() or []:
                try:
                    vec = json.loads(row["embedding_json"])
                except Exception:  # noqa: BLE001
                    continue
                if not isinstance(vec, list) or not vec:
                    continue
                chunks.append(
                    {
                        "chunk_id": row["chunk_id"],
                        "text": row["text_content"],
                        "source": row["source"],
                        "heading_path": row["heading_path"],
                        "char_len": row["char_len"],
                    }
                )
                vectors.append([float(x) for x in vec])
    finally:
        conn.close()
    return chunks, vectors


def load_stored_images(
    collection_name: str | None = None,
) -> tuple[list[dict[str, Any]], list[list[float]]]:
    """从 MySQL 读取已存图片记录与 CLIP 向量。"""
    ensure_database_and_tables()
    collection_name = collection_name or config.IMAGE_COLLECTION_NAME
    records: list[dict[str, Any]] = []
    vectors: list[list[float]] = []
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT image_id, image_path, caption, ocr_text, source, heading_path, "
                "parent_chunk_id, embedding_dim, embedding_json FROM kb_images "
                "WHERE collection_name=%s AND embedding_dim>0 AND embedding_json IS NOT NULL",
                (collection_name,),
            )
            for row in cur.fetchall() or []:
                try:
                    vec = json.loads(row["embedding_json"])
                except Exception:  # noqa: BLE001
                    continue
                if not isinstance(vec, list) or not vec:
                    continue
                records.append(
                    {
                        "image_id": row["image_id"],
                        "rel_path": row["image_path"],
                        "image_path": row["image_path"],
                        "caption": row["caption"] or "",
                        "ocr_text": row["ocr_text"] or "",
                        "source_doc": row["source"] or "",
                        "source": row["source"] or "",
                        "heading_path": row["heading_path"] or "",
                        "parent_chunk_id": row["parent_chunk_id"] or "",
                        "modality": "image",
                    }
                )
                vectors.append([float(x) for x in vec])
    finally:
        conn.close()
    return records, vectors


def count_chunks(collection_name: str | None = None) -> int:
    ensure_database_and_tables()
    collection_name = collection_name or config.COLLECTION_NAME
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS n FROM kb_chunks WHERE collection_name=%s",
                (collection_name,),
            )
            row = cur.fetchone() or {}
            return int(row.get("n") or 0)
    finally:
        conn.close()
