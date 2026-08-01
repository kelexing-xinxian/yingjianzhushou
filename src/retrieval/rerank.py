"""候选文档重排：本地 BGE-Reranker 优先，否则轻量融合（避免在线拉取卡住）。"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config

_reranker = None
_reranker_backend: str | None = None
_load_attempted = False


def _load_reranker():
    """仅在本地模型目录存在时加载，禁止默认同步下载 HF。"""
    global _reranker, _reranker_backend, _load_attempted
    if _load_attempted:
        return _reranker
    _load_attempted = True

    local = Path(config.RERANK_LOCAL_DIR)
    if not local.exists():
        print(f"[Rerank] 本地模型不存在 ({local})，使用轻量重排")
        _reranker_backend = "lightweight"
        _reranker = None
        return None

    model_path = str(local)
    try:
        from FlagEmbedding import FlagReranker  # type: ignore

        _reranker = FlagReranker(model_path, use_fp16=False)
        _reranker_backend = "flag"
        print(f"[Rerank] FlagReranker 已加载: {model_path}")
        return _reranker
    except Exception as exc:  # noqa: BLE001
        print(f"[Rerank] FlagEmbedding 不可用: {exc}")

    try:
        from sentence_transformers import CrossEncoder  # type: ignore

        _reranker = CrossEncoder(model_path, max_length=config.RERANK_MAX_LEN)
        _reranker_backend = "st"
        print(f"[Rerank] CrossEncoder 已加载: {model_path}")
        return _reranker
    except Exception as exc:  # noqa: BLE001
        print(f"[Rerank] CrossEncoder 不可用，轻量重排: {exc}")
        _reranker_backend = "lightweight"
        _reranker = None
        return None


def _keyword_overlap(query: str, text: str) -> float:
    toks = [t for t in re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{2,}", query.lower())]
    if not toks:
        return 0.0
    blob = (text or "").lower()
    hit = sum(1 for t in toks if t in blob)
    return hit / max(1, len(toks))


def _lightweight_rerank(query: str, candidates: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    scored: list[tuple[float, dict[str, Any]]] = []
    for c in candidates:
        vec_s = float(c.get("rrf_score") or c.get("score") or 0.0)
        kw = _keyword_overlap(query, c.get("text") or "")
        final = 0.65 * vec_s + 0.35 * kw
        row = dict(c)
        row["rerank_score"] = final
        scored.append((final, row))
    scored.sort(key=lambda x: -x[0])
    return [r for _, r in scored[:top_k]]


def rerank_candidates(
    query: str,
    candidates: list[dict[str, Any]],
    *,
    top_k: int = 5,
) -> tuple[list[dict[str, Any]], str]:
    """对候选重排，返回 (hits, backend_name)。"""
    if not candidates:
        return [], "empty"
    if not config.RETRIEVAL_ENABLE_RERANK:
        return candidates[:top_k], "disabled"

    model = _load_reranker()
    pairs = [[query, (c.get("text") or "")[: config.RERANK_MAX_LEN]] for c in candidates]

    if model is not None and _reranker_backend == "flag":
        try:
            scores = model.compute_score(pairs, normalize=True)
            if isinstance(scores, float):
                scores = [scores]
            ranked = []
            for c, s in zip(candidates, scores):
                row = dict(c)
                row["rerank_score"] = float(s)
                ranked.append(row)
            ranked.sort(key=lambda x: -float(x.get("rerank_score") or 0))
            return ranked[:top_k], "flag"
        except Exception as exc:  # noqa: BLE001
            print(f"[Rerank] Flag 推理失败，降级: {exc}")

    if model is not None and _reranker_backend == "st":
        try:
            scores = model.predict(pairs)
            ranked = []
            for c, s in zip(candidates, scores):
                row = dict(c)
                row["rerank_score"] = float(s)
                ranked.append(row)
            ranked.sort(key=lambda x: -float(x.get("rerank_score") or 0))
            return ranked[:top_k], "sentence-transformers"
        except Exception as exc:  # noqa: BLE001
            print(f"[Rerank] ST 推理失败，降级: {exc}")

    return _lightweight_rerank(query, candidates, top_k), "lightweight"
