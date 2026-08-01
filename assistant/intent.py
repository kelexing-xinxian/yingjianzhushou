"""阶段 2：意图识别（chat / clear_qa / fuzzy_qa）。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import config

_CHAT_PATTERNS = [
    r"^(你好|您好|嗨|hi|hello|早上好|晚上好|下午好)[!！。.]*$",
    r"^(谢谢|多谢|感谢|辛苦了|拜拜|再见|bye)[!！。.]*$",
    r"^(你是谁|你叫什么|你能做什么|介绍一下你自己)",
    r"^(哈哈|呵呵|嗯嗯|好的|ok|收到)[!！。.]*$",
]

_QA_KEYWORDS = (
    "办公本",
    "电磁笔",
    "手写笔",
    "压感",
    "断触",
    "延迟",
    "配对",
    "续航",
    "电池",
    "开机",
    "关机",
    "WiFi",
    "wifi",
    "投屏",
    "同屏",
    "录音",
    "转写",
    "固件",
    "升级",
    "说明书",
    "规格",
    "参数",
    "T2",
    "X5",
    "X3",
    "Air",
    "讯飞",
    "星火",
    "墨水屏",
    "橡皮擦",
    "翻页",
    "PDF",
    "导入",
    "导出",
    "客服",
    "售后",
    "充电",
    "屏幕",
    "显示",
    "故障",
    "无法",
    "怎么",
    "如何",
    "多少",
)

_CLEAR_MARKERS = (
    "怎么",
    "如何",
    "步骤",
    "设置",
    "配对",
    "断触",
    "延迟",
    "压感",
    "续航",
    "充电",
    "升级",
    "固件",
    "投屏",
    "转写",
    "录音",
    "导出",
    "导入",
    "故障",
    "无法",
    "连不上",
    "参数",
    "规格",
    "多少",
    "几级",
    "支持吗",
    "能不能",
)

_FUZZY_PATTERNS = [
    r"(功能|能做什么|有什么用|怎么样|介绍一下|概览|能力|特色|卖点)",
    r"^(办公本|智能办公本|讯飞办公本|星火办公本).{0,6}$",
    r"^(这个|那个|它).{0,8}(怎么样|好不好|行不行)",
]


@dataclass
class IntentResult:
    intent: str  # chat | clear_qa | fuzzy_qa | out_of_scope
    confidence: float
    reason: str
    used_llm: bool = False


def route_intent(result: IntentResult) -> str:
    """将分类结果映射为执行路由：chat | clear_qa | fuzzy_qa | out_of_scope。"""
    intent = result.intent
    conf = float(result.confidence or 0)

    if intent == "out_of_scope":
        return "out_of_scope"

    if intent == "chat" and conf >= config.INTENT_CHAT_CONFIDENCE:
        return "chat"
    if intent == "chat":
        return "clear_qa"

    if intent == "fuzzy_qa" and conf >= config.INTENT_FUZZY_CONFIDENCE:
        return "fuzzy_qa"
    if intent == "fuzzy_qa":
        # 模糊置信度不足：默认清晰业务，避免过度打扰
        return "clear_qa"

    return "clear_qa"


def classify_intent(
    query: str, history: list[dict[str, Any]] | None = None
) -> IntentResult:
    """规则优先；置信度不足时可选 LLM 三分类。"""
    q = (query or "").strip()
    if not q:
        return IntentResult("chat", 0.9, "空输入视为闲聊")

    # 产品域优先：非讯飞拒答；讯飞硬件介绍但版本未指定 → fuzzy（不在此预判知识库）
    try:
        from .product_scope import analyze_product_scope, is_broad_product_intro

        scope = analyze_product_scope(q)
        kind = scope.get("kind")
        if kind == "non_iflytek":
            return IntentResult(
                "out_of_scope",
                0.95,
                str(scope.get("reason") or "非讯飞硬件，委婉拒答"),
            )
        if kind == "iflytek_device":
            devices = scope.get("devices") or []
            if is_broad_product_intro(q) and devices:
                return IntentResult(
                    "fuzzy_qa",
                    0.9,
                    (
                        f"产品介绍意图明确，但未指定「{'/'.join(devices)}」的具体版本/机型，"
                        "需先做版本澄清（不在意图阶段预判知识库）"
                    ),
                )
            # 已带版本或具体操作：交由后续规则 / ReAct，不在此拒答或强制澄清
    except Exception as exc:  # noqa: BLE001
        print(f"[Intent] 产品域判定失败: {exc}")

    for pat in _CHAT_PATTERNS:
        if re.search(pat, q, re.I):
            return IntentResult("chat", 0.92, f"匹配闲聊模式: {pat}")

    for pat in _FUZZY_PATTERNS:
        if re.search(pat, q, re.I):
            # 若同时含具体操作词，倾向清晰问答
            if any(m in q for m in _CLEAR_MARKERS):
                break
            return IntentResult("fuzzy_qa", 0.78, f"匹配模糊业务模式: {pat}")

    hits = sum(1 for k in _QA_KEYWORDS if k.lower() in q.lower())
    clear_hits = sum(1 for m in _CLEAR_MARKERS if m in q)

    if hits >= 1 and clear_hits >= 1:
        conf = min(0.95, 0.6 + 0.08 * hits + 0.05 * clear_hits)
        return IntentResult("clear_qa", conf, f"领域关键词 {hits} + 具体操作 {clear_hits}")

    if hits >= 2 and clear_hits == 0 and len(q) <= 16:
        return IntentResult("fuzzy_qa", 0.72, "宽泛品类短问，需澄清细分方向")

    if hits >= 1:
        conf = min(0.9, 0.55 + 0.1 * hits)
        return IntentResult("clear_qa", conf, f"命中领域关键词 {hits} 个")

    hist = history or []
    recent = " ".join((t.get("content") or "") for t in hist[-4:])
    if any(k in recent for k in ("电磁笔", "办公本", "T2", "X5", "配对", "压感")):
        if len(q) <= 20:
            if any(m in q for m in _CLEAR_MARKERS) or ("?" in q or "？" in q):
                return IntentResult("clear_qa", 0.72, "结合历史上下文的短追问")
            return IntentResult("fuzzy_qa", 0.65, "历史相关但当前问句偏宽泛")

    if ("?" in q or "？" in q) and any(
        w in q for w in ("怎么", "如何", "什么", "哪", "能否", "可以")
    ):
        return IntentResult("clear_qa", 0.62, "疑问句启发式")

    if config.DEEPSEEK_API_KEY:
        try:
            from src.llm.deepseek import chat_json

            obj = chat_json(
                [
                    {
                        "role": "system",
                        "content": (
                            "判断用户意图，仅输出 JSON："
                            '{"intent":"chat|clear_qa|fuzzy_qa|out_of_scope","confidence":0-1,"reason":"..."}。\n'
                            "chat=问候闲聊；\n"
                            "clear_qa=讯飞智能办公本/电磁笔等清晰产品操作、故障、参数问答；\n"
                            "fuzzy_qa=业务相关但需求宽泛，或讯飞其他硬件（翻译机/鼠标等）需澄清；\n"
                            "out_of_scope=明确的非讯飞品牌硬件/竞品设备，应拒答。"
                        ),
                    },
                    {"role": "user", "content": f"问题：{q}"},
                ],
                temperature=0.0,
                max_tokens=140,
            )
            intent = str(obj.get("intent") or "clear_qa").lower()
            if intent not in ("chat", "clear_qa", "fuzzy_qa", "out_of_scope"):
                intent = "clear_qa" if intent in ("qa", "business") else "clear_qa"
            conf = float(obj.get("confidence") or 0.6)
            return IntentResult(
                intent, conf, str(obj.get("reason") or "llm"), used_llm=True
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[Intent] LLM 分类失败: {exc}")

    return IntentResult("clear_qa", 0.5, "默认清晰业务问答")
