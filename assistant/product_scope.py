"""产品域判定：知识库主域 / 讯飞硬件品类 / 非讯飞硬件。

注意：意图阶段只识别「品类 + 是否宽泛介绍」，不得预判知识库有无。
版本发现与 KB/外搜在 Plan-and-Solve 规划阶段执行。
"""
from __future__ import annotations

import re
from typing import Any

KB_SCOPE_TERMS = (
    "办公本",
    "智能办公本",
    "电磁笔",
    "手写笔",
    "手写本",
    "墨水屏",
    "T2",
    "X5",
    "X3",
    "Air",
)

IFLYTEK_BRANDS = ("讯飞", "星火", "科大讯飞", "iflytek", "iFLYTEK", "IFLYTEK")

OTHER_DEVICE_TERMS = (
    "翻译机",
    "翻译器",
    "录音笔",
    "耳机",
    "学习机",
    "助听器",
    "麦克风",
    "听见",
    "会议耳机",
    "鼠标",
    "键盘",
    "音箱",
    "摄像头",
)

NON_IFLYTEK_BRANDS = (
    "华为",
    "小米",
    "苹果",
    "联想",
    "三星",
    "戴尔",
    "惠普",
    "罗技",
    "索尼",
    "OPPO",
    "vivo",
    "荣耀",
    "微软",
    "Surface",
    "Kindle",
    "亚马逊",
    "佳能",
    "尼康",
    "Beats",
    "Bose",
    "漫步者",
    "达尔优",
    "雷蛇",
    "双飞燕",
)

GENERIC_HARDWARE = (
    "鼠标",
    "键盘",
    "耳机",
    "翻译机",
    "翻译器",
    "录音笔",
    "手机",
    "平板",
    "电脑",
    "笔记本",
    "音箱",
    "手表",
    "手环",
    "相机",
    "打印机",
)

_INTRO_MARKERS = (
    "介绍",
    "功能",
    "能做什么",
    "有什么用",
    "怎么样",
    "概览",
    "能力",
    "特色",
    "卖点",
    "好不好",
    "值得买",
    "评测",
)


def _has_iflytek_brand(query: str) -> bool:
    q = query or ""
    ql = q.lower()
    return any(b.lower() in ql for b in IFLYTEK_BRANDS)


def _has_non_iflytek_brand(query: str) -> bool:
    return any(b in (query or "") for b in NON_IFLYTEK_BRANDS)


def query_target_devices(query: str) -> list[str]:
    q = query or ""
    return [d for d in OTHER_DEVICE_TERMS if d in q]


def is_broad_product_intro(query: str) -> bool:
    """宽泛产品介绍：未带明确版本号/机型后缀时视为需版本澄清。"""
    q = (query or "").strip()
    if not q:
        return False
    has_intro = any(m in q for m in _INTRO_MARKERS)
    devices = query_target_devices(q)
    if not has_intro and not (devices and len(q) <= 16):
        return False
    if re.search(
        r"([0-9]+\.[0-9]+|双屏版|青春版|旗舰版|第[一二三四五六七八九十\d]+代|\bPro\b|\bLite\b)",
        q,
        re.I,
    ):
        return False
    return bool(has_intro or devices)


def query_in_kb_scope(query: str) -> bool:
    q = query or ""
    others = query_target_devices(q)
    if others and not any(t in q for t in ("办公本", "智能办公本", "电磁笔", "手写笔")):
        return False
    return True


def analyze_product_scope(query: str) -> dict[str, Any]:
    """kind: kb_scope | iflytek_device | non_iflytek | general（不预判 KB 有无）。"""
    q = (query or "").strip()
    if not q:
        return {"kind": "general", "devices": [], "reason": "空问句"}

    has_ifly = _has_iflytek_brand(q)
    has_other_brand = _has_non_iflytek_brand(q)
    devices = query_target_devices(q)
    kb_hit = any(t in q for t in KB_SCOPE_TERMS)
    generic_hw = [g for g in GENERIC_HARDWARE if g in q]

    if has_other_brand and not has_ifly:
        brand = next((b for b in NON_IFLYTEK_BRANDS if b in q), "其他品牌")
        return {
            "kind": "non_iflytek",
            "devices": devices or generic_hw,
            "brand": brand,
            "reason": f"检测到非讯飞品牌「{brand}」，委婉拒答",
        }

    if devices and not kb_hit:
        if has_ifly:
            return {
                "kind": "iflytek_device",
                "devices": devices,
                "reason": (
                    f"讯飞硬件品类「{'/'.join(devices)}」"
                    + (
                        "，介绍问法下版本/机型未指定"
                        if is_broad_product_intro(q)
                        else ""
                    )
                ),
            }
        return {
            "kind": "non_iflytek",
            "devices": devices,
            "brand": "",
            "reason": f"未指明讯飞品牌的硬件「{'/'.join(devices)}」，委婉拒答并引导",
        }

    if generic_hw and not has_ifly and not kb_hit:
        return {
            "kind": "non_iflytek",
            "devices": generic_hw,
            "brand": "",
            "reason": "泛硬件问法且无讯飞/办公本语境，委婉拒答",
        }

    if kb_hit or (has_ifly and not devices):
        return {
            "kind": "kb_scope",
            "devices": [],
            "reason": "知识库主域或讯飞办公本相关",
        }

    return {"kind": "general", "devices": [], "reason": "未识别到明确产品域"}


def polite_refuse_non_iflytek(query: str, scope: dict[str, Any] | None = None) -> str:
    scope = scope or analyze_product_scope(query)
    brand = (scope.get("brand") or "").strip()
    devices = scope.get("devices") or []
    device_s = "、".join(devices[:3]) if devices else "该设备"

    if brand:
        lead = (
            f"很抱歉，我是**讯飞星火智能办公本小助手**，主要服务讯飞智能办公本"
            f"及讯飞旗下相关硬件。您提到的「{brand}」相关产品不在我的专业解答范围内。"
        )
    else:
        lead = (
            f"很抱歉，我是**讯飞星火智能办公本小助手**，目前主要解答"
            f"**讯飞智能办公本、电磁笔**以及**讯飞品牌**相关硬件问题。"
            f"关于「{device_s}」，若不是讯飞产品，我暂时无法给出准确专业的说明。"
        )

    return (
        f"{lead}\n\n"
        "1. 我可以帮您什么\n"
        "- 讯飞智能办公本（X5 Pro / X3 / T2 等）的操作、规格、故障排查\n"
        "- 电磁笔配对、书写与设置相关问题\n"
        "- 讯飞旗下其他硬件（如翻译机、鼠标等）在确认版本后的介绍与说明\n\n"
        "不确定说明\n"
        "- 非讯飞品牌硬件的参数、兼容性与售后，建议查阅对应品牌官方资料\n\n"
        "主要依据来源\n"
        "- 知识库：无（超出当前助手服务范围）\n"
        "- 搜索：无\n\n"
        "如果您想了解的是**讯飞**产品，欢迎直接说产品名或使用场景，我再为您详细说明。"
    )


def hits_cover_target(query: str, hits: list[dict[str, Any]]) -> bool:
    targets = query_target_devices(query)
    if not targets:
        stop = {
            "怎么", "如何", "什么", "是否", "可以", "怎样", "给我", "介绍",
            "一下", "进行", "使用", "说明", "问题", "讯飞", "星火",
        }
        keys = [
            w
            for w in re.findall(r"[\u4e00-\u9fff]{2,}", query or "")
            if w not in stop and len(w) >= 2
        ]
        if not keys or not hits:
            return bool(hits)
        blob = "\n".join(
            f"{(h.get('heading_path') or '')} {(h.get('text') or '')}" for h in hits[:8]
        )
        return sum(1 for k in keys[:6] if k in blob) >= 1

    blob = "\n".join(
        f"{(h.get('heading_path') or '')} {(h.get('text') or '')} {(h.get('source') or '')}"
        for h in (hits or [])[:10]
    )
    return any(t in blob for t in targets)


def is_kb_product_mismatch(query: str, hits: list[dict[str, Any]]) -> dict[str, Any]:
    targets = query_target_devices(query)
    if not targets:
        return {"mismatch": False, "drop_kb": False, "targets": [], "reason": ""}

    if hits_cover_target(query, hits):
        return {
            "mismatch": False,
            "drop_kb": False,
            "targets": targets,
            "reason": "命中已覆盖目标设备",
        }

    blob = "\n".join(
        f"{(h.get('heading_path') or '')} {(h.get('text') or '')}" for h in (hits or [])[:8]
    )
    office_heavy = any(t in blob for t in ("办公本", "智能办公本", "电磁笔", "墨水屏"))
    reason = (
        f"用户询问「{'/'.join(targets)}」，知识库召回未覆盖该设备"
        + ("，多为办公本相关旁支内容" if office_heavy else "")
        + "；应丢弃跑题知识库命中，改用外搜按目标产品作答"
    )
    return {
        "mismatch": True,
        "drop_kb": True,
        "targets": targets,
        "reason": reason,
        "office_heavy": office_heavy,
    }


def filter_hits_for_query(
    query: str, hits: list[dict[str, Any]], *, drop_kb: bool = False
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for h in hits or []:
        st = (h.get("source_type") or "kb").lower()
        is_web = st in ("bing", "baidu", "web")
        if drop_kb and not is_web:
            continue
        out.append(h)
    return out
