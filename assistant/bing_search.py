"""外网搜索：百度千帆「百度搜索」API（无 QIANFAN_API_KEY 时跳过）。

按用户目标产品检索：办公本问法锚定办公本；翻译机等其他硬件按目标产品检索，
不再强制改写成「智能办公本」。
"""
from __future__ import annotations

import re
from typing import Any

import config
import requests
from .product_scope import query_in_kb_scope, query_target_devices

_AD_RE = re.compile(
    r"(广告|促销|优惠券|点击领取|限时秒杀|赌博|色情|代开发票)",
    re.I,
)

_PRODUCT_ANCHORS = (
    "讯飞",
    "星火",
    "办公本",
    "智能办公本",
    "电磁笔",
    "手写本",
    "墨水屏",
    "T2",
    "X5",
    "X3",
    "Air",
    "翻译机",
    "翻译器",
    "录音笔",
    "iFLYTEK",
    "iflytek",
)

_OFFTOPIC_RE = re.compile(
    r"(新能源|电动车|汽车|自燃|磷酸铁锂|锂电池车|手机续航|手机省电|"
    r"充电宝|特斯拉|比亚迪|续航里程|油耗|充电桩|"
    r"智能手机|安卓手机|iPhone|华为手机|小米手机)",
    re.I,
)

_MODEL_RE = re.compile(r"\b(X5\s*Pro|X3\s*Pro|X5|X3|T2|Air)\b", re.I)


def web_search_configured() -> bool:
    return bool((config.QIANFAN_API_KEY or "").strip())


def bing_configured() -> bool:
    return web_search_configured()


def _split_fallback_items(value: Any) -> list[str]:
    if isinstance(value, (list, tuple)):
        raw = value
    else:
        raw = str(value or "").split(",")
    out: list[str] = []
    for item in raw:
        text = str(item or "").strip()
        if text and text not in out:
            out.append(text)
    return out


def _baidu_search_plans(primary_endpoint: str, primary_source: str) -> list[dict[str, str]]:
    endpoints = [primary_endpoint]
    endpoints.extend(_split_fallback_items(getattr(config, "QIANFAN_SEARCH_FALLBACK_ENDPOINTS", "")))
    sources = [primary_source]
    sources.extend(_split_fallback_items(getattr(config, "QIANFAN_SEARCH_FALLBACK_SOURCES", "")))

    plans: list[dict[str, str]] = []
    for endpoint in endpoints:
        if not endpoint:
            continue
        for source in sources:
            if not source:
                continue
            plan = {"endpoint": endpoint, "search_source": source}
            if plan not in plans:
                plans.append(plan)
    return plans


def _quota_or_provider_error(reason: str) -> bool:
    text = str(reason or "").lower()
    return any(
        token.lower() in text
        for token in (
            "quota",
            "额度",
            "free tier",
            "freetieronly",
            "insufficient",
            "no available quota",
            "次数",
            "余量",
            "api错误",
            "http 400",
            "http 403",
            "http 429",
        )
    )


def _qianfan_headers(key: str) -> dict[str, str]:
    return {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {key}",
        "X-Appbuilder-Authorization": f"Bearer {key}",
    }


def _collect_references(obj: Any) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    if isinstance(obj, dict):
        for key in ("references", "search_results", "web_search_results", "documents"):
            value = obj.get(key)
            if isinstance(value, list):
                refs.extend([x for x in value if isinstance(x, dict)])
        choices = obj.get("choices")
        if isinstance(choices, list):
            for choice in choices:
                if not isinstance(choice, dict):
                    continue
                refs.extend(_collect_references(choice.get("message") or {}))
                refs.extend(_collect_references(choice.get("delta") or {}))
        for key in ("result", "data", "output", "message"):
            value = obj.get(key)
            if isinstance(value, (dict, list)):
                refs.extend(_collect_references(value))
    elif isinstance(obj, list):
        for item in obj:
            refs.extend(_collect_references(item))
    dedup: list[dict[str, Any]] = []
    seen: set[str] = set()
    for ref in refs:
        marker = str(ref.get("url") or ref.get("id") or ref.get("title") or ref)
        if marker in seen:
            continue
        seen.add(marker)
        dedup.append(ref)
    return dedup


def _extract_generated_text(obj: dict[str, Any]) -> str:
    choices = obj.get("choices")
    if isinstance(choices, list):
        parts: list[str] = []
        for choice in choices:
            if not isinstance(choice, dict):
                continue
            message = choice.get("message")
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str) and content.strip():
                    parts.append(content.strip())
            content = choice.get("content")
            if isinstance(content, str) and content.strip():
                parts.append(content.strip())
        if parts:
            return "\n".join(parts)
    for key in ("content", "answer", "result", "text", "summary"):
        value = obj.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, dict):
            nested = _extract_generated_text(value)
            if nested:
                return nested
    return ""


def _search_ai_generation(
    query: str,
    *,
    key: str,
    top_n: int,
    relevance_query: str,
    debug: dict[str, Any],
) -> list[dict[str, Any]]:
    endpoint = str(getattr(config, "QIANFAN_AI_SEARCH_GENERATION_ENDPOINT", "") or "").strip()
    if not endpoint:
        return []
    model = str(getattr(config, "QIANFAN_AI_SEARCH_MODEL", "") or "").strip()
    payload: dict[str, Any] = {
        "messages": [
            {
                "role": "user",
                "content": (
                    query
                    + "\n请只基于可检索来源生成中文摘要，保留来源标题和链接；不要编造未检索到的型号、参数或价格。"
                ),
            }
        ],
        "stream": False,
    }
    if model:
        payload["model"] = model
    try:
        resp = requests.post(
            endpoint,
            headers=_qianfan_headers(key),
            json=payload,
            timeout=max(3, int(getattr(config, "QIANFAN_AI_SEARCH_TIMEOUT_SEC", 10))),
        )
        if resp.status_code != 200:
            debug["ai_generation_reason"] = f"HTTP {resp.status_code}: {resp.text[:200]}"
            return []
        data = resp.json() or {}
    except Exception as exc:  # noqa: BLE001
        debug["ai_generation_reason"] = f"请求失败: {exc}"
        return []
    if data.get("code") and not (data.get("choices") or data.get("references")):
        debug["ai_generation_reason"] = f"API错误 {data.get('code')}: {data.get('message')}"
        return []
    refs = _collect_references(data)
    parsed = _parse_references({"references": refs}, top_n, relevance_query=relevance_query)
    for hit in parsed:
        hit["provider"] = "qianfan_ai_search_generation"
    if parsed:
        return parsed[:top_n]
    text = _extract_generated_text(data)
    if not text:
        return []
    title = f"智能搜索生成：{query[:32]}"
    rel = _relevance_score(title, text, relevance_query or query)
    if rel < 0:
        return []
    return [
        {
            "source_type": "baidu",
            "source": "qianfan_ai_search_generation",
            "heading_path": title,
            "text": text[:1200],
            "url": "",
            "score": rel,
            "chunk_id": "baidu-ai-search-generation:1",
            "provider": "qianfan_ai_search_generation",
        }
    ]


def _search_ai_generation_images(
    query: str,
    *,
    key: str,
    top_n: int,
    relevance_query: str,
    debug: dict[str, Any],
) -> list[dict[str, Any]]:
    endpoint = str(getattr(config, "QIANFAN_AI_SEARCH_GENERATION_ENDPOINT", "") or "").strip()
    if not endpoint:
        return []
    model = str(getattr(config, "QIANFAN_AI_SEARCH_MODEL", "") or "").strip()
    payload: dict[str, Any] = {
        "messages": [
            {
                "role": "user",
                "content": (
                    query
                    + "\n请检索与该产品或功能高度相关的图片来源和网页来源，优先保留官方、百科或可信媒体来源；不要返回广告素材。"
                ),
            }
        ],
        "stream": False,
    }
    if model:
        payload["model"] = model
    try:
        resp = requests.post(
            endpoint,
            headers=_qianfan_headers(key),
            json=payload,
            timeout=max(3, int(getattr(config, "QIANFAN_AI_SEARCH_TIMEOUT_SEC", 10))),
        )
        if resp.status_code != 200:
            debug["ai_generation_image_reason"] = f"HTTP {resp.status_code}: {resp.text[:200]}"
            return []
        data = resp.json() or {}
    except Exception as exc:  # noqa: BLE001
        debug["ai_generation_image_reason"] = f"请求失败: {exc}"
        return []
    refs = _collect_references(data)
    parsed = _parse_image_references({"references": refs}, top_n, relevance_query=relevance_query)
    for hit in parsed:
        hit["provider"] = "qianfan_ai_search_generation"
    if not parsed and not debug.get("ai_generation_image_reason"):
        debug["ai_generation_image_reason"] = "智能搜索生成未返回可审核图片 URL"
    return parsed[:top_n]


def _extract_baike_payload(obj: Any) -> dict[str, Any]:
    if not isinstance(obj, dict):
        return {}
    for key in ("data", "result", "body"):
        value = obj.get(key)
        if isinstance(value, dict):
            nested = _extract_baike_payload(value)
            if nested:
                return nested
    return obj


def _search_baike(
    query: str,
    *,
    key: str,
    relevance_query: str,
    debug: dict[str, Any],
) -> list[dict[str, Any]]:
    endpoint = str(getattr(config, "BAIDU_BAIKE_ENDPOINT", "") or "").strip()
    if not endpoint:
        return []
    title = re.sub(r"\s+", " ", query).strip()
    for token in ("介绍", "功能", "参数", "官方", "规格", "图片", "产品"):
        title = title.replace(token, " ")
    title = re.sub(r"\s+", " ", title).strip() or query
    try:
        resp = requests.get(
            endpoint,
            headers=_qianfan_headers(key),
            params={"search_key": title, "search_type": "lemmaTitle"},
            timeout=20,
        )
        if resp.status_code != 200:
            debug["baike_reason"] = f"HTTP {resp.status_code}: {resp.text[:200]}"
            return []
        data = resp.json() or {}
    except Exception as exc:  # noqa: BLE001
        debug["baike_reason"] = f"请求失败: {exc}"
        return []
    if data.get("code") and not data.get("data"):
        debug["baike_reason"] = f"API错误 {data.get('code')}: {data.get('message')}"
        return []
    payload = _extract_baike_payload(data)
    heading = _first_text(payload, "title", "lemma_title", "name") or title
    text = _first_text(payload, "abstract", "summary", "description", "content", "text")
    url = _first_text(payload, "url", "wapUrl", "wap_url", "pcUrl", "pc_url")
    if not text:
        refs = _collect_references(data)
        parsed = _parse_references({"references": refs}, 1, relevance_query=relevance_query)
        for hit in parsed:
            hit["provider"] = "baidu_baike"
        return parsed[:1]
    rel = _relevance_score(heading, text, relevance_query or query)
    if rel < 0:
        return []
    return [
        {
            "source_type": "baidu",
            "source": url or "baidu_baike",
            "heading_path": f"百度百科：{heading}",
            "text": text[:1200],
            "url": url,
            "score": rel,
            "chunk_id": "baidu-baike:1",
            "provider": "baidu_baike",
        }
    ]


def _truncate_query(text: str, max_units: int = 70) -> str:
    """千帆限制约 72 字符（汉字计 2）；预留余量截断。"""
    s = (text or "").strip()
    if not s:
        return ""
    units = 0
    out: list[str] = []
    for ch in s:
        units += 2 if ord(ch) > 127 else 1
        if units > max_units:
            break
        out.append(ch)
    return "".join(out)


def enrich_officebook_query(query: str) -> str:
    """办公本域：补强品牌与办公本锚点。"""
    q = (query or "").strip()
    if not q:
        return "讯飞智能办公本"
    if any(a.lower() in q.lower() for a in _PRODUCT_ANCHORS):
        if "讯飞" not in q and "星火" not in q and "iflytek" not in q.lower():
            q = f"讯飞 {q}"
        return q
    return f"讯飞智能办公本 {q}"


def enrich_search_query(query: str) -> str:
    """按用户目标产品改写：其他硬件不强制加「办公本」。"""
    q = (query or "").strip()
    if not q:
        return "讯飞"
    targets = query_target_devices(q)
    if targets or not query_in_kb_scope(q):
        if "讯飞" not in q and "星火" not in q and "iflytek" not in q.lower():
            q = f"讯飞 {q}"
        q = re.sub(r"智能办公本|办公本", " ", q)
        return re.sub(r"\s+", " ", q).strip()
    return enrich_officebook_query(q)


def build_officebook_search_queries(
    user_query: str, keywords: list[str] | None = None
) -> list[str]:
    """兼容旧名，转发到 build_search_queries。"""
    return build_search_queries(user_query, keywords)


def build_search_queries(
    user_query: str, keywords: list[str] | None = None
) -> list[str]:
    """生成 1～3 条高相关外搜查询。"""
    q = (user_query or "").strip()
    kws = [str(k).strip() for k in (keywords or []) if str(k).strip()]
    targets = query_target_devices(q)
    model = ""
    m = _MODEL_RE.search(q)
    if m:
        model = m.group(1).replace(" ", "")

    candidates: list[str] = [enrich_search_query(q)]
    if targets:
        for t in targets[:2]:
            candidates.append(enrich_search_query(f"{t} 官方 介绍 功能"))
            candidates.append(enrich_search_query(f"{t} 规格 参数"))
    elif model:
        topic = _MODEL_RE.sub("", q).strip(" ，,")
        if topic:
            candidates.append(enrich_search_query(f"{model} {topic}"))
        candidates.append(enrich_search_query(f"{model} 官方 规格 参数 说明书"))
    for k in kws[:2]:
        candidates.append(
            enrich_search_query(k if model and model in k else f"{model} {k}".strip())
        )

    seen: set[str] = set()
    out: list[str] = []
    for c in candidates:
        c = _truncate_query(re.sub(r"\s+", " ", c).strip())
        if not c or c in seen:
            continue
        seen.add(c)
        out.append(c)
        if len(out) >= 3:
            break
    return out or [_truncate_query(enrich_search_query(q))]


def _relevance_score(title: str, snippet: str, query: str) -> float:
    blob = f"{title}\n{snippet}"
    if _OFFTOPIC_RE.search(blob):
        if not any(a.lower() in blob.lower() for a in _PRODUCT_ANCHORS):
            return -1.0
        return 0.05

    score = 0.0
    targets = query_target_devices(query)
    for t in targets:
        if t in blob:
            score += 2.5

    for a in _PRODUCT_ANCHORS:
        if a.lower() in blob.lower():
            if a in ("讯飞", "星火", "iFLYTEK", "iflytek"):
                score += 0.8
            elif targets and a in ("办公本", "智能办公本") and a not in (query or ""):
                score += 0.1
            else:
                score += 0.6

    tokens = [t for t in re.split(r"[\s，,、]+", query) if len(t) >= 2]
    for t in tokens[:8]:
        if t.lower() in blob.lower():
            score += 0.45

    if _MODEL_RE.search(query) and _MODEL_RE.search(blob):
        score += 1.0

    if not any(a.lower() in blob.lower() for a in _PRODUCT_ANCHORS):
        if not any(t.lower() in blob.lower() for t in tokens[:6]):
            return -1.0

    # 问翻译机等：纯办公本且无目标词 → 淘汰
    if targets and not any(t in blob for t in targets):
        if any(x in blob for x in ("办公本", "智能办公本")):
            return -1.0

    return score


def _parse_references(
    data: dict[str, Any],
    top_n: int,
    *,
    relevance_query: str = "",
) -> list[dict[str, Any]]:
    refs = data.get("references") or []
    scored: list[tuple[float, dict[str, Any]]] = []
    seen: set[str] = set()
    for item in refs:
        if not isinstance(item, dict):
            continue
        if item.get("type") not in (None, "", "web"):
            continue
        title = (item.get("title") or item.get("web_anchor") or "").strip()
        url = (item.get("url") or "").strip()
        snippet = (item.get("snippet") or item.get("content") or "").strip()
        snippet = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", snippet)
        if not snippet and not title:
            continue
        if _AD_RE.search(title) or _AD_RE.search(snippet):
            continue
        if url and url in seen:
            continue
        rel = _relevance_score(title, snippet, relevance_query or title)
        if rel < 0:
            continue
        if url:
            seen.add(url)
        scored.append(
            (
                rel,
                {
                    "source_type": "baidu",
                    "source": url or title or "baidu_search",
                    "heading_path": title or "百度搜索",
                    "text": snippet or title,
                    "url": url,
                    "score": rel,
                    "chunk_id": f"baidu:{item.get('id') or len(scored) + 1}",
                    "date": item.get("date") or "",
                    "website": item.get("website") or "",
                },
            )
        )

    scored.sort(key=lambda x: -x[0])
    return [h for _, h in scored[:top_n]]


def _first_text(item: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _first_image_url(item: dict[str, Any]) -> str:
    for key in (
        "image_url",
        "imageUrl",
        "thumbnail_url",
        "thumbnailUrl",
        "thumbnail",
        "thumb_url",
        "thumbUrl",
        "pic_url",
        "picUrl",
        "cover",
    ):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()

    value = item.get("image")
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, dict):
        return _first_text(value, "url", "image_url", "imageUrl", "src", "thumbnail", "thumb_url")
    if isinstance(value, list):
        for one in value:
            if isinstance(one, str) and one.strip():
                return one.strip()
            if isinstance(one, dict):
                found = _first_text(one, "url", "image_url", "imageUrl", "src", "thumbnail", "thumb_url")
                if found:
                    return found
    return ""


def _parse_image_references(
    data: dict[str, Any],
    top_n: int,
    *,
    relevance_query: str = "",
) -> list[dict[str, Any]]:
    refs = data.get("references") or []
    scored: list[tuple[float, dict[str, Any]]] = []
    seen: set[str] = set()
    for item in refs:
        if not isinstance(item, dict):
            continue
        ref_type = str(item.get("type") or item.get("resource_type") or "").lower()
        if ref_type and ref_type not in {"image", "web"}:
            continue
        title = _first_text(item, "title", "web_anchor", "caption", "alt", "name")
        snippet = _first_text(item, "snippet", "content", "summary", "description", "caption", "alt")
        snippet = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", snippet)
        image_url = _first_image_url(item)
        source_url = _first_text(item, "url", "source_url", "sourceUrl", "page_url", "pageUrl")
        if not image_url and re.search(r"\.(png|jpe?g|webp|gif)(?:[?#].*)?$", source_url, re.I):
            image_url = source_url
        if not image_url:
            continue
        if _AD_RE.search(title) or _AD_RE.search(snippet):
            continue
        if image_url in seen:
            continue
        rel = _relevance_score(title, snippet, relevance_query or title)
        if rel < 0:
            continue
        seen.add(image_url)
        scored.append(
            (
                rel,
                {
                    "source_type": "image",
                    "modality": "image",
                    "source": source_url or image_url,
                    "heading_path": title or "百度图片检索",
                    "text": snippet or title,
                    "caption": snippet or title,
                    "url": source_url or image_url,
                    "image_url": image_url,
                    "score": rel,
                    "chunk_id": f"baidu-image:{item.get('id') or len(scored) + 1}",
                    "website": item.get("website") or "",
                },
            )
        )

    scored.sort(key=lambda x: -x[0])
    return [h for _, h in scored[:top_n]]


def search_baidu(
    keywords: list[str] | str,
    *,
    max_results: int | None = None,
    relevance_query: str = "",
) -> dict[str, Any]:
    """
    调用千帆百度搜索，返回:
      {ok, skipped, hits:[{source_type,source,heading_path,text,url}], debug}
    """
    key = (config.QIANFAN_API_KEY or "").strip()
    if isinstance(keywords, str):
        raw_list = [keywords.strip()] if keywords.strip() else []
    else:
        raw_list = [str(k).strip() for k in (keywords or []) if str(k).strip()]

    # 统一按目标产品改写（非强制办公本）
    queries = []
    query_limit = max(1, int(getattr(config, "QIANFAN_SEARCH_QUERY_LIMIT", 1)))
    for q in raw_list[:query_limit]:
        queries.append(_truncate_query(enrich_search_query(q)))
    queries = [q for q in queries if q]
    # 去重
    uniq: list[str] = []
    for q in queries:
        if q not in uniq:
            uniq.append(q)
    queries = uniq

    endpoint = (config.QIANFAN_SEARCH_ENDPOINT or "").strip()
    debug: dict[str, Any] = {
        "queries": queries,
        "endpoint": endpoint,
        "search_source": "baidu_search_v2",
        "provider": "baidu_qianfan",
        "skipped": False,
        "reason": "",
        "fallback_attempted": False,
        "fallback_plans": [],
        "filtered_offtopic": 0,
        "relevance_query": relevance_query or (queries[0] if queries else ""),
    }

    if not key:
        debug["skipped"] = True
        debug["reason"] = "未配置 QIANFAN_API_KEY"
        return {
            "ok": False,
            "skipped": True,
            "hits": [],
            "debug": debug,
            "bing_skipped": True,
            "web_search_skipped": True,
        }

    if not queries:
        debug["skipped"] = True
        debug["reason"] = "无有效搜索关键词"
        return {
            "ok": False,
            "skipped": True,
            "hits": [],
            "debug": debug,
            "bing_skipped": True,
            "web_search_skipped": True,
        }

    top_n = max_results or config.WEB_SEARCH_MAX_RESULTS
    hits: list[dict[str, Any]] = []
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {key}",
    }
    rel_q = relevance_query or queries[0]
    plans = _baidu_search_plans(endpoint, "baidu_search_v2")
    debug["fallback_plans"] = [p["search_source"] for p in plans[1:]]

    for plan_index, plan in enumerate(plans):
        if plan_index:
            debug["fallback_attempted"] = True
        debug["endpoint"] = plan["endpoint"]
        debug["search_source"] = plan["search_source"]
        for q in queries:
            try:
                payload = {
                    "messages": [{"role": "user", "content": q}],
                    "search_source": plan["search_source"],
                    "resource_type_filter": [
                        {"type": "web", "top_k": min(20, max(top_n + 8, 10))}
                    ],
                    "safe_search": True,
                }
                resp = requests.post(
                    plan["endpoint"],
                    headers=headers,
                    json=payload,
                    timeout=15,
                )
                if resp.status_code != 200:
                    debug["reason"] = f"HTTP {resp.status_code}: {resp.text[:200]}"
                    print(f"[BaiduSearch] HTTP {resp.status_code}: {resp.text[:200]}")
                    continue
                data = resp.json() or {}
                if data.get("code") and not data.get("references"):
                    debug["reason"] = f"API错误 {data.get('code')}: {data.get('message')}"
                    print(f"[BaiduSearch] API error: {data}")
                    continue
                before = len(data.get("references") or [])
                batch = _parse_references(data, top_n, relevance_query=rel_q)
                debug["filtered_offtopic"] += max(0, before - len(batch))
                for h in batch:
                    if h.get("url") and any(x.get("url") == h["url"] for x in hits):
                        continue
                    h["provider"] = plan["search_source"]
                    hits.append(h)
                    if len(hits) >= top_n:
                        break
                debug["request_id"] = data.get("request_id") or debug.get("request_id")
            except Exception as exc:  # noqa: BLE001
                debug["reason"] = f"请求失败: {exc}"
                print(f"[BaiduSearch] 搜索失败 q={q!r}: {exc}")
            if len(hits) >= top_n:
                break
        if len(hits) >= top_n or (not _quota_or_provider_error(debug.get("reason", "")) and plan_index == 0):
            break

    if not hits:
        fallback_hits: list[dict[str, Any]] = []
        routes = _split_fallback_items(getattr(config, "QIANFAN_SEARCH_FALLBACK_ROUTES", ""))
        debug["fallback_routes"] = routes
        for route in routes:
            debug["fallback_attempted"] = True
            for q in queries[:query_limit]:
                if route in {"ai_search_generation", "smart_search_generation", "智能搜索生成"}:
                    batch = _search_ai_generation(
                        q,
                        key=key,
                        top_n=top_n,
                        relevance_query=rel_q,
                        debug=debug,
                    )
                elif route in {"baidu_baike", "baike", "百度百科"}:
                    batch = _search_baike(q, key=key, relevance_query=rel_q, debug=debug)
                else:
                    debug.setdefault("unknown_fallback_routes", []).append(route)
                    batch = []
                for h in batch:
                    marker = h.get("url") or h.get("source") or h.get("heading_path")
                    if marker and any((x.get("url") or x.get("source") or x.get("heading_path")) == marker for x in fallback_hits):
                        continue
                    fallback_hits.append(h)
                    if len(fallback_hits) >= top_n:
                        break
                if len(fallback_hits) >= top_n:
                    break
            if fallback_hits:
                debug["fallback_used"] = route
                break
        hits.extend(fallback_hits)

    # 按相关分再排一次
    hits.sort(key=lambda h: -float(h.get("score") or 0))
    hits = hits[:top_n]
    debug["hit_count"] = len(hits)
    if not hits and not debug.get("reason"):
        debug["reason"] = "搜索结果均与用户目标产品无关，已过滤"
    return {
        "ok": bool(hits),
        "skipped": False,
        "hits": hits,
        "debug": debug,
        "bing_skipped": False,
        "web_search_skipped": False,
    }


def search_baidu_images(
    keywords: list[str] | str,
    *,
    max_results: int | None = None,
    relevance_query: str = "",
) -> dict[str, Any]:
    """
    调用百度搜索的图片通路，用于多模态问答配图补证。
    返回命中会标注 source_type=image/modality=image，供 EvidenceItem 和视觉专家复用。
    """
    key = (config.QIANFAN_API_KEY or "").strip()
    if isinstance(keywords, str):
        raw_list = [keywords.strip()] if keywords.strip() else []
    else:
        raw_list = [str(k).strip() for k in (keywords or []) if str(k).strip()]

    queries: list[str] = []
    query_limit = max(1, int(getattr(config, "QIANFAN_IMAGE_SEARCH_QUERY_LIMIT", 1)))
    for q in raw_list[:query_limit]:
        enriched = enrich_search_query(q)
        if "图片" not in enriched and "配图" not in enriched:
            enriched = f"{enriched} 产品图片 功能示意图"
        queries.append(_truncate_query(enriched))
    queries = [q for q in queries if q]
    uniq: list[str] = []
    for q in queries:
        if q not in uniq:
            uniq.append(q)
    queries = uniq

    endpoint = (config.QIANFAN_SEARCH_ENDPOINT or "").strip()
    debug: dict[str, Any] = {
        "queries": queries,
        "endpoint": endpoint,
        "search_source": "baidu_search_v2",
        "provider": "baidu_qianfan_image",
        "skipped": False,
        "reason": "",
        "fallback_attempted": False,
        "fallback_plans": [],
        "filtered_offtopic": 0,
        "relevance_query": relevance_query or (queries[0] if queries else ""),
    }
    if not key:
        debug["skipped"] = True
        debug["reason"] = "未配置 QIANFAN_API_KEY"
        return {"ok": False, "skipped": True, "hits": [], "debug": debug}
    if not queries:
        debug["skipped"] = True
        debug["reason"] = "无有效图片检索关键词"
        return {"ok": False, "skipped": True, "hits": [], "debug": debug}

    top_n = max_results or min(6, config.WEB_SEARCH_MAX_RESULTS)
    hits: list[dict[str, Any]] = []
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {key}",
    }
    rel_q = relevance_query or queries[0]
    plans = _baidu_search_plans(endpoint, "baidu_search_v2")
    debug["fallback_plans"] = [p["search_source"] for p in plans[1:]]

    for plan_index, plan in enumerate(plans):
        if plan_index:
            debug["fallback_attempted"] = True
        debug["endpoint"] = plan["endpoint"]
        debug["search_source"] = plan["search_source"]
        for q in queries[:query_limit]:
            for resource_type in ("image", "web"):
                try:
                    payload = {
                        "messages": [{"role": "user", "content": q}],
                        "search_source": plan["search_source"],
                        "resource_type_filter": [
                            {"type": resource_type, "top_k": min(12, max(top_n + 4, 6))}
                        ],
                        "safe_search": True,
                    }
                    resp = requests.post(plan["endpoint"], headers=headers, json=payload, timeout=15)
                    if resp.status_code != 200:
                        debug["reason"] = f"HTTP {resp.status_code}: {resp.text[:200]}"
                        if _quota_or_provider_error(debug["reason"]):
                            break
                        continue
                    data = resp.json() or {}
                    if data.get("code") and not data.get("references"):
                        debug["reason"] = f"API错误 {data.get('code')}: {data.get('message')}"
                        if _quota_or_provider_error(debug["reason"]):
                            break
                        continue
                    before = len(data.get("references") or [])
                    batch = _parse_image_references(data, top_n, relevance_query=rel_q)
                    debug["filtered_offtopic"] += max(0, before - len(batch))
                    for h in batch:
                        if h.get("image_url") and any(x.get("image_url") == h["image_url"] for x in hits):
                            continue
                        h["provider"] = plan["search_source"]
                        hits.append(h)
                        if len(hits) >= top_n:
                            break
                    debug["request_id"] = data.get("request_id") or debug.get("request_id")
                except Exception as exc:  # noqa: BLE001
                    debug["reason"] = f"图片检索请求失败: {exc}"
                    print(f"[BaiduImageSearch] 图片检索失败 q={q!r}: {exc}")
                if len(hits) >= top_n:
                    break
            if len(hits) >= top_n:
                break
            if _quota_or_provider_error(debug.get("reason", "")):
                break
        if len(hits) >= top_n or (not _quota_or_provider_error(debug.get("reason", "")) and plan_index == 0):
            break

    if not hits:
        fallback_hits: list[dict[str, Any]] = []
        routes = _split_fallback_items(getattr(config, "QIANFAN_SEARCH_FALLBACK_ROUTES", ""))
        debug["fallback_routes"] = routes
        for route in routes:
            debug["fallback_attempted"] = True
            for q in queries[:query_limit]:
                if route in {"ai_search_generation", "smart_search_generation", "智能搜索生成"}:
                    batch = _search_ai_generation_images(
                        q,
                        key=key,
                        top_n=top_n,
                        relevance_query=rel_q,
                        debug=debug,
                    )
                else:
                    batch = []
                for h in batch:
                    marker = h.get("image_url") or h.get("url") or h.get("source")
                    if marker and any((x.get("image_url") or x.get("url") or x.get("source")) == marker for x in fallback_hits):
                        continue
                    fallback_hits.append(h)
                    if len(fallback_hits) >= top_n:
                        break
                if len(fallback_hits) >= top_n:
                    break
            if fallback_hits:
                debug["fallback_used"] = route
                break
        hits.extend(fallback_hits)

    hits.sort(key=lambda h: -float(h.get("score") or 0))
    hits = hits[:top_n]
    debug["hit_count"] = len(hits)
    if not hits and not debug.get("reason"):
        debug["reason"] = "图片检索结果均与用户问题无关或无可用图片 URL"
    if not hits and debug.get("fallback_attempted"):
        debug["fallback_no_image_reason"] = "备用搜索已启动，但未返回可审核图片 URL；百度百科备用仅作为文字证据，不计入百度筛选图片"
    return {"ok": bool(hits), "skipped": False, "hits": hits, "debug": debug}


def search_bing(
    keywords: list[str] | str,
    *,
    max_results: int | None = None,
    relevance_query: str = "",
) -> dict[str, Any]:
    return search_baidu(
        keywords, max_results=max_results, relevance_query=relevance_query
    )


def merge_evidence(
    kb_hits: list[dict[str, Any]], web_hits: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """知识库证据在前，搜索摘要在后；统一标注 source_type。"""
    out: list[dict[str, Any]] = []
    for h in kb_hits or []:
        row = dict(h)
        row.setdefault("source_type", "kb")
        out.append(row)
    for h in web_hits or []:
        row = dict(h)
        row.setdefault("source_type", "baidu")
        out.append(row)
    return out
