"""构建图2风格的「思考过程」结构化数据，供前端展示。"""
from __future__ import annotations

from typing import Any


def build_thinking(
    *,
    query: str,
    cleaned: str,
    intent: dict[str, Any] | None,
    cache_hit: bool,
    history_turns: int,
    retrieval: dict[str, Any] | None,
    hallucination: dict[str, Any] | None,
    elapsed_ms: float | None = None,
    plan_thought: str = "",
) -> dict[str, Any]:
    """返回 {summary, elapsed_sec, steps:[{title, items:[{label,text}]}]}"""
    ret = retrieval or {}
    intent = intent or {}
    hall = hallucination or {}
    steps: list[dict[str, Any]] = []

    # 1 分析请求
    steps.append(
        {
            "title": "分析用户的请求",
            "items": [
                {
                    "label": "原始问题",
                    "text": query,
                },
                {
                    "label": "标准化清洗",
                    "text": cleaned if cleaned != query else "无需额外清洗，保留原语义",
                },
                {
                    "label": "会话上下文",
                    "text": f"本会话滑动窗口已加载最近 {history_turns} 轮对话"
                    if history_turns
                    else "本会话暂无历史对话，按单轮问答处理",
                },
            ],
        }
    )

    # 2 意图与路由
    intent_name = intent.get("intent") or ("cache" if cache_hit else "qa")
    conf = intent.get("confidence")
    conf_s = f"{float(conf):.2f}" if isinstance(conf, (int, float)) else "-"
    steps.append(
        {
            "title": "确定意图与隐含需求",
            "items": [
                {
                    "label": "意图分类",
                    "text": f"{intent_name}（置信度 {conf_s}）· {intent.get('reason') or ''}",
                },
                {
                    "label": "路由决策",
                    "text": (
                        "缓存命中，跳过 RAG/LLM，直接复用历史结构化答案"
                        if cache_hit
                        else (
                            "闲聊短路：返回预设答复，不消耗向量与生成资源"
                            if intent_name == "chat"
                            else (plan_thought or "进入专业问答：answer_question 工具链")
                        )
                    ),
                },
            ],
        }
    )

    if not cache_hit and intent_name == "qa":
        rewrite = ret.get("rewrite") or cleaned
        expansions = ret.get("expansions") or []
        hyde_on = bool(ret.get("hyde_used"))
        hyde_reason = ret.get("hyde_reason") or ("已启用" if hyde_on else "已跳过")
        steps.append(
            {
                "title": "检索策略规划（Query 增强）",
                "items": [
                    {
                        "label": "技术 · Query 重写",
                        "text": f"将口语问题改写为检索友好句：「{rewrite}」"
                        + ("（DeepSeek）" if ret.get("rewrite_llm") else "（规则降级）"),
                    },
                    {
                        "label": "技术 · 多路拓展",
                        "text": (
                            " · ".join(expansions)
                            if expansions
                            else "未生成拓展句，仅保留原问与改写问"
                        ),
                    },
                    {
                        "label": "技术 · HyDE",
                        "text": (
                            f"开启：生成假设说明书段落用于向量召回。预览：「{(ret.get('hyde_preview') or '')[:80]}…」"
                            if hyde_on
                            else f"关闭：{hyde_reason}"
                        ),
                    },
                    {
                        "label": "并行召回",
                        "text": (
                            f"原生问句 + 增强 Query + "
                            f"{'HyDE' if hyde_on else '无HyDE'}，共 {ret.get('recall_lists', 0)} 路；"
                            f"候选池 {ret.get('candidate_count', 0)} 条"
                        ),
                    },
                ],
            }
        )

        steps.append(
            {
                "title": "融合精排与证据筛选",
                "items": [
                    {
                        "label": "技术 · RRF 融合",
                        "text": "多路召回按倒数排名融合，消除单路偏好偏差",
                    },
                    {
                        "label": "技术 · Rerank",
                        "text": (
                            f"后端 {ret.get('rerank_backend') or '-'}；"
                            f"阈值过滤后保留 Top-{ret.get('final_top_k') or len(ret.get('filtered_scores') or []) or '-'} 证据"
                        ),
                    },
                    {
                        "label": "证据质量",
                        "text": (
                            f"过滤掉低相关片段 {ret.get('dropped_by_threshold', 0)} 条"
                            if ret.get("dropped_by_threshold") is not None
                            else "已完成去重与相关性筛选"
                        ),
                    },
                ],
            }
        )

        hall_ok = hall.get("ok", True)
        steps.append(
            {
                "title": "答案生成与自我校验",
                "items": [
                    {
                        "label": "技术 · 约束生成",
                        "text": (
                            f"使用 {ret.get('answer_model') or 'DeepSeek'}："
                            "先内部思考证据要点，再总结并格式化输出；"
                            "仅允许依据知识库证据作答，结论需可追溯到文档片段"
                            + ("（已启用先思考）" if ret.get("llm_think_first") else "")
                        ),
                    },
                    {
                        "label": "模型思考摘要",
                        "text": (ret.get("llm_reasoning_preview") or "")[:200]
                        or "（无独立思考摘要 / 已直接作答）",
                    },
                    {
                        "label": "幻觉校验",
                        "text": hall.get("note")
                        or ("通过：关键参数可在证据中定位" if hall_ok else "存在风险提示"),
                    },
                    {
                        "label": "输出策略",
                        "text": (
                            "证据不足时明确告知无法回答，并建议查阅说明书或联系客服，避免编造"
                        ),
                    },
                ],
            }
        )

    elapsed_sec = None
    if elapsed_ms is not None:
        elapsed_sec = round(float(elapsed_ms) / 1000.0, 1)

    summary = "思考完成"
    if cache_hit:
        summary = "思考完成（缓存命中）"
    elif intent_name == "chat":
        summary = "思考完成（闲聊短路）"
    if elapsed_sec is not None:
        summary = f"{summary}（约 {elapsed_sec} 秒）"

    return {
        "summary": summary,
        "elapsed_sec": elapsed_sec,
        "steps": steps,
        "cache_hit": cache_hit,
        "intent": intent_name,
    }
