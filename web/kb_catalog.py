"""从 chunks.jsonl 构建知识库目录/卡片/搜索（供前端知识园地展示）。"""
from __future__ import annotations

import json
import re
import time
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import config

_HTML_RE = re.compile(
    r"</?(?:table|thead|tbody|tfoot|tr|td|th|p|div|span|br|ul|ol|li|h[1-6]|img|a|strong|em|b|i)[^>]*>",
    re.I,
)
_MD_IMG_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_HEAD_RE = re.compile(r"^#{1,6}\s*", re.M)
_MD_BOLD_RE = re.compile(r"\*{1,2}([^*]+)\*{1,2}")
_NUM_PREFIX_RE = re.compile(
    r"^[\s]*(?:[一二三四五六七八九十百]+、|[（(]?[0-9]+[）).、]|第[一二三四五六七八九十0-9]+[章节条款部分]\s*)"
)
_SECTION_RE = re.compile(
    r"(?:^|[\n\r])\s*(?:[一二三四五六七八九十]+、|[0-9]{1,2}[\.．、]\s*|[（(][0-9一二三四五六七八九十]+[）)]\s*)"
    r"([^\n\r。！？]{2,36})"
)
_META_LINE_RE = re.compile(r"^>\s*(分类|类型|级别|标签)\s*[:：]")

# 同标题 / 近义块合并阈值（语义近似）
MERGE_SIM_THRESHOLD = 0.90


def _plain(text: str) -> str:
    s = text or ""
    s = _HTML_RE.sub(" ", s)
    s = _MD_IMG_RE.sub(" ", s)
    s = _MD_LINK_RE.sub(r"\1", s)
    s = _MD_HEAD_RE.sub("", s)
    s = _MD_BOLD_RE.sub(r"\1", s)
    s = re.sub(r"`+", "", s)
    s = re.sub(r"&nbsp;?", " ", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _normalize_title(raw: str) -> str:
    s = _plain(raw)
    s = s.strip("*# ·.-、>")
    for _ in range(3):
        ns = _NUM_PREFIX_RE.sub("", s).strip()
        if ns == s:
            break
        s = ns
    s = re.sub(r"^[\d.]+\s*", "", s).strip()
    return s[:48] or ""


def _source_stem(source: str) -> str:
    return Path(source).stem if source else ""


def _is_generic_doc_title(title: str, source: str) -> bool:
    """标题若几乎等于文件名/整本说明书名，则视为太泛，需改写。"""
    t = _normalize_title(title)
    if not t or len(t) < 2:
        return True
    stem = _normalize_title(_source_stem(source))
    if not stem:
        return False
    if t == stem or t in stem or stem in t:
        return True
    if SequenceMatcher(None, t, stem).ratio() >= 0.72:
        return True
    generics = ("官方完整产品说明", "使用说明书", "用户使用手册", "产品说明", "未分类", "知识片段")
    return any(g in t for g in generics) and len(t) >= 8


def _is_bad_title(title: str) -> bool:
    t = (title or "").strip()
    if not t or len(t) < 2:
        return True
    low = t.lower()
    if low.startswith(("http://", "https://", "//", "www.")):
        return True
    if "forum.php" in low or ".cn/" in low or ".com/" in low:
        return True
    if re.fullmatch(r"[\W_]+", t):
        return True
    return False


def _topic_phrase(plain: str) -> str:
    """从正文提炼更贴合内容的短标题。"""
    if not plain:
        return ""
    # 1) 章节小标题
    for m in _SECTION_RE.finditer(plain if plain.startswith("\n") else "\n" + plain):
        cand = _normalize_title(m.group(1))
        if 2 <= len(cand) <= 28 and not _is_bad_title(cand) and not cand.startswith(("分类", "类型", "标签")):
            return cand
    # 2) 带冒号的主题句 「屏幕规格：10.65…」
    for m in re.finditer(r"([\u4e00-\u9fffA-Za-z0-9]{2,16})\s*[:：]\s*", plain):
        cand = _normalize_title(m.group(1))
        if cand and not _is_bad_title(cand) and cand not in ("分类", "类型", "标签", "来源"):
            return cand
    # 3) 关键词优先短句
    keywords = (
        "屏幕", "续航", "电池", "电磁笔", "手写", "价格", "配置", "AI", "邮件",
        "电源", "开机", "对比", "规格", "评价", "防水", "存储", "内存", "同屏",
        "PDF", "录音", "会议", "皮套", "键盘", "4G", "Wi-Fi", "扫", "产品定位",
        "压感", "配件", "论坛",
    )
    parts = re.split(r"[。！？；;\n]", plain)
    scored: list[tuple[int, str]] = []
    for p in parts:
        p = p.strip(" .-•>#")
        if len(p) < 6 or len(p) > 40:
            continue
        if _is_bad_title(p) or p.startswith(("http", "www", "//")):
            continue
        score = sum(2 for k in keywords if k.lower() in p.lower())
        score += 1 if re.search(r"\d", p) else 0
        scored.append((score, p))
    scored.sort(key=lambda x: (-x[0], len(x[1])))
    if scored and scored[0][0] > 0:
        return scored[0][1][:28]
    # 4) 首句截断
    for p in parts:
        p = p.strip()
        if p and not _is_bad_title(p):
            return p[:28]
    return ""


def _doc_display_name(source: str) -> str:
    """文件名 → 卡片旁文档名，如：科大讯飞智能办公本Air3 产品说明书"""
    stem = Path(source).stem if source else ""
    stem = re.sub(r"^[0-9a-f]{8}_", "", stem, flags=re.I)
    name = stem.replace("_", " ").replace("-", " ").strip()
    name = re.sub(r"\s+", " ", name)
    if re.fullmatch(r"T2\s*使用说明书", name, flags=re.I) or name in ("T2使用说明书", "T2说明书"):
        return "T2 使用说明书"
    if name in ("全套资料",):
        return "产品全套资料"
    return name[:48] if name else "产品说明书"


def _is_thin_card(title: str, text: str, char_len: int | None = None) -> bool:
    """空壳卡片：几乎只有章节标题、字数极少。"""
    plain = _plain(text)
    t = _normalize_title(title)
    n = char_len if char_len is not None else len(plain)
    if n <= 24:
        return True
    if len(t) <= 6 and n <= 80:
        return True
    # 正文几乎等于标题重复（如「核心功能特性」+ bullet 同文）
    if t and plain and SequenceMatcher(None, t, plain[: len(t) + 8]).ratio() >= 0.82:
        return True
    if t and plain.count(t) >= 1 and len(plain) <= len(t) * 3 + 12:
        return True
    return False


def _make_title(heading: str, text: str, source: str = "") -> str:
    plain = _plain(text)
    lines = []
    for line in (text or "").splitlines():
        s = line.strip()
        if _META_LINE_RE.match(s) or s.startswith("> 分类") or s.startswith("> 类型") or s.startswith("> 文档"):
            continue
        lines.append(s)
    body = "\n".join(lines)
    plain_body = _plain(body) or plain
    doc_name = _doc_display_name(source)

    parts = [p.strip() for p in (heading or "").split(">") if p.strip()]
    candidates: list[str] = []
    if parts:
        last = _normalize_title(parts[-1])
        if last and not _is_generic_doc_title(last, source) and not _is_bad_title(last):
            candidates.append(last[:40])

    for line in body.splitlines():
        raw = line.strip().lstrip("#").strip()
        cand = _normalize_title(raw)
        if (
            cand
            and not _is_generic_doc_title(cand, source)
            and not _is_bad_title(cand)
            and 2 <= len(cand) <= 36
            and not cand.startswith(("分类：", "类型：", "标签：", "文档："))
        ):
            candidates.append(cand[:40])
            break

    topic = _topic_phrase(plain_body)
    if topic and not _is_generic_doc_title(topic, source) and not _is_bad_title(topic):
        candidates.append(topic[:40])

    title = candidates[0] if candidates else (topic[:40] if topic and not _is_bad_title(topic) else "")
    title = title or "知识要点"

    # 图2/3：超短标题卡片改用文档展示名（与「指南」右侧一致）
    if _is_thin_card(title, plain_body, len(plain_body)):
        return doc_name
    return title


def _kind_of(heading: str, text: str, source: str) -> str:
    blob = f"{heading} {text[:400]} {source}"
    if any(k in blob for k in ("故障", "异常", "报错", "无法", "复位", "维修", "告警", "高危", "损坏")):
        return "排障"
    if any(k in blob for k in ("规格", "参数", "对比", "尺寸", "续航", "重量", "竞品", "配置", "价格", "屏幕")):
        return "规格"
    return "指南"


def _icon_for_topic(name: str) -> str:
    n = name or ""
    rules = (
        (("日历",), "calendar"),
        (("书架", "阅读"), "shelf"),
        (("邮件", "邮箱", "QQ"), "mail"),
        (("电源", "开机", "充电", "电池"), "power"),
        (("电磁笔", "手写", "笔"), "pen"),
        (("设置", "通用设置"), "settings"),
        (("对比", "横向", "优劣势"), "compare"),
        (("评价", "好评", "用户"), "review"),
        (("竞品", "同类"), "rival"),
        (("规格", "参数", "详细参", "屏幕", "配置"), "cpu"),
        (("手册", "使用"), "guide"),
        (("笔记",), "note"),
        (("故障", "排障"), "fix"),
    )
    for keys, icon in rules:
        if any(k in n for k in keys):
            return icon
    return "spark"


def _highlights(title: str, text: str, limit: int = 3) -> list[str]:
    plain = _plain(text)
    if not plain:
        return []
    keys = [w for w in re.split(r"[\s/·|>]+", title) if len(w) >= 2][:4]
    parts = re.split(r"[。！？；;\n]", plain)
    scored: list[tuple[int, str]] = []
    for p in parts:
        p = p.strip(" .-•")
        if len(p) < 8 or p.startswith(("http", "//")):
            continue
        score = sum(1 for k in keys if k in p)
        if any(k in p for k in ("注意", "提示", "步骤", "规格", "价格", "配置")):
            score += 2
        scored.append((score, p))
    scored.sort(key=lambda x: (-x[0], len(x[1])))
    out: list[str] = []
    for _, p in scored:
        snip = p if len(p) <= 42 else p[:42] + "…"
        if snip not in out:
            out.append(snip)
        if len(out) >= limit:
            break
    if not out:
        out = [_summary(plain, 40)]
    return out


def _summary(text: str, n: int = 110) -> str:
    s = _plain(text)
    return s if len(s) <= n else s[:n].rstrip("，,、;； ") + "…"


def _sub_category(heading: str, title: str) -> str:
    parts = [p.strip().strip("* ") for p in (heading or "").split(">") if p.strip()]
    if len(parts) >= 2:
        raw = parts[1]
    elif parts:
        raw = parts[0]
    else:
        raw = title
    name = _normalize_title(raw)[:28]
    return name or "未分类"


def _tags(heading: str, source: str, title: str, text: str) -> list[str]:
    tags: list[str] = []
    name = Path(source).stem if source else ""
    if name and not _is_generic_doc_title(name[:16], source):
        tags.append(name[:16])
    blob = f"{heading} {source} {title} {text[:200]}"
    for key in ("电源", "电磁笔", "设置", "笔记", "邮件", "阅读", "故障", "规格", "对比", "屏幕", "续航", "AI", "X5", "T2"):
        if key in blob and key not in tags:
            tags.append(key)
    return tags[:6] or ["手册"]


def _char_bigrams(s: str) -> set[str]:
    s = re.sub(r"\s+", "", s)
    if len(s) < 2:
        return {s} if s else set()
    return {s[i : i + 2] for i in range(len(s) - 1)}


def _text_similarity(a: str, b: str) -> float:
    """综合序列相似度与字 bigram Jaccard，近似语义重合度。"""
    a = _plain(a)
    b = _plain(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    seq = SequenceMatcher(None, a[:800], b[:800]).ratio()
    ba, bb = _char_bigrams(a[:600]), _char_bigrams(b[:600])
    if not ba or not bb:
        return seq
    jacc = len(ba & bb) / max(1, len(ba | bb))
    return 0.55 * seq + 0.45 * jacc


def _merge_cluster(items: list[dict[str, Any]]) -> dict[str, Any]:
    """将高相似度卡片合并为一张：归纳标题、要点与正文。"""
    base = dict(items[0])
    if len(items) == 1:
        return base

    # 选最具体标题（非通用、长度适中、含主题词优先）
    def title_score(t: str) -> tuple:
        generic = 1 if _is_generic_doc_title(t, base.get("source") or "") else 0
        return (generic, -min(len(t), 24), -len(t))

    best_title = sorted((r.get("title") or "" for r in items), key=title_score)[0]
    texts = [r.get("text_plain") or _plain(r.get("text") or "") for r in items]
    # 去重后拼接
    merged_parts: list[str] = []
    for t in texts:
        if not t:
            continue
        if any(_text_similarity(t, m) >= 0.92 for m in merged_parts):
            continue
        merged_parts.append(t)
    merged_text = "\n\n".join(merged_parts)
    hl: list[str] = []
    for r in items:
        for h in r.get("highlights") or []:
            if h not in hl:
                hl.append(h)
            if len(hl) >= 5:
                break

    member_ids = [r["id"] for r in items]
    base.update(
        {
            "id": items[0]["id"],
            "title": best_title or _topic_phrase(merged_text) or "知识片段",
            "doc_name": base.get("doc_name") or _doc_display_name(base.get("source") or ""),
            "summary": _summary(merged_text, 140),
            "highlights": hl[:5] or _highlights(best_title, merged_text, 5),
            "text": merged_text,
            "text_plain": _plain(merged_text),
            "char_len": len(merged_text),
            "merged_from": member_ids,
            "merged_count": len(items),
        }
    )
    base["kind"] = _kind_of(base.get("heading_path") or "", merged_text, base.get("source") or "")
    base["severity"] = base["kind"]
    base["tone"] = {"指南": "guide", "规格": "spec", "排障": "fix"}.get(base["kind"], "guide")
    return base


def _norm_source_name(source: str) -> str:
    """去掉 upload uuid 前缀，避免同一文档被当成两份来源。"""
    name = Path(source or "").name
    return re.sub(r"^[0-9a-f]{8}_", "", name, flags=re.I) or name


def _merge_similar_rows(rows: list[dict[str, Any]], threshold: float = MERGE_SIM_THRESHOLD) -> list[dict[str, Any]]:
    """同来源 + 高相似度（≥threshold）合并；同标题也做相似度合并。"""
    if not rows:
        return []

    by_source: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        key = _norm_source_name(r.get("source") or "_")
        by_source.setdefault(key, []).append(r)

    merged: list[dict[str, Any]] = []
    for group in by_source.values():
        used = [False] * len(group)
        for i, a in enumerate(group):
            if used[i]:
                continue
            cluster = [a]
            used[i] = True
            for j in range(i + 1, len(group)):
                if used[j]:
                    continue
                b = group[j]
                same_title = (a.get("title") or "") == (b.get("title") or "") and bool(a.get("title"))
                sim = _text_similarity(a.get("text_plain") or "", b.get("text_plain") or "")
                if same_title or sim >= threshold:
                    cluster.append(b)
                    used[j] = True
            merged.append(_merge_cluster(cluster))
    merged.sort(key=lambda r: r.get("index", 0), reverse=True)
    return merged


def _fuzzy_score(query: str, row: dict[str, Any]) -> float:
    """关键词 + 模糊匹配打分（越高越相关）。"""
    q = (query or "").strip().lower()
    if not q:
        return 0.0
    title = (row.get("title") or "").lower()
    summary = (row.get("summary") or "").lower()
    plain = (row.get("text_plain") or "").lower()
    heading = (row.get("heading_path") or "").lower()
    tags = " ".join(row.get("tags") or []).lower()
    hay = f"{title} {summary} {heading} {tags} {plain}"

    score = 0.0
    if q == title:
        score += 12
    if q in title:
        score += 8
    if q in tags:
        score += 6
    if q in summary:
        score += 4
    if q in heading:
        score += 3
    if q in plain:
        score += 2

    # 分词：空格拆分；中文用 2-gram
    tokens = [t for t in re.split(r"[\s,，、|/]+", q) if t]
    if len(q) >= 2 and not tokens:
        tokens = [q]
    grams = []
    for t in tokens:
        if len(t) == 1:
            grams.append(t)
        elif len(t) >= 2 and not re.search(r"[a-z0-9]", t):
            grams.extend(t[i : i + 2] for i in range(len(t) - 1))
        else:
            grams.append(t)
    hit = sum(1 for g in grams if g and g in hay)
    if grams:
        score += 5.0 * (hit / len(grams))

    # 标题/正文编辑距离近似
    score += 3.0 * SequenceMatcher(None, q, title[:40]).ratio()
    score += 1.5 * SequenceMatcher(None, q, plain[:120]).ratio()
    return score


def _product_category(source: str, heading: str) -> str:
    src = (source or "") + " " + (heading or "")
    stem = Path(source or "").stem
    top_cat = (heading or "").split(">")[0].strip() or "未分类"
    if "Air3" in src or "办公本Air" in src or "智能办公本Air" in stem:
        return "使用指南"
    if "全套资料" in src or "X5" in src or "X5 Pro" in top_cat or "办公本 X" in top_cat or "官方完整" in src:
        return "产品全套资料"
    if "T2" in src or "T2" in stem or "用户使用手册" in top_cat:
        return "T2 使用说明书"
    if top_cat in ("未分类", ""):
        if "T2" in src:
            return "T2 使用说明书"
        if any(k in src for k in ("X5", "X3", "全套", "产品说明")):
            return "产品全套资料"
    return top_cat[:32] if top_cat != "未分类" else "产品资料"


def _load_chunks() -> list[dict[str, Any]]:
    path = config.CHUNKS_JSONL
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as f:
        for i, line in enumerate(f):
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            source = obj.get("source") or ""
            heading = obj.get("heading_path") or ""
            product = _product_category(source, heading)
            text = (obj.get("text") or "").strip()
            title = _make_title(heading, text, source)
            kind = _kind_of(heading, text, source)
            plain = _plain(text)
            char_len = int(obj.get("char_len") or len(text))
            # 目录层再丢弃极端空壳（兼容历史 jsonl）
            if char_len < 20 and _is_thin_card(title, text, char_len):
                # 仍展示但标题改为文档名（已在 _make_title）；过短且无实质则跳过
                if len(plain) < 12:
                    continue
            rows.append(
                {
                    "id": obj.get("chunk_id") or f"c-{i}",
                    "index": i,
                    "title": title,
                    "doc_name": _doc_display_name(source),
                    "summary": _summary(text),
                    "highlights": _highlights(title, text),
                    "text": text,
                    "text_plain": plain,
                    "source": _norm_source_name(source),
                    "heading_path": heading or title,
                    "category": product,
                    "sub_category": _sub_category(heading, title),
                    "tags": _tags(heading, source, title, text),
                    "kind": kind,
                    "severity": kind,
                    "char_len": char_len,
                    "views": 0,
                    "tone": {"指南": "guide", "规格": "spec", "排障": "fix"}.get(kind, "guide"),
                }
            )
    return _merge_similar_rows(rows, MERGE_SIM_THRESHOLD)


class KnowledgeCatalog:
    def __init__(self) -> None:
        self._cache: list[dict[str, Any]] | None = None
        self._mtime: float = 0.0
        self._recent: dict[str, list[dict[str, Any]]] = {}
        self._id_index: dict[str, dict[str, Any]] = {}

    def _refresh(self) -> list[dict[str, Any]]:
        path = config.CHUNKS_JSONL
        mtime = path.stat().st_mtime if path.exists() else 0.0
        if self._cache is None or mtime != self._mtime:
            self._cache = _load_chunks()
            self._mtime = mtime
            self._id_index = {}
            for r in self._cache:
                self._id_index[str(r["id"])] = r
                self._id_index[str(r.get("index"))] = r
                for mid in r.get("merged_from") or []:
                    self._id_index[str(mid)] = r
        return self._cache

    def categories(self) -> dict[str, Any]:
        rows = self._refresh()
        counts: dict[str, int] = {}
        for r in rows:
            counts[r["category"]] = counts.get(r["category"], 0) + 1
        items = [
            {"id": "all", "name": "全部文章", "count": len(rows), "icon": "all"},
        ]
        icons = {"T2 使用说明书": "t2", "产品全套资料": "pack"}
        for name, cnt in sorted(counts.items(), key=lambda x: -x[1]):
            items.append(
                {
                    "id": name,
                    "name": name,
                    "count": cnt,
                    "icon": icons.get(name, "doc"),
                }
            )
        sub: dict[str, int] = {}
        for r in rows:
            sub[r["sub_category"]] = sub.get(r["sub_category"], 0) + 1
        faq = sorted(sub.items(), key=lambda x: -x[1])[:8]
        return {
            "total": len(rows),
            "categories": items,
            "hot_subs": [
                {
                    "name": _normalize_title(k) or k,
                    "raw": k,
                    "count": v,
                    "icon": _icon_for_topic(k),
                }
                for k, v in faq
            ],
        }

    def list_articles(
        self,
        *,
        category: str = "all",
        q: str = "",
        sort: str = "latest",
        page: int = 1,
        page_size: int = 12,
        boost_ids: list[str] | None = None,
        boost_order: list[str] | None = None,
    ) -> dict[str, Any]:
        rows = list(self._refresh())
        if category and category != "all":
            rows = [r for r in rows if r["category"] == category]

        scored: list[tuple[float, dict[str, Any]]] = []
        boost = set(str(x) for x in (boost_ids or []))
        # 向量命中可能是「已合并卡片」的成员 chunk_id，排序时取该卡片相关 id 的最佳名次
        rank_map = {str(bid): i for i, bid in enumerate(boost_order or [])}

        def _card_rank(row: dict[str, Any]) -> int:
            ids = [str(row.get("id"))]
            ids.extend(str(m) for m in (row.get("merged_from") or []))
            ranks = [rank_map[i] for i in ids if i in rank_map]
            return min(ranks) if ranks else 999

        def _mark_seen(seen: set[str], row: dict[str, Any]) -> None:
            rid = str(row.get("id"))
            seen.add(rid)
            for mid in row.get("merged_from") or []:
                seen.add(str(mid))

        if q.strip():
            seen_ids: set[str] = set()
            for r in rows:
                s = _fuzzy_score(q, r)
                rid = str(r.get("id"))
                member_hit = any(str(m) in boost for m in (r.get("merged_from") or []))
                if rid in boost or member_hit:
                    s += 8
                if s > 0.45 or rid in boost or member_hit:
                    scored.append((s, r))
                    _mark_seen(seen_ids, r)
            # 纯向量命中、关键词未覆盖的卡片也纳入（按卡片去重，避免合并成员重复展开）
            for bid in boost:
                if bid in seen_ids:
                    continue
                r = self._id_index.get(bid)
                if not r:
                    continue
                card_id = str(r.get("id"))
                if card_id in seen_ids:
                    continue
                if category and category != "all" and r.get("category") != category:
                    continue
                scored.append((7.5, r))
                _mark_seen(seen_ids, r)
            if rank_map:
                scored.sort(key=lambda x: (_card_rank(x[1]), -x[0]))
            else:
                scored.sort(key=lambda x: -x[0])
            # 最终再按卡片 id 保底去重（保留首次，即排序更优者）
            deduped: list[dict[str, Any]] = []
            kept: set[str] = set()
            for _, r in scored:
                rid = str(r.get("id"))
                if rid in kept:
                    continue
                kept.add(rid)
                deduped.append(r)
            rows = deduped
        else:
            if sort == "title":
                rows = sorted(rows, key=lambda r: r["title"])
            elif sort == "views":
                rows = sorted(rows, key=lambda r: r.get("views", 0), reverse=True)
            else:
                rows = sorted(rows, key=lambda r: r["index"], reverse=True)

        total = len(rows)
        page = max(1, page)
        start = (page - 1) * page_size
        items = []
        for r in rows[start : start + page_size]:
            item = {
                k: r[k]
                for k in (
                    "id",
                    "index",
                    "title",
                    "doc_name",
                    "summary",
                    "highlights",
                    "source",
                    "heading_path",
                    "category",
                    "sub_category",
                    "tags",
                    "kind",
                    "severity",
                    "char_len",
                    "views",
                    "tone",
                    "merged_count",
                )
                if k in r
            }
            items.append(item)
        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "items": items,
            "query": q,
        }

    def get_article(self, article_id: str, user_id: str = "web_user") -> dict[str, Any] | None:
        self._refresh()
        r = self._id_index.get(str(article_id))
        if not r:
            return None
        r = dict(r)
        r["views"] = int(r.get("views", 0)) + 1
        self._push_recent(user_id, r)
        return r

    def _push_recent(self, user_id: str, article: dict[str, Any]) -> None:
        lst = self._recent.setdefault(user_id, [])
        lst = [x for x in lst if x.get("id") != article.get("id")]
        lst.insert(
            0,
            {
                "id": article["id"],
                "title": article["title"],
                "category": article["category"],
                "kind": article.get("kind"),
                "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            },
        )
        self._recent[user_id] = lst[:8]
        path = config.ROOT / "data" / "assistant" / user_id / "recent.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self._recent[user_id], ensure_ascii=False, indent=2), encoding="utf-8")

    def recent(self, user_id: str = "web_user") -> list[dict[str, Any]]:
        if user_id in self._recent:
            return self._recent[user_id]
        path = config.ROOT / "data" / "assistant" / user_id / "recent.json"
        if path.exists():
            self._recent[user_id] = json.loads(path.read_text(encoding="utf-8"))
            return self._recent[user_id]
        return []

    def hot_tags(self) -> list[str]:
        rows = self._refresh()
        freq: dict[str, int] = {}
        for r in rows:
            for t in r.get("tags") or []:
                freq[t] = freq.get(t, 0) + 1
        return [k for k, _ in sorted(freq.items(), key=lambda x: -x[1])[:12]]


catalog = KnowledgeCatalog()
