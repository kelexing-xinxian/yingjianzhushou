"""Reflection 自省：5 维缺陷校验 → 规范化 / 重生成 → 异步样本学习。"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import config
from .answer_style import REFLECTION_FOCUS_RULES, REFLECTION_REVIEW_HINT
from .stream_events import evt, thinking_item, thinking_step

_DIMS = (
    ("accuracy", "准确性"),
    ("completeness", "完整性"),
    ("professionalism", "专业性"),
    ("structure", "结构性"),
    ("consistency", "一致性"),
)

_JSON_OBJ = re.compile(r"\{[\s\S]*\}")


@dataclass
class DefectItem:
    dimension: str
    severity: str  # low | medium | high
    detail: str


@dataclass
class DefectReport:
    has_defect: bool
    score: float  # 0~1 越高越好
    items: list[DefectItem] = field(default_factory=list)
    summary: str = ""
    used_llm: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "has_defect": self.has_defect,
            "score": round(self.score, 3),
            "summary": self.summary,
            "used_llm": self.used_llm,
            "items": [asdict(x) for x in self.items],
        }


@dataclass
class ReflectResult:
    raw_answer: str
    final_answer: str
    defect_report: DefectReport
    action: str  # polish | regenerate | passthrough
    evidence_excerpt: str = ""
    elapsed_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "raw_answer": self.raw_answer,
            "final_answer": self.final_answer,
            "action": self.action,
            "elapsed_ms": round(self.elapsed_ms, 1),
            "defect_report": self.defect_report.to_dict(),
        }


def _safe_chat(messages: list[dict[str, str]], *, max_tokens: int = 1200, temperature: float = 0.15) -> str:
    try:
        from src.llm.deepseek import DeepSeekError, chat

        return chat(messages, max_tokens=max_tokens, temperature=temperature)
    except Exception as exc:  # noqa: BLE001
        print(f"[Reflection] LLM 调用失败：{exc}")
        return ""


def _parse_json(text: str) -> dict[str, Any] | None:
    raw = (text or "").strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = _JSON_OBJ.search(raw)
        if not m:
            return None
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            return None


def _evidence_excerpt(hits: list[dict[str, Any]], limit: int = 2800) -> str:
    parts: list[str] = []
    n = 0
    for i, h in enumerate(hits or [], 1):
        st = (h.get("source_type") or "kb").lower()
        tag = "搜索" if st in ("bing", "baidu", "web") else "证据"
        head = (h.get("heading_path") or h.get("source") or "")[:80]
        body = (h.get("text") or "")[:420]
        block = f"[{tag}{i}] {head}\n{body}"
        if n + len(block) > limit:
            break
        parts.append(block)
        n += len(block)
    return "\n\n".join(parts)


def _heuristic_defects(
    *,
    query: str,
    answer: str,
    hits: list[dict[str, Any]],
    pipeline_mode: str,
) -> DefectReport:
    items: list[DefectItem] = []
    ans = (answer or "").strip()
    q = (query or "").strip()

    if not ans:
        items.append(DefectItem("completeness", "high", "答案为空"))
    elif pipeline_mode in ("react", "cache_hit") and len(ans) < 40:
        items.append(DefectItem("completeness", "medium", "答案过短，可能未充分作答"))

    blob = "\n".join((h.get("text") or "") for h in (hits or []))
    if hits and ans:
        # 简单数值未落证据
        for m in re.findall(
            r"\d+(?:\.\d+)?\s*(?:小时|分钟|毫秒|g|GB|mAh|Hz|级|英寸)|"
            r"\d+(?:\.\d+)?%",
            ans,
        ):
            token = m.strip()
            if len(token) >= 2 and token not in blob and token.replace(" ", "") not in blob.replace(" ", ""):
                items.append(
                    DefectItem("accuracy", "high", f"参数「{token}」未在检索证据中直接出现")
                )
                break

    if pipeline_mode in ("react", "cache_hit"):
        if "主要依据来源" not in ans and hits:
            items.append(DefectItem("structure", "medium", "缺少独立「主要依据来源」小节"))
        if not re.search(r"\[(证据|搜索)\s*\d+\]", ans) and hits:
            items.append(DefectItem("consistency", "medium", "正文未标注 [证据N]/[搜索N] 引用"))
        if re.search(r"###\s|####\s", ans):
            items.append(DefectItem("structure", "low", "仍含 Markdown ### 标题，格式不统一"))
        # 关键特性与来源混写粗检
        if re.search(r"关键特性[\s\S]{0,120}主要依据来源", ans) and re.search(
            r"\d+[\.、]\s*.*关键特性", ans
        ):
            items.append(
                DefectItem("structure", "medium", "「关键特性」与「主要依据来源」可能混在同一编号小节")
            )

    casual = ("哈哈", "嘿嘿", "随便", "大概吧", "我觉得可能")
    if any(x in ans for x in casual):
        items.append(DefectItem("professionalism", "medium", "语气偏口语，专业度不足"))

    # 问题关键词覆盖（核心回扣）
    stop = {
        "怎么", "如何", "什么", "是否", "可以", "怎样", "多少", "哪个", "哪些",
        "一下", "进行", "使用", "说明", "介绍", "问题",
    }
    keys = [
        w
        for w in re.findall(r"[\u4e00-\u9fff]{2,}", q)
        if w not in stop and len(w) >= 2
    ]
    if keys and ans and pipeline_mode in ("react", "cache_hit"):
        hit_n = sum(1 for k in keys[:8] if k in ans)
        if hit_n == 0 and len(keys) >= 2:
            items.append(
                DefectItem("completeness", "high", "答案未回扣用户问题中的关键实体，疑似答非所问")
            )
        elif hit_n <= 1 and len(keys) >= 4:
            items.append(
                DefectItem("completeness", "medium", "答案对用户核心关键词覆盖偏弱，主次可能偏移")
            )

        # 导语（首段）应尽量命中核心词，避免次要内容抢占开场
        lead = ans.split("\n", 1)[0][:120]
        lead_hits = sum(1 for k in keys[:5] if k in lead)
        if lead_hits == 0 and len(keys) >= 2 and len(ans) > 80:
            items.append(
                DefectItem(
                    "structure",
                    "medium",
                    "导语未直接回应用户核心诉求，结论未先行",
                )
            )

    high = sum(1 for it in items if it.severity == "high")
    med = sum(1 for it in items if it.severity == "medium")
    score = max(0.0, 1.0 - 0.22 * high - 0.12 * med - 0.05 * (len(items) - high - med))
    has_defect = high > 0 or med >= 2 or (med >= 1 and high >= 0 and score < 0.78)
    summary = (
        "；".join(f"{it.dimension}:{it.detail}" for it in items[:4])
        if items
        else "启发式检查未发现明显缺陷"
    )
    return DefectReport(has_defect=has_defect, score=score, items=items, summary=summary, used_llm=False)


def _llm_defects(
    *,
    query: str,
    answer: str,
    evidence: str,
    pipeline_mode: str,
    base: DefectReport,
) -> DefectReport:
    if not config.REFLECTION_USE_LLM:
        return base
    prompt = (
        "你是讯飞智能办公本产品问答的质量评审员。请对「原始答案」做五维缺陷评审，"
        "维度：accuracy(准确性)、completeness(完整性)、professionalism(专业性)、"
        "structure(结构性)、consistency(一致性)。\n"
        "只输出 JSON："
        '{"has_defect":true/false,"score":0~1,"summary":"...","items":'
        '[{"dimension":"...","severity":"low|medium|high","detail":"..."}]}。\n'
        "评分规则：事实须能被证据支持；需分节清晰、来源独立；术语专业；引用一致。\n"
        f"{REFLECTION_REVIEW_HINT}\n"
        "若答案答非所问、主次颠倒（次要信息占据主体）、导语未给核心结论，"
        "completeness 或 structure 至少给 medium/high，并令 has_defect=true。\n"
        f"pipeline_mode={pipeline_mode}\n"
        f"用户问题：{query}\n"
        f"检索证据摘录：\n{evidence or '（无）'}\n"
        f"原始答案：\n{answer}\n"
    )
    text = _safe_chat(
        [
            {"role": "system", "content": "你只输出合法 JSON，不输出其它文字。"},
            {"role": "user", "content": prompt},
        ],
        max_tokens=700,
        temperature=0.1,
    )
    obj = _parse_json(text)
    if not obj:
        return base
    items: list[DefectItem] = []
    for it in obj.get("items") or []:
        if not isinstance(it, dict):
            continue
        dim = str(it.get("dimension") or "").strip() or "accuracy"
        sev = str(it.get("severity") or "medium").strip().lower()
        if sev not in ("low", "medium", "high"):
            sev = "medium"
        detail = str(it.get("detail") or "").strip()
        if detail:
            items.append(DefectItem(dimension=dim, severity=sev, detail=detail[:200]))
    # 合并启发式高严重项，避免 LLM 漏检硬伤
    seen = {(x.dimension, x.detail[:40]) for x in items}
    for it in base.items:
        if it.severity == "high" and (it.dimension, it.detail[:40]) not in seen:
            items.append(it)
    has_defect = bool(obj.get("has_defect")) or any(x.severity == "high" for x in items)
    try:
        score = float(obj.get("score"))
    except (TypeError, ValueError):
        score = base.score
    score = max(0.0, min(1.0, score))
    summary = str(obj.get("summary") or base.summary or "").strip()[:240]
    return DefectReport(
        has_defect=has_defect or score < float(config.REFLECTION_DEFECT_SCORE_THRESHOLD),
        score=score,
        items=items or base.items,
        summary=summary or base.summary,
        used_llm=True,
    )


def _normalize_prompt(query: str, answer: str, evidence: str, defect: DefectReport | None = None) -> list[dict[str, str]]:
    extra = ""
    if defect and defect.items:
        extra = "已知问题：" + "；".join(f"{i.detail}" for i in defect.items[:5]) + "\n"
    user = (
        f"{extra}"
        f"{REFLECTION_FOCUS_RULES}\n"
        f"用户问题：{query}\n"
        f"证据摘录（只可引用其中事实）：\n{evidence or '（无额外证据）'}\n\n"
        f"待优化答案：\n{answer}"
    )
    return [
        {
            "role": "system",
            "content": (
                "你是星火硬件助理的答案精加工模块。"
                "围绕用户核心诉求做规范化，结论先行、主次分明，只输出最终答案正文。"
            ),
        },
        {"role": "user", "content": user},
    ]


def _regen_prompt(query: str, answer: str, evidence: str, defect: DefectReport) -> list[dict[str, str]]:
    issues = "\n".join(
        f"- [{it.severity}] {it.dimension}: {it.detail}" for it in defect.items[:8]
    ) or defect.summary
    user = (
        "请依据「反思报告」与「检索证据」，重写一份紧扣用户核心诉求的专业产品问答答案。\n"
        f"{REFLECTION_FOCUS_RULES}\n"
        f"用户问题：{query}\n"
        f"反思报告：\n{issues}\n\n"
        f"检索证据：\n{evidence or '（无）'}\n\n"
        f"原始答案（供参考，勿照抄错误处与跑题内容）：\n{answer}"
    )
    return [
        {
            "role": "system",
            "content": (
                "你是星火硬件助理的二次生成模块。"
                "输出高精度、核心先行、主次分明的专业答案，只输出正文。"
            ),
        },
        {"role": "user", "content": user},
    ]


def reflect_and_optimize(
    *,
    query: str,
    raw_answer: str,
    hits: list[dict[str, Any]] | None = None,
    pipeline_mode: str = "react",
    evidence_markdown: str = "",
) -> ReflectResult:
    """同步执行：缺陷校验 → 规范化或重生成。"""
    t0 = time.perf_counter()
    raw = (raw_answer or "").strip()
    mode = (pipeline_mode or "").strip() or "react"
    hits = hits or []

    if not config.REFLECTION_ENABLED or not raw:
        return ReflectResult(
            raw_answer=raw,
            final_answer=raw,
            defect_report=DefectReport(False, 1.0, [], "Reflection 关闭或空答案"),
            action="passthrough",
            elapsed_ms=(time.perf_counter() - t0) * 1000,
        )

    # blocked / 极短系统提示：仅轻量润色或直通
    if mode == "blocked" and config.REFLECTION_SKIP_BLOCKED:
        return ReflectResult(
            raw_answer=raw,
            final_answer=raw,
            defect_report=DefectReport(False, 1.0, [], "blocked 跳过自省"),
            action="passthrough",
            elapsed_ms=(time.perf_counter() - t0) * 1000,
        )

    # 非讯飞拒答：保留委婉话术，不做五维重写
    if mode == "out_of_scope":
        return ReflectResult(
            raw_answer=raw,
            final_answer=raw,
            defect_report=DefectReport(False, 1.0, [], "out_of_scope 委婉拒答直通"),
            action="passthrough",
            elapsed_ms=(time.perf_counter() - t0) * 1000,
        )

    evidence = evidence_markdown.strip() or _evidence_excerpt(hits)
    base = _heuristic_defects(query=query, answer=raw, hits=hits, pipeline_mode=mode)
    if mode == "multi_agent" and getattr(config, "REFLECTION_FAST_MULTI_AGENT", True):
        return ReflectResult(
            raw_answer=raw,
            final_answer=raw,
            defect_report=base,
            action="fast_multi_agent_passthrough",
            elapsed_ms=(time.perf_counter() - t0) * 1000,
        )
    report = base
    if mode in ("react", "cache_hit", "chat", "plan_clarify") and config.REFLECTION_USE_LLM:
        report = _llm_defects(
            query=query, answer=raw, evidence=evidence, pipeline_mode=mode, base=base
        )

    action = "polish"
    final = raw
    if report.has_defect and mode in ("react", "cache_hit"):
        action = "regen"
        regen = _safe_chat(_regen_prompt(query, raw, evidence, report), max_tokens=1600, temperature=0.2)
        if regen.strip():
            final = regen.strip()
        # 重生后再做一次规范化
        polished = _safe_chat(
            _normalize_prompt(query, final, evidence, report),
            max_tokens=1600,
            temperature=0.15,
        )
        if polished.strip():
            final = polished.strip()
            action = "regen"
    else:
        # 无缺陷或闲聊/澄清：轻量规范化
        if mode == "plan_clarify":
            # 澄清引导保留选项结构，仅轻度润色
            polished = _safe_chat(
                [
                    {
                        "role": "system",
                        "content": "润色澄清引导语，保持选项编号与含义不变，只输出润色后全文。",
                    },
                    {
                        "role": "user",
                        "content": f"用户原问：{query}\n待润色：\n{raw}",
                    },
                ],
                max_tokens=600,
                temperature=0.2,
            )
            if polished.strip():
                final = polished.strip()
        elif mode == "chat":
            polished = _safe_chat(
                [
                    {
                        "role": "system",
                        "content": "将闲聊回复润色为简洁专业的产品助手口吻，不编造功能，只输出正文。",
                    },
                    {"role": "user", "content": raw},
                ],
                max_tokens=300,
                temperature=0.3,
            )
            if polished.strip():
                final = polished.strip()
        else:
            polished = _safe_chat(
                _normalize_prompt(query, raw, evidence, report if report.has_defect else None),
                max_tokens=1600,
                temperature=0.15,
            )
            if polished.strip():
                final = polished.strip()
            action = "polish"

    return ReflectResult(
        raw_answer=raw,
        final_answer=final or raw,
        defect_report=report,
        action=action,
        evidence_excerpt=evidence[:1200],
        elapsed_ms=(time.perf_counter() - t0) * 1000,
    )


# ---------- 异步样本库与离线学习 ----------

def _samples_path() -> Path:
    path = Path(config.REFLECTION_SAMPLES_JSONL)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _insights_path() -> Path:
    path = Path(config.REFLECTION_INSIGHTS_JSON)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def persist_reflection_sample(sample: dict[str, Any]) -> None:
    row = {
        **sample,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    path = _samples_path()
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _offline_tune_from_samples(max_lines: int = 80) -> dict[str, Any]:
    """基于近期样本归纳可迭代的 Prompt / 规则建议（不自动改线上 Prompt，只写 insights）。"""
    path = _samples_path()
    if not path.exists():
        return {"ok": False, "reason": "no_samples"}
    lines = path.read_text(encoding="utf-8").splitlines()[-max_lines:]
    samples = []
    for ln in lines:
        try:
            samples.append(json.loads(ln))
        except json.JSONDecodeError:
            continue
    if len(samples) < int(config.REFLECTION_TUNE_MIN_SAMPLES):
        return {"ok": False, "reason": "insufficient_samples", "n": len(samples)}

    dim_counter: dict[str, int] = {}
    actions: dict[str, int] = {}
    for s in samples:
        actions[str(s.get("action") or "")] = actions.get(str(s.get("action") or ""), 0) + 1
        report = s.get("defect_report") or {}
        for it in report.get("items") or []:
            dim = str((it or {}).get("dimension") or "unknown")
            dim_counter[dim] = dim_counter.get(dim, 0) + 1

    top_dims = sorted(dim_counter.items(), key=lambda x: -x[1])[:5]
    suggestions = []
    for dim, cnt in top_dims:
        if dim == "accuracy":
            suggestions.append("加强幻觉检测与证据对齐：生成后强制核对数值是否出现在证据中。")
        elif dim == "completeness":
            suggestions.append("优化 ReAct Reason 关键词与充足度判定，减少要点遗漏。")
        elif dim == "structure":
            suggestions.append("强化答案模板：业务小节与「主要依据来源」必须分卡输出。")
        elif dim == "professionalism":
            suggestions.append("迭代规范化模板：统一产品术语与加粗规格写法。")
        elif dim == "consistency":
            suggestions.append("校验 [证据N]/[搜索N] 编号与 hits 列表对齐。")
        else:
            suggestions.append(f"关注维度 {dim}（样本命中 {cnt} 次）。")

    insights = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "sample_window": len(samples),
        "action_dist": actions,
        "defect_dim_dist": dict(top_dims),
        "tune_suggestions": suggestions,
        "pipelines": {
            "intent_prompt": "根据高频 fuzzy/chat 误分样本回看 intent 规则与 LLM 提示。",
            "react_reason": "根据 incompleteness/accuracy 样本收紧 search_query 与充足度阈值。",
            "hallucination_rules": "把高频无来源数值模式写入 hallucination 规则。",
            "normalize_template": "把 structure/professionalism 建议并入规范化 Prompt。",
        },
    }
    _insights_path().write_text(
        json.dumps(insights, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {"ok": True, "insights": insights}


def schedule_async_learning(sample: dict[str, Any]) -> None:
    if not config.REFLECTION_ASYNC_LEARN:
        return

    def _job() -> None:
        try:
            persist_reflection_sample(sample)
            # 每隔一批样本尝试更新 insights
            path = _samples_path()
            n = 0
            if path.exists():
                n = sum(1 for _ in path.open("r", encoding="utf-8"))
            if n and n % max(1, int(config.REFLECTION_TUNE_EVERY_N)) == 0:
                _offline_tune_from_samples()
        except Exception as exc:  # noqa: BLE001
            print(f"[Reflection] 异步学习失败：{exc}")

    threading.Thread(target=_job, name="reflection-learn", daemon=True).start()


def iter_reflection_stream(
    *,
    query: str,
    raw_answer: str,
    hits: list[dict[str, Any]] | None = None,
    pipeline_mode: str = "react",
    evidence_markdown: str = "",
    step_index: int = 90,
    stream_answer: bool = True,
    chunk_size: int = 12,
) -> Iterator[dict[str, Any]]:
    """
    产出 Reflection 思考步骤 +（可选）流式最终答案事件。
    最后额外 yield event=reflection_done，data=ReflectResult.to_dict()。
    """
    hits = hits or []
    yield thinking_step(step_index, "Reflection：答案自省与专业化精加工", [])
    yield thinking_item(step_index, "原始答案", (raw_answer or "")[:220] + ("…" if len(raw_answer or "") > 220 else ""))

    result = reflect_and_optimize(
        query=query,
        raw_answer=raw_answer,
        hits=hits,
        pipeline_mode=pipeline_mode,
        evidence_markdown=evidence_markdown,
    )
    report = result.defect_report
    yield thinking_item(
        step_index,
        "五维校验",
        f"{'发现缺陷' if report.has_defect else '无明显缺陷'} · score={report.score:.2f} · {report.summary[:160]}",
    )
    yield thinking_item(
        step_index,
        "优化动作",
        {"polish": "规范化精加工", "regen": "按反思报告重生成+规范化", "passthrough": "直通"}.get(
            result.action, result.action
        ),
    )

    if stream_answer:
        ans = result.final_answer or raw_answer or ""
        yield evt("answer_start")
        for i in range(0, len(ans), chunk_size):
            yield evt("answer_delta", text=ans[i : i + chunk_size])
            time.sleep(0.008)
        yield evt("answer_done", text=ans)

    yield evt("reflection_done", **result.to_dict())
