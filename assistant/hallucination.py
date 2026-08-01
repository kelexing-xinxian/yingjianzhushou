"""幻觉校验：抽取事实与证据比对；支持删段与触发二次生成。"""
from __future__ import annotations

import re
from typing import Any

import config

_NUM_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:小时|分钟|g|GB|mAh|Hz|级)|"
    r"\d+(?:\.\d+)?%"
)
_PARA_SPLIT = re.compile(r"\n\s*\n+")


def _evidence_blob(hits: list[dict[str, Any]]) -> str:
    return "\n".join((h.get("text") or "") for h in hits)


def _risk_tokens(answer: str, blob: str) -> list[str]:
    risks: list[str] = []
    for m in _NUM_RE.findall(answer or ""):
        token = m.strip()
        if len(token) < 2:
            continue
        if token not in blob and token.replace(" ", "") not in blob.replace(" ", ""):
            if re.fullmatch(r"\d+", token) and int(token) <= 20:
                continue
            risks.append(token)
    return risks


def _strip_risky_paragraphs(answer: str, risks: list[str]) -> str:
    """删除包含无来源数值的段落；若删空则返回空串。"""
    if not answer or not risks:
        return answer
    paras = _PARA_SPLIT.split(answer.strip())
    kept: list[str] = []
    for p in paras:
        if any(r in p for r in risks):
            # 整段含风险数值 → 丢弃
            continue
        kept.append(p)
    return "\n\n".join(kept).strip()


def check_hallucination(answer: str, hits: list[dict[str, Any]]) -> dict[str, Any]:
    """
    抽取答案中的数字/专名，检查是否出现在证据中。
    返回 {ok, risk_spans, note, patched_answer?, need_regen?}
    """
    if not config.HALLUCINATION_CHECK:
        return {"ok": True, "skipped": True, "risk_spans": [], "note": ""}

    ans = (answer or "").strip()
    if not ans or not hits:
        return {"ok": True, "risk_spans": [], "note": "无校验对象"}

    if any(
        x in ans
        for x in ("证据不足", "暂无相关", "未在知识库", "不确定", "无法从现有证据")
    ):
        return {"ok": True, "risk_spans": [], "note": "答案已声明证据不足"}

    blob = _evidence_blob(hits)
    risks = _risk_tokens(ans, blob)
    if not risks:
        return {"ok": True, "risk_spans": [], "note": "证据覆盖检查通过"}

    stripped = _strip_risky_paragraphs(ans, risks)
    if stripped and stripped != ans:
        return {
            "ok": False,
            "risk_spans": risks,
            "note": f"检测到无来源参数：{', '.join(risks[:8])}，已删除风险段落。",
            "patched_answer": stripped,
            "need_regen": False,
            "action": "strip",
        }

    # 无法安全删段 → 触发一次二次生成
    return {
        "ok": False,
        "risk_spans": risks,
        "note": f"检测到无来源参数：{', '.join(risks[:8])}，建议精简素材二次生成。",
        "need_regen": True,
        "action": "regen",
        "patched_answer": (
            ans
            + "\n\n（校验提示：部分数值/参数未在检索证据中直接出现，请以说明书原文为准。）"
        ),
    }
