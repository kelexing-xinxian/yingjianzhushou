"""讯飞硬件版本发现：KB 多版本 / 单版本 / 未命中→外搜。

供 Plan-and-Solve 在「产品介绍但版本未指定」时使用。
意图阶段不得预判知识库有无；本模块在规划阶段才查 KB / 外搜。
"""
from __future__ import annotations

import re
from typing import Any

import config

_VERSION_HINT_RE = re.compile(
    r"("
    r"[0-9]+(?:\.[0-9]+)?(?:\s*Pro|\s*Max|\s*Plus)?"
    r"|双屏版|青春版|旗舰版|标准版|商务版|学习版|Lite|Pro|Air|Max"
    r"|第[一二三四五六七八九十\d]+代"
    r")",
    re.I,
)

_PLAUSIBLE_VER_RE = re.compile(
    r"("
    r"\d+\.\d+(?:\s*(?:Pro|Max|Plus))?"
    r"|双屏版?|青春版|旗舰版|标准版|商务版|学习版"
    r"|Lite|Pro|Air|Max"
    r"|第[一二三四五六七八九十\d]+代"
    r")",
    re.I,
)


def _is_plausible_version_token(ver: str) -> bool:
    v = _norm_space(ver)
    if not v or len(v) > 16:
        return False
    # 纯长数字多半是货号/页码，不是对外机型名
    if re.fullmatch(r"\d{3,}", v):
        return False
    # 单独一位数无意义
    if re.fullmatch(r"\d", v):
        return False
    # 软件小版本如 5.05 / 2.13 偏噪音；保留 3.0、4.0、3.5 等常见代际
    m = re.fullmatch(r"(\d+)\.(\d+)", v)
    if m and len(m.group(2)) > 1:
        return False
    return bool(_PLAUSIBLE_VER_RE.search(v) or re.fullmatch(r"\d+\.\d+", v))


def _dedupe_labels(labels: list[str], *, limit: int = 5) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for s in labels:
        s = _norm_space(s)
        if not s:
            continue
        key = s.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= limit:
            break
    return out



def _norm_space(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def extract_versions_from_texts(
    device: str, texts: list[str], *, limit: int = 6
) -> list[str]:
    """从标题/正文中抽取「设备+版本」候选，保序去重。"""
    d = (device or "").strip()
    found: list[str] = []
    seen: set[str] = set()
    blob_list = texts or []

    # 优先：设备名附近的版本词
    for text in blob_list:
        t = _norm_space(text)
        if not t:
            continue
        # 「讯飞翻译机4.0」「翻译机 双屏版」
        for m in re.finditer(
            rf"(?:讯飞)?\s*{re.escape(d)}\s*[-_]?\s*({_VERSION_HINT_RE.pattern})",
            t,
            re.I,
        ):
            ver = _norm_space(m.group(1))
            if not _is_plausible_version_token(ver):
                continue
            label = f"讯飞{d}{ver}" if ver else f"讯飞{d}"
            key = label.lower()
            if key not in seen:
                seen.add(key)
                found.append(label)
            if len(found) >= limit:
                return found

        # 宽松路径：正文必须同时出现设备名，避免「讯飞办公本 Air/X3」误标成翻译机版本
        if d and d not in t:
            continue
        for m in _VERSION_HINT_RE.finditer(t):
            ver = _norm_space(m.group(1))
            if not _is_plausible_version_token(ver):
                continue
            label = f"讯飞{d}{ver}"
            key = label.lower()
            if key not in seen and len(label) <= 40:
                seen.add(key)
                found.append(label)
            if len(found) >= limit:
                return found

    return found


def _llm_extract_versions(device: str, evidence: str) -> list[str]:
    if not config.DEEPSEEK_API_KEY or not (evidence or "").strip():
        return []
    try:
        from src.llm.deepseek import chat_json

        obj = chat_json(
            [
                {
                    "role": "system",
                    "content": (
                        f"从材料中提取讯飞「{device}」的具体机型/版本名称，最多 5 个。"
                        "只输出真实出现的版本，不要编造。仅 JSON："
                        '{"versions":["讯飞翻译机4.0","讯飞翻译机双屏版",...]}'
                    ),
                },
                {"role": "user", "content": f"材料：\n{evidence[:3500]}"},
            ],
            temperature=0.0,
            max_tokens=220,
        )
        raw = obj.get("versions") or []
        out: list[str] = []
        seen: set[str] = set()
        for v in raw:
            s = _norm_space(str(v))
            if not s:
                continue
            if "讯飞" not in s:
                s = f"讯飞{s}"
            # 去掉明显货号/软件小版本
            token = re.sub(rf"^讯飞\s*{re.escape(device)}\s*", "", s, flags=re.I)
            if token and not _is_plausible_version_token(token) and not any(
                k in s for k in ("双屏", "青春", "旗舰", "Pro", "Lite", "代")
            ):
                # 整名已含合理代际词则保留
                if not _PLAUSIBLE_VER_RE.search(s):
                    continue
            key = s.lower()
            if key not in seen:
                seen.add(key)
                out.append(s)
        return out[:5]
    except Exception as exc:  # noqa: BLE001
        print(f"[VersionDiscover] LLM 抽版本失败: {exc}")
        return []


def search_kb_for_device(device: str, query: str, *, top_k: int = 8) -> list[dict[str, Any]]:
    """在知识库检索目标硬件相关片段。"""
    try:
        from .knowledge_base import KnowledgeBaseService

        kb = KnowledgeBaseService()
        q = f"讯飞{device} {(query or '').strip()}".strip()
        return list(kb.search(q, top_k=top_k) or [])
    except Exception as exc:  # noqa: BLE001
        print(f"[VersionDiscover] KB 检索失败: {exc}")
        return []


def search_web_for_device_versions(device: str) -> tuple[list[dict[str, Any]], list[str]]:
    """外搜讯飞该硬件的机型/版本资料。"""
    try:
        from .bing_search import build_search_queries, search_bing

        queries = build_search_queries(
            f"讯飞{device} 型号 版本 系列",
            [f"讯飞{device} 官方", f"讯飞{device} 哪款", f"{device} 4.0 双屏"],
        )
        res = search_bing(queries, relevance_query=f"讯飞{device}")
        hits = list(res.get("hits") or [])
        texts = [
            f"{h.get('heading_path') or ''} {h.get('text') or ''}" for h in hits
        ]
        versions = extract_versions_from_texts(device, texts)
        evidence = "\n".join(texts)[:3500]
        llm_versions = _llm_extract_versions(device, evidence)
        # LLM 结果优先（更贴近对外机型名），正则结果作补充
        versions = _dedupe_labels(llm_versions + versions, limit=5)
        return hits, versions
    except Exception as exc:  # noqa: BLE001
        print(f"[VersionDiscover] 外搜失败: {exc}")
        return [], []


def discover_device_versions(
    device: str,
    query: str,
    *,
    top_k: int = 8,
) -> dict[str, Any]:
    """
    发现硬件版本。

    返回:
      source: kb_multi | kb_single | web_multi | web_single | none
      versions: [{id, label, version}]
      kb_hits / web_hits
      rewrites: 多维重写提示
    """
    d = (device or "").strip() or "硬件"
    kb_hits = search_kb_for_device(d, query, top_k=top_k)
    kb_texts = [
        f"{h.get('heading_path') or ''} {h.get('text') or ''} {h.get('source') or ''}"
        for h in kb_hits
    ]
    kb_versions = extract_versions_from_texts(d, kb_texts)
    if not kb_versions and kb_hits:
        kb_versions = _llm_extract_versions(
            d, "\n".join(kb_texts)[:3500]
        )

    # 过滤：命中必须与设备相关，避免办公本旁支冒充为该硬件版本
    device_related = any(d in t for t in kb_texts) or any(
        d in f"{(h.get('text') or '')}{(h.get('heading_path') or '')}{(h.get('source') or '')}"
        for h in kb_hits
    )
    if not device_related:
        kb_hits = []
        kb_versions = []

    web_hits: list[dict[str, Any]] = []
    web_versions: list[str] = []
    source = "none"
    versions_raw: list[str] = []

    if len(kb_versions) >= 2:
        source = "kb_multi"
        versions_raw = kb_versions
    elif len(kb_versions) == 1:
        source = "kb_single"
        versions_raw = kb_versions
    elif kb_hits and device_related and not kb_versions:
        # KB 有该品类内容但抽不出多版本 → 视为单一产品线
        source = "kb_single"
        versions_raw = [f"讯飞{d}"]
    else:
        web_hits, web_versions = search_web_for_device_versions(d)
        if len(web_versions) >= 2:
            source = "web_multi"
            versions_raw = web_versions
        elif len(web_versions) == 1:
            source = "web_single"
            versions_raw = web_versions
        elif web_hits:
            source = "web_multi"
            # 外搜有料但抽不出稳定版本名：给 3 个通用代称供选择
            versions_raw = [
                f"讯飞{d}（旗舰/新款）",
                f"讯飞{d}（主流款）",
                f"讯飞{d}（入门/轻量款）",
            ]
        else:
            source = "none"
            versions_raw = []

    options: list[dict[str, str]] = []
    for i, label in enumerate(versions_raw[:3], 1):
        options.append(
            {
                "id": f"opt{i}",
                "label": label,
                "version": label,
            }
        )

    rewrites = [
        f"讯飞{d}有哪些主要机型/版本",
        f"讯飞{d}各版本功能与定位差异",
        f"用户想了解讯飞{d}的介绍但未指定版本",
    ]

    return {
        "device": d,
        "source": source,
        "versions": options,
        "kb_hits": kb_hits,
        "web_hits": web_hits,
        "rewrites": rewrites,
        "device_related_kb": bool(device_related and kb_hits),
    }


def build_versioned_intro_query(device: str, version_label: str) -> str:
    """版本选定后，将宽泛介绍改写为可执行的清晰问句。"""
    ver = _norm_space(version_label)
    d = (device or "").strip()
    if not ver:
        ver = f"讯飞{d}"
    if d and d not in ver:
        ver = f"{ver}{d}" if "讯飞" in ver else f"讯飞{ver}{d}"
    if "讯飞" not in ver:
        ver = f"讯飞{ver}"
    return (
        f"给我介绍一下{ver}有啥功能、能做什么、有什么用、怎么样，"
        f"并说明产品概览、能力、特色与卖点"
    )


def multidimensional_rewrite_hints(device: str, query: str) -> list[str]:
    """思考过程展示用的多维重写（不直接当澄清选项）。"""
    d = device or "该硬件"
    return [
        f"用户想了解讯飞{d}，但未指定具体机型/版本",
        f"需要先确认是哪个版本的讯飞{d}，再介绍功能与卖点",
        f"原问「{query}」→ 改写为带版本的介绍问法后再检索作答",
    ]
