"""Milvus Lite：建表、写入向量、相似度检索。"""
from __future__ import annotations

import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config

_CLIENTS: dict[str, Any] = {}
_CLIENTS_LOCK = threading.Lock()


def get_client(db_path: Path | str | None = None):
    from pymilvus import MilvusClient

    db_path = Path(db_path or config.MILVUS_DB).resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    key = str(db_path)
    client = _CLIENTS.get(key)
    if client is not None:
        return client
    with _CLIENTS_LOCK:
        client = _CLIENTS.get(key)
        if client is None:
            client = MilvusClient(key)
            _CLIENTS[key] = client
        return client


def _reset_milvus_db(db_path: Path | None = None) -> None:
    """关闭并清空本地 Milvus Lite 目录（规避 Windows drop_collection 重命名错误）。"""
    db_path = Path(db_path or config.MILVUS_DB).resolve()
    key = str(db_path)
    with _CLIENTS_LOCK:
        client = _CLIENTS.pop(key, None)
        if client is not None:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass
    if not db_path.exists():
        return
    for _ in range(5):
        try:
            shutil.rmtree(db_path)
            print(f"[Milvus] 已清空本地库: {db_path}")
            return
        except Exception as exc:  # noqa: BLE001
            print(f"[Milvus] 清空重试: {exc}")
            time.sleep(0.5)
    raise RuntimeError(f"无法删除 Milvus 目录: {db_path}")


def ensure_collection(
    client=None,
    *,
    collection_name: str = config.COLLECTION_NAME,
    dim: int = config.BGE_DIM,
    metric_type: str = config.MILVUS_METRIC,
    drop_if_exists: bool = False,
):
    """创建 collection（向量维度需与 BGE 一致，默认 1024）。"""
    from pymilvus import DataType

    client = client or get_client()
    if client.has_collection(collection_name):
        if drop_if_exists:
            try:
                client.drop_collection(collection_name)
                print(f"[Milvus] 已删除旧 collection: {collection_name}")
            except Exception as exc:  # noqa: BLE001
                print(f"[Milvus] drop_collection 失败，改为重建本地库: {exc}")
                try:
                    client.close()
                except Exception:  # noqa: BLE001
                    pass
                _reset_milvus_db()
                client = get_client()
        else:
            print(f"[Milvus] collection 已存在: {collection_name}")
            return client

    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field(field_name="id", datatype=DataType.INT64, is_primary=True)
    schema.add_field(field_name="vector", datatype=DataType.FLOAT_VECTOR, dim=dim)
    schema.add_field(field_name="text", datatype=DataType.VARCHAR, max_length=65535)
    schema.add_field(field_name="source", datatype=DataType.VARCHAR, max_length=1024)
    schema.add_field(field_name="heading_path", datatype=DataType.VARCHAR, max_length=2048)
    schema.add_field(field_name="chunk_id", datatype=DataType.VARCHAR, max_length=64)

    index_params = client.prepare_index_params()
    index_params.add_index(
        field_name="vector",
        index_type="AUTOINDEX",
        metric_type=metric_type,
    )

    client.create_collection(
        collection_name=collection_name,
        schema=schema,
        index_params=index_params,
    )
    print(f"[Milvus] 已创建 collection={collection_name}, dim={dim}, metric={metric_type}")
    return client


def insert_chunks(
    chunks: Sequence[dict],
    vectors: Sequence[Sequence[float]],
    *,
    client=None,
    collection_name: str = config.COLLECTION_NAME,
    batch_size: int = config.INSERT_BATCH_SIZE,
) -> int:
    """将切块文本与向量写入 Milvus。"""
    if len(chunks) != len(vectors):
        raise ValueError(f"切块数 ({len(chunks)}) 与向量数 ({len(vectors)}) 不一致")

    # 重建入库更稳妥（尤其 Windows Milvus Lite）
    if client is not None:
        try:
            client.close()
        except Exception:  # noqa: BLE001
            pass
    _reset_milvus_db()
    client = get_client()
    ensure_collection(client, collection_name=collection_name, drop_if_exists=False)

    total = 0
    for i in range(0, len(chunks), batch_size):
        batch_chunks = chunks[i : i + batch_size]
        batch_vecs = vectors[i : i + batch_size]
        rows: list[dict[str, Any]] = []
        for j, (c, v) in enumerate(zip(batch_chunks, batch_vecs)):
            if len(v) != config.BGE_DIM:
                raise ValueError(f"向量维度 {len(v)} != 期望 {config.BGE_DIM}")
            text = c.get("text", "")
            if len(text) > 65000:
                text = text[:65000]
            rows.append(
                {
                    "id": i + j,
                    "vector": list(v),
                    "text": text,
                    "source": str(c.get("source", ""))[:1024],
                    "heading_path": str(c.get("heading_path", ""))[:2048],
                    "chunk_id": str(c.get("chunk_id", ""))[:64],
                }
            )
        client.insert(collection_name=collection_name, data=rows)
        total += len(rows)
        print(f"[Milvus] 已写入 {total}/{len(chunks)}")

    print(f"[Milvus] 入库完成: {total} 条 → {config.MILVUS_DB}")

    # 同步持久化到本地 MySQL（文本 + 来源 + 向量）
    try:
        from src.mysql_store import replace_chunks as mysql_replace_chunks

        mysql_replace_chunks(chunks, vectors, collection_name=collection_name)
    except Exception as exc:  # noqa: BLE001
        print(f"[MySQL] 同步失败（Milvus 已写入成功）: {exc}")

    return total


def search(
    query_vector: Sequence[float],
    *,
    client=None,
    collection_name: str = config.COLLECTION_NAME,
    top_k: int = config.SEARCH_TOP_K,
    output_fields: list[str] | None = None,
) -> list[dict]:
    """向量相似度检索，返回含 text / score 等字段的命中列表。"""
    client = client or get_client()
    if not client.has_collection(collection_name):
        raise RuntimeError(f"collection 不存在: {collection_name}，请先执行 build_kb.py")

    try:
        client.load_collection(collection_name=collection_name)
    except Exception as exc:  # noqa: BLE001
        print(f"[Milvus] load_collection 提示: {exc}")

    output_fields = output_fields or ["text", "source", "heading_path", "chunk_id"]
    results = client.search(
        collection_name=collection_name,
        data=[list(query_vector)],
        limit=top_k,
        output_fields=output_fields,
    )
    hits: list[dict] = []
    for hit in results[0]:
        entity = hit.get("entity") or {}
        hits.append(
            {
                "id": hit.get("id"),
                "score": hit.get("distance"),
                "text": entity.get("text", ""),
                "source": entity.get("source", ""),
                "heading_path": entity.get("heading_path", ""),
                "chunk_id": entity.get("chunk_id", ""),
            }
        )
    return hits


def ensure_image_collection(
    client=None,
    *,
    collection_name: str | None = None,
    dim: int | None = None,
    metric_type: str | None = None,
    drop_if_exists: bool = False,
):
    """创建图片 collection（Chinese-CLIP 维度），禁止整库 rm。"""
    from pymilvus import DataType

    collection_name = collection_name or config.IMAGE_COLLECTION_NAME
    dim = dim or config.CLIP_DIM
    metric_type = metric_type or config.MILVUS_METRIC
    client = client or get_client()

    if client.has_collection(collection_name):
        if drop_if_exists:
            try:
                client.drop_collection(collection_name)
                print(f"[Milvus] 已删除图片 collection: {collection_name}")
            except Exception as exc:  # noqa: BLE001
                print(f"[Milvus] drop 图片 collection 失败: {exc}")
                raise
        else:
            print(f"[Milvus] 图片 collection 已存在: {collection_name}")
            return client

    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field(field_name="id", datatype=DataType.INT64, is_primary=True)
    schema.add_field(field_name="vector", datatype=DataType.FLOAT_VECTOR, dim=dim)
    schema.add_field(field_name="image_id", datatype=DataType.VARCHAR, max_length=64)
    schema.add_field(field_name="image_path", datatype=DataType.VARCHAR, max_length=1024)
    schema.add_field(field_name="caption", datatype=DataType.VARCHAR, max_length=4096)
    schema.add_field(field_name="source", datatype=DataType.VARCHAR, max_length=1024)
    schema.add_field(field_name="heading_path", datatype=DataType.VARCHAR, max_length=2048)
    schema.add_field(field_name="parent_chunk_id", datatype=DataType.VARCHAR, max_length=64)
    schema.add_field(field_name="modality", datatype=DataType.VARCHAR, max_length=16)

    index_params = client.prepare_index_params()
    index_params.add_index(
        field_name="vector",
        index_type="AUTOINDEX",
        metric_type=metric_type,
    )
    client.create_collection(
        collection_name=collection_name,
        schema=schema,
        index_params=index_params,
    )
    print(f"[Milvus] 已创建图片 collection={collection_name}, dim={dim}")
    return client


def insert_image_chunks(
    records: Sequence[dict],
    vectors: Sequence[Sequence[float]],
    *,
    client=None,
    collection_name: str | None = None,
    batch_size: int = config.INSERT_BATCH_SIZE,
    drop_if_exists: bool = True,
) -> int:
    """写入图片向量。只 drop 图片 collection，绝不 _reset_milvus_db。"""
    if len(records) != len(vectors):
        raise ValueError(f"图片数 ({len(records)}) 与向量数 ({len(vectors)}) 不一致")
    if not records:
        print("[Milvus] 无图片记录，跳过图片入库")
        return 0

    collection_name = collection_name or config.IMAGE_COLLECTION_NAME
    client = client or get_client()
    ensure_image_collection(
        client,
        collection_name=collection_name,
        drop_if_exists=drop_if_exists,
    )

    total = 0
    for i in range(0, len(records), batch_size):
        batch_recs = records[i : i + batch_size]
        batch_vecs = vectors[i : i + batch_size]
        rows: list[dict[str, Any]] = []
        for j, (r, v) in enumerate(zip(batch_recs, batch_vecs)):
            if len(v) != config.CLIP_DIM:
                raise ValueError(f"图片向量维度 {len(v)} != 期望 {config.CLIP_DIM}")
            caption = str(r.get("caption") or "")[:4000]
            rows.append(
                {
                    "id": i + j,
                    "vector": list(v),
                    "image_id": str(r.get("image_id") or "")[:64],
                    "image_path": str(r.get("rel_path") or r.get("image_path") or "")[
                        :1024
                    ],
                    "caption": caption,
                    "source": str(r.get("source_doc") or r.get("source") or "")[:1024],
                    "heading_path": str(r.get("heading_path") or "")[:2048],
                    "parent_chunk_id": str(r.get("parent_chunk_id") or "")[:64],
                    "modality": "image",
                }
            )
        client.insert(collection_name=collection_name, data=rows)
        total += len(rows)
        print(f"[Milvus] 图片已写入 {total}/{len(records)}")

    print(f"[Milvus] 图片入库完成: {total} 条 → {collection_name}")

    try:
        from src.mysql_store import replace_images as mysql_replace_images

        mysql_replace_images(records, vectors, collection_name=collection_name)
    except Exception as exc:  # noqa: BLE001
        print(f"[MySQL] 图片同步失败（Milvus 已写入成功）: {exc}")

    return total


def search_images(
    query_vector: Sequence[float],
    *,
    client=None,
    collection_name: str | None = None,
    top_k: int | None = None,
) -> list[dict]:
    """文搜图：CLIP 文本向量检索图片 collection。"""
    collection_name = collection_name or config.IMAGE_COLLECTION_NAME
    top_k = top_k or config.IMAGE_SEARCH_TOP_K
    client = client or get_client()
    if not client.has_collection(collection_name):
        return []

    try:
        client.load_collection(collection_name=collection_name)
    except Exception as exc:  # noqa: BLE001
        print(f"[Milvus] load 图片 collection 提示: {exc}")

    results = client.search(
        collection_name=collection_name,
        data=[list(query_vector)],
        limit=top_k,
        output_fields=[
            "image_id",
            "image_path",
            "caption",
            "source",
            "heading_path",
            "parent_chunk_id",
            "modality",
        ],
    )
    hits: list[dict] = []
    for hit in results[0]:
        entity = hit.get("entity") or {}
        hits.append(
            {
                "id": hit.get("id"),
                "score": hit.get("distance"),
                "chunk_id": entity.get("image_id") or "",
                "image_id": entity.get("image_id") or "",
                "image_path": entity.get("image_path") or "",
                "text": entity.get("caption") or "",
                "caption": entity.get("caption") or "",
                "source": entity.get("source") or "",
                "heading_path": entity.get("heading_path") or "",
                "parent_chunk_id": entity.get("parent_chunk_id") or "",
                "source_type": "image",
                "modality": "image",
            }
        )
    return hits


if __name__ == "__main__":
    c = get_client()
    print(f"[Milvus] connected: {config.MILVUS_DB}")
    print(f"[Milvus] collections: {c.list_collections()}")
