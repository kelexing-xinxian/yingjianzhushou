"""高级检索流水线：并行三路召回 → RRF → Rerank → 阈值过滤。"""
from __future__ import annotations

import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from src.embedding import encode_documents, encode_queries
from src.milvus_store import search as milvus_search
from src.milvus_store import search_images as milvus_search_images
from src.retrieval.hyde import generate_hyde_document
from src.retrieval.query_rewrite import rewrite_and_expand
from src.retrieval.rerank import rerank_candidates


def _chunk_key(hit: dict[str, Any]) -> str:
    if (hit.get("source_type") or "") == "image" or hit.get("modality") == "image":
        return "img|" + str(hit.get("image_id") or hit.get("chunk_id") or hit.get("id") or "")
    return str(hit.get("chunk_id") or hit.get("id") or "") + "|" + (hit.get("text") or "")[:80]


def _rrf_fuse(
    ranked_lists: list[list[dict[str, Any]]],
    *,
    k: int = 60,
) -> list[dict[str, Any]]:
    """倒数排名融合 + 文档 ID 去重。"""
    scores: dict[str, float] = defaultdict(float)
    best: dict[str, dict[str, Any]] = {}
    for lst in ranked_lists:
        for rank, hit in enumerate(lst, start=1):
            key = _chunk_key(hit)
            if not key.strip("|"):
                continue
            scores[key] += 1.0 / (k + rank)
            prev = best.get(key)
            if prev is None or float(hit.get("score") or 0) > float(prev.get("score") or 0):
                best[key] = dict(hit)
    fused = []
    for key, rrf in sorted(scores.items(), key=lambda x: -x[1]):
        row = best[key]
        row["rrf_score"] = rrf
        fused.append(row)
    return fused


def _should_enable_hyde(query: str) -> tuple[bool, str]:
    """动态 HyDE：短问候关闭，产品操作/故障问句按需开启。"""
    if not config.RETRIEVAL_ENABLE_HYDE:
        return False, "全局开关关闭"
    q = (query or "").strip()
    if len(q) < 6:
        return False, "过短问句跳过 HyDE 以控耗时"

    multi_fault = sum(
        1
        for w in ("断触", "延迟", "压感", "配对", "升级", "驱动", "无法", "故障", "异常", "连不上", "调节")
        if w in q
    )
    if multi_fault >= 1 and any(w in q for w in ("怎么", "如何", "什么", "为何", "方法", "步骤")):
        return True, "操作/故障类问句，启用 HyDE 提升召回"
    if multi_fault >= 2 or ("和" in q and ("怎么" in q or "如何" in q)) or len(q) >= config.RETRIEVAL_HYDE_MIN_CHARS:
        return True, "复杂/多故障或中长问句，启用 HyDE"
    if len(q) >= 16:
        return True, "中长问句启用 HyDE"
    return False, "简单问句跳过 HyDE"


def _search_images_for_query(query: str) -> list[dict[str, Any]]:
    """CLIP 文搜图；失败返回空。"""
    if not getattr(config, "ENABLE_IMAGE_RETRIEVAL", True):
        return []
    try:
        from src.clip_embedding import encode_text_clip
        from src.image_assets import image_api_url

        vec = encode_text_clip([query])[0]
        hits = milvus_search_images(vec, top_k=config.IMAGE_SEARCH_TOP_K) or []
        out: list[dict[str, Any]] = []
        for h in hits:
            row = dict(h)
            row["source_type"] = "image"
            path = row.get("image_path") or ""
            if path:
                row["image_url"] = image_api_url(path)
            # 加权：写入 rrf 前的伪排名分
            row["_image_branch"] = True
            out.append(row)
        return out
    except Exception as exc:  # noqa: BLE001
        print(f"[Retrieval] 图片召回跳过: {exc}")
        return []


def _fuse_text_and_images(
    text_hits: list[dict[str, Any]],
    image_hits: list[dict[str, Any]],
    *,
    top_k: int,
) -> list[dict[str, Any]]:
    """文本与图片 RRF 融合；图片权重由 IMAGE_FUSION_WEIGHT 体现为重复计入。"""
    if not image_hits:
        return text_hits[:top_k]
    weight = float(getattr(config, "IMAGE_FUSION_WEIGHT", 0.3) or 0.3)
    # 将图片列表按权重复制进 RRF：权重越高，等效排名越靠前
    lists = [text_hits]
    if weight > 0:
        lists.append(image_hits)
    fused = _rrf_fuse(lists, k=config.RETRIEVAL_RRF_K)
    # 对纯图片命中略抬升 rrf（按 weight）
    for h in fused:
        if h.get("_image_branch") or h.get("source_type") == "image":
            h["rrf_score"] = float(h.get("rrf_score") or 0) * (1.0 + weight)
    fused.sort(key=lambda x: -float(x.get("rrf_score") or 0))
    return fused[: max(top_k, top_k + len(image_hits))]


def _search_one(vec: list[float], top_k: int) -> list[dict[str, Any]]:
    if getattr(config, "MILVUS_LOCAL_FALLBACK", False):
        from src.local_vector_store import search as local_search

        return local_search(vec, top_k=top_k)
    try:
        return milvus_search(vec, top_k=top_k) or []
    except Exception as exc:  # noqa: BLE001
        print(f"[Retrieval] 单路召回失败: {exc}")
        try:
            from src.local_vector_store import search as local_search

            return local_search(vec, top_k=top_k)
        except Exception as local_exc:  # noqa: BLE001
            print(f"[Retrieval] 本地向量后备失败: {local_exc}")
            return []


def retrieve(
    query: str,
    top_k: int | None = None,
    *,
    history_text: str = "",
) -> dict[str, Any]:
    """
    返回:
      hits: 最终证据列表
      debug: 改写/扩展/HyDE/召回信息
    """
    t0 = time.perf_counter()
    q = (query or "").strip()
    top_k = top_k or config.SEARCH_TOP_K
    debug: dict[str, Any] = {
        "original_query": q,
        "rewrite": q,
        "expansions": [],
        "hyde_used": False,
        "hyde_preview": "",
        "hyde_reason": "",
        "rewrite_llm": False,
        "recall_lists": 0,
        "candidate_count": 0,
        "rerank_backend": "none",
        "dropped_by_threshold": 0,
        "final_top_k": 0,
        "parallel": bool(config.RETRIEVAL_PARALLEL),
        "elapsed_ms": 0,
    }
    if not q:
        return {"hits": [], "debug": debug}

    # Query 增强：滑动窗口历史注入改写，消歧指代/机型
    rw = rewrite_and_expand(q, history_text=history_text or "")
    rewrite = rw.get("rewrite") or q
    expansions = list(rw.get("expansions") or [])
    debug["rewrite"] = rewrite
    debug["expansions"] = expansions
    debug["rewrite_llm"] = bool(rw.get("used_llm"))
    debug["history_used"] = bool((history_text or "").strip())

    # 三路语义：原生 Query / 上下文增强 Query / 动态开关 HyDE
    native_queries = [q]
    enhanced_queries = [rewrite] + [e for e in expansions if e and e != rewrite and e != q]

    per = config.RETRIEVAL_RECALL_PER_QUERY
    ranked_lists: list[list[dict[str, Any]]] = []
    branch_meta: list[dict[str, Any]] = []

    def _embed_and_search(texts: list[str], branch: str) -> tuple[list[list[dict[str, Any]]], list[dict[str, Any]]]:
        if not texts:
            return [], []
        out: list[list[dict[str, Any]]] = []
        meta: list[dict[str, Any]] = []
        try:
            vecs = encode_queries(texts)
        except Exception as exc:  # noqa: BLE001
            print(f"[Retrieval] {branch} 向量化失败: {exc}")
            return [], []
        if config.RETRIEVAL_PARALLEL and len(vecs) > 1:
            with ThreadPoolExecutor(max_workers=min(4, len(vecs))) as pool:
                futs = {pool.submit(_search_one, list(v), per): i for i, v in enumerate(vecs)}
                tmp: dict[int, list] = {}
                for fut in as_completed(futs):
                    tmp[futs[fut]] = fut.result()
                for i in range(len(vecs)):
                    hits = tmp.get(i) or []
                    if hits:
                        out.append(hits)
                        meta.append({"branch": branch, "query": texts[i], "hits": len(hits)})
        else:
            for i, v in enumerate(vecs):
                hits = _search_one(list(v), per)
                if hits:
                    out.append(hits)
                    meta.append({"branch": branch, "query": texts[i], "hits": len(hits)})
        return out, meta

    def _hyde_branch() -> tuple[list[list[dict[str, Any]]], list[dict[str, Any]], dict[str, Any]]:
        """动态 HyDE：生成假设文档 → 文档向量召回。返回 (lists, meta, debug_patch)。"""
        use_hyde, hyde_reason = _should_enable_hyde(q)
        patch: dict[str, Any] = {"hyde_reason": hyde_reason, "hyde_used": False, "hyde_preview": ""}
        if not use_hyde:
            return [], [], patch
        hyde_prompt = rewrite
        if history_text:
            hyde_prompt = f"{rewrite}\n（上下文摘要：{history_text[:120]}）"
        hyde_doc = generate_hyde_document(hyde_prompt)
        if not hyde_doc:
            return [], [], patch
        patch["hyde_used"] = True
        patch["hyde_preview"] = hyde_doc[:120]
        try:
            h_vec = encode_documents([hyde_doc])[0]
            h_hits = _search_one(list(h_vec), per)
            if h_hits:
                return (
                    [h_hits],
                    [{"branch": "hyde", "query": "假设文档", "hits": len(h_hits)}],
                    patch,
                )
        except Exception as exc:  # noqa: BLE001
            print(f"[Retrieval] HyDE 召回失败: {exc}")
        return [], [], patch

    # 真三路并行：原生 / 增强 / HyDE（动态开关）同池提交
    use_hyde_flag, hyde_skip_reason = _should_enable_hyde(q)
    debug["hyde_reason"] = hyde_skip_reason

    def _consume_branch(result: Any, *, is_hyde: bool = False) -> None:
        if is_hyde:
            lists, meta, patch = result
            debug.update(patch)
            ranked_lists.extend(lists)
            branch_meta.extend(meta)
        else:
            lists, meta = result
            ranked_lists.extend(lists)
            branch_meta.extend(meta)

    if config.RETRIEVAL_PARALLEL:
        with ThreadPoolExecutor(max_workers=3) as pool:
            fut_native = pool.submit(_embed_and_search, native_queries, "native")
            fut_enh = pool.submit(_embed_and_search, enhanced_queries, "enhanced")
            fut_map = {fut_native: False, fut_enh: False}
            if use_hyde_flag:
                fut_hyde = pool.submit(_hyde_branch)
                fut_map[fut_hyde] = True
            for fut in as_completed(fut_map):
                _consume_branch(fut.result(), is_hyde=fut_map[fut])
    else:
        _consume_branch(_embed_and_search(native_queries, "native"))
        _consume_branch(_embed_and_search(enhanced_queries, "enhanced"))
        if use_hyde_flag:
            _consume_branch(_hyde_branch(), is_hyde=True)

    debug["recall_lists"] = len(ranked_lists)
    debug["branch_meta"] = branch_meta

    if not ranked_lists:
        try:
            vec = encode_queries([q])[0]
            hits = _search_one(list(vec), top_k)
            img_hits = _search_images_for_query(q)
            debug["image_recall"] = len(img_hits)
            if img_hits:
                hits = _fuse_text_and_images(hits, img_hits, top_k=top_k)
                debug["image_fused"] = True
            debug["rerank_backend"] = "fallback-single"
            debug["final_top_k"] = len(hits)
            debug["elapsed_ms"] = int((time.perf_counter() - t0) * 1000)
            return {"hits": hits, "debug": debug}
        except Exception:  # noqa: BLE001
            debug["elapsed_ms"] = int((time.perf_counter() - t0) * 1000)
            return {"hits": [], "debug": debug}

    fused = _rrf_fuse(ranked_lists, k=config.RETRIEVAL_RRF_K)
    pool = fused[: config.RETRIEVAL_CANDIDATE_POOL]
    debug["candidate_count"] = len(pool)

    # 多取一些再阈值过滤
    fetch_k = max(top_k * 2, top_k + 3)
    ranked, backend = rerank_candidates(rewrite, pool, top_k=fetch_k)
    debug["rerank_backend"] = backend

    thr = config.RERANK_SCORE_THRESHOLD
    filtered: list[dict[str, Any]] = []
    dropped = 0
    for h in ranked:
        score = h.get("rerank_score")
        if score is None:
            filtered.append(h)
            continue
        # lightweight 分数量纲较小，阈值放宽
        local_thr = thr if backend in ("flag", "sentence-transformers") else min(thr, 0.02)
        if float(score) < local_thr:
            dropped += 1
            continue
        filtered.append(h)

    # 动态 Top-K：按证据平均长度粗估 prompt 预算
    avg_len = 0
    if filtered:
        avg_len = sum(len(h.get("text") or "") for h in filtered[:10]) / min(10, len(filtered))
    budget_chars = 4500
    dyn_k = top_k
    if avg_len > 0:
        dyn_k = max(2, min(top_k, int(budget_chars / max(avg_len, 200))))
    hits = filtered[:dyn_k]
    # 若阈值过严导致空结果，回退未过滤 Top-K
    if not hits and ranked:
        hits = ranked[:top_k]
        dropped = 0

    debug["dropped_by_threshold"] = dropped
    debug["final_top_k"] = len(hits)
    debug["filtered_scores"] = [
        round(float(h.get("rerank_score") or h.get("rrf_score") or 0), 4) for h in hits
    ]

    # 文搜图 + 与文本证据融合
    img_hits = _search_images_for_query(rewrite or q)
    debug["image_recall"] = len(img_hits)
    if img_hits:
        merged = _fuse_text_and_images(hits, img_hits, top_k=top_k)
        # 保证至少保留原文本命中的主体，图片穿插其中
        hits = merged[: max(dyn_k + min(2, len(img_hits)), top_k)]
        debug["final_top_k"] = len(hits)
        debug["image_fused"] = True
    else:
        debug["image_fused"] = False

    debug["elapsed_ms"] = int((time.perf_counter() - t0) * 1000)
    return {"hits": hits, "debug": debug}
