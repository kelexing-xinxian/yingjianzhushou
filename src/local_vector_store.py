"""Portable NumPy vector search used when Milvus Lite cannot open the workspace path."""
from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Any, Sequence

import config
from src.chunking import load_chunks_jsonl

_LOCK = threading.Lock()
_CHUNKS: list[dict[str, Any]] | None = None
_VECTORS: Any = None
_FINGERPRINT = ""


def _fingerprint(path: Path) -> str:
    if not path.is_file():
        return "missing"
    stat = path.stat()
    raw = f"{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}|{config.BGE_MODEL_ID}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _load_or_build() -> tuple[list[dict[str, Any]], Any]:
    global _CHUNKS, _VECTORS, _FINGERPRINT
    import numpy as np

    fp = _fingerprint(config.CHUNKS_JSONL)
    if _CHUNKS is not None and _VECTORS is not None and _FINGERPRINT == fp:
        return _CHUNKS, _VECTORS
    with _LOCK:
        if _CHUNKS is not None and _VECTORS is not None and _FINGERPRINT == fp:
            return _CHUNKS, _VECTORS
        chunks = load_chunks_jsonl(config.CHUNKS_JSONL)
        vectors = None
        if config.LOCAL_VECTOR_CACHE.is_file() and config.LOCAL_VECTOR_META.is_file():
            try:
                meta = json.loads(config.LOCAL_VECTOR_META.read_text(encoding="utf-8"))
                cached = np.load(config.LOCAL_VECTOR_CACHE, allow_pickle=False)
                if meta.get("fingerprint") == fp and cached.shape == (len(chunks), config.BGE_DIM):
                    vectors = cached.astype("float32", copy=False)
            except Exception:
                vectors = None
        if vectors is None:
            from src.embedding import encode_documents

            rows = encode_documents([str(c.get("text") or "") for c in chunks]) if chunks else []
            vectors = np.asarray(rows, dtype="float32")
            config.CHUNKS_DIR.mkdir(parents=True, exist_ok=True)
            np.save(config.LOCAL_VECTOR_CACHE, vectors, allow_pickle=False)
            config.LOCAL_VECTOR_META.write_text(
                json.dumps({"fingerprint": fp, "count": len(chunks), "dim": config.BGE_DIM}, ensure_ascii=False),
                encoding="utf-8",
            )
        _CHUNKS, _VECTORS, _FINGERPRINT = chunks, vectors, fp
        return chunks, vectors


def search(query_vector: Sequence[float], *, top_k: int = 5) -> list[dict[str, Any]]:
    import numpy as np

    chunks, vectors = _load_or_build()
    if not chunks or getattr(vectors, "size", 0) == 0:
        return []
    q = np.asarray(list(query_vector), dtype="float32")
    if q.size != vectors.shape[1]:
        raise ValueError(f"query dim {q.size} != local vector dim {vectors.shape[1]}")
    q_norm = float(np.linalg.norm(q))
    if q_norm > 1e-12:
        q = q / q_norm
    scores = vectors @ q
    order = np.argsort(-scores)[: max(1, int(top_k))]
    out: list[dict[str, Any]] = []
    for idx in order.tolist():
        row = dict(chunks[idx])
        row["id"] = idx
        row["score"] = float(scores[idx])
        out.append(row)
    return out


def invalidate() -> None:
    global _CHUNKS, _VECTORS, _FINGERPRINT
    with _LOCK:
        _CHUNKS, _VECTORS, _FINGERPRINT = None, None, ""
