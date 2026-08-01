"""ReAct 链路：Reason 策略 → Act RAG → 充足度 → Bing → 结构化生成 → 幻觉校验。"""
from __future__ import annotations

import re
import time
from typing import Any, Iterator

import config
from .bing_search import build_officebook_search_queries, merge_evidence, search_bing
from .hallucination import check_hallucination
from .product_scope import (
    filter_hits_for_query,
    is_kb_product_mismatch,
    query_target_devices,
)
from .stream_events import evt, thinking_item, thinking_step


def reason_retrieval_strategy(
    query: str, *, history_text: str = ""
) -> dict[str, Any]:
    """LLM 规划检索关键词与是否多路/HyDE；失败则规则降级。"""
    q = (query or "").strip()
    fallback = {
        "keywords": [q],
        "web_keywords": [q],
        "need_multi": True,
        "hyde": len(q) >= config.RETRIEVAL_HYDE_MIN_CHARS,
        "search_query": q,
        "used_llm": False,
    }
    if not q or not config.DEEPSEEK_API_KEY:
        return fallback
    try:
        from src.llm.deepseek import chat_json

        hist = f"历史：\n{history_text}\n\n" if history_text else ""
        obj = chat_json(
            [
                {
                    "role": "system",
                    "content": (
                        "你是检索策略规划器，面向讯飞智能办公本产品问答。"
                        "输出 JSON："
                        '{"keywords":[".."],"need_multi":true,"hyde":false,'
                        '"search_query":"用于向量检索的主查询",'
                        '"web_keywords":["用于百度搜索的词，必须含讯飞/办公本/机型"],'
                        '"reason":"..."}。'
                        "keywords 2-4 个；web_keywords 必须带产品名，禁止单独使用"
                        "「续航」「电池」「省电」等易歧义词。"
                        "若用户问配对/连接/绑定，web_keywords 必须包含"
                        "「电磁笔 配对」「手写笔 连接」等可检索外网的词。"
                    ),
                },
                {"role": "user", "content": f"{hist}问题：{q}"},
            ],
            temperature=0.0,
            max_tokens=220,
        )
        kws = [str(x).strip() for x in (obj.get("keywords") or []) if str(x).strip()]
        web_kws = [
            str(x).strip() for x in (obj.get("web_keywords") or []) if str(x).strip()
        ]
        if any(m in q for m in ("配对", "连接", "绑定")):
            for extra in ("电磁笔 配对", "手写笔 连接 使用", "电磁笔 是否需要配对"):
                if extra not in web_kws:
                    web_kws.append(extra)
        sq = str(obj.get("search_query") or q).strip() or q
        return {
            "keywords": kws or [q],
            "web_keywords": web_kws or kws or [q],
            "need_multi": bool(obj.get("need_multi", True)),
            "hyde": bool(obj.get("hyde", False)),
            "search_query": sq,
            "reason": str(obj.get("reason") or ""),
            "used_llm": True,
        }
    except Exception as exc:  # noqa: BLE001
        print(f"[ReAct] Reason 策略失败: {exc}")
        fallback["error"] = str(exc)
        return fallback


def judge_sufficiency(
    query: str, hits: list[dict[str, Any]]
) -> dict[str, Any]:
    """判断知识库证据是否足以回答用户核心诉求。

    证据未直接覆盖核心诉求则判不足，可触发外搜补证。
    """
    q = (query or "").strip()
    howto_markers = (
        "配对",
        "连接",
        "绑定",
        "配对使用",
        "怎么连",
        "如何连",
        "如何配对",
        "怎么配对",
        "步骤",
        "设置方法",
        "如何用",
        "怎么用",
        "怎么设置",
        "如何设置",
        "故障",
        "无法",
        "对比",
        "区别",
        "参数",
        "规格",
        "续航",
    )
    needs_howto = any(m in q for m in howto_markers)
    pairing_focus = any(
        m in q for m in ("配对", "连接", "绑定", "怎么连", "如何连", "如何配对", "怎么配对")
    )

    if not hits:
        return {
            "sufficient": False,
            "missing": ["无检索证据"],
            "reason": "召回为空",
            "used_llm": False,
            "force_web": True,
        }

    def _evidence_blob() -> str:
        return "\n".join(
            f"{(h.get('heading_path') or '')} {(h.get('text') or '')}" for h in hits[:8]
        )

    blob = _evidence_blob()
    stop = {
        "怎么", "如何", "什么", "是否", "可以", "怎样", "多少", "哪个", "哪些",
        "一下", "进行", "使用", "说明", "介绍", "问题", "办公", "讯飞", "星火",
        "给我",
    }
    q_keys = [
        w
        for w in re.findall(r"[\u4e00-\u9fff]{2,}", q)
        if w not in stop and len(w) >= 2
    ]
    core_cover = sum(1 for k in q_keys[:6] if k in blob) if q_keys else 0

    # 目标设备与知识库错配（如问翻译机却召回办公本）→ 强制外搜并丢弃跑题 KB
    mismatch = is_kb_product_mismatch(q, hits)
    if mismatch.get("mismatch"):
        return {
            "sufficient": False,
            "missing": [f"知识库未覆盖目标设备：{'/'.join(mismatch.get('targets') or [])}"],
            "reason": mismatch.get("reason") or "产品域不匹配",
            "used_llm": False,
            "force_web": True,
            "drop_kb": True,
            "product_mismatch": True,
        }

    # 配对类：证据里几乎不谈配对/连接/绑定，或只谈画笔设置 → 不足
    if pairing_focus:
        pair_hits = sum(
            1
            for kw in ("配对", "蓝牙", "连接", "绑定", "无线", "开机即用", "无需配对", "不用配对")
            if kw in blob
        )
        only_pen_settings = (
            ("画笔" in blob or "笔擦" in blob or "笔锋" in blob)
            and pair_hits == 0
        )
        if pair_hits == 0 or only_pen_settings:
            return {
                "sufficient": False,
                "missing": ["配对/连接步骤未在知识库明确覆盖"],
                "reason": (
                    "用户询问电磁笔配对/连接，知识库片段未直接说明配对流程"
                    "（多为书写/触控设置），需外网搜索补证"
                ),
                "used_llm": False,
                "force_web": True,
            }

    # 通用：问句核心词在证据中覆盖过低 → 不足
    if needs_howto and q_keys and core_cover == 0:
        return {
            "sufficient": False,
            "missing": ["证据未覆盖用户问题核心词"],
            "reason": (
                f"用户核心词（{'、'.join(q_keys[:4])}）未出现在知识库片段中，"
                "疑似答非所问风险，需外搜或换路检索"
            ),
            "used_llm": False,
            "force_web": True,
        }

    # 无 LLM：用重排分启发式
    if not config.DEEPSEEK_API_KEY:
        top = hits[0]
        score = float(top.get("rerank_score") or top.get("rrf_score") or top.get("score") or 0)
        ok = score >= float(config.RERANK_SCORE_THRESHOLD) and len(hits) >= 1
        if needs_howto and (len(hits) < 2 or core_cover <= 1):
            ok = False
        return {
            "sufficient": ok,
            "missing": [] if ok else ["证据相关性偏低或未对准核心诉求"],
            "reason": f"启发式 score={score:.4f} core_cover={core_cover}",
            "used_llm": False,
            "force_web": (not ok) and needs_howto,
        }

    try:
        from src.llm.deepseek import chat_json

        evidence = "\n".join(
            f"[{i}] {(h.get('heading_path') or '')} {(h.get('text') or '')[:280]}"
            for i, h in enumerate(hits[:5], 1)
        )
        obj = chat_json(
            [
                {
                    "role": "system",
                    "content": (
                        "判断知识库片段能否完整、直接回答用户问题的「核心诉求」。仅输出 JSON："
                        '{"sufficient":true/false,"missing":["缺失点"],"reason":"..."}。\n'
                        "判定标准：先提炼用户真正要问的结论/步骤/参数/对比点；"
                        "证据必须直接覆盖该核心点才算 sufficient=true；"
                        "若证据只提供旁支、相关但不对题的信息（答非所问），或关键步骤/参数缺失，"
                        "则 sufficient=false。"
                    ),
                },
                {
                    "role": "user",
                    "content": f"问题：{query}\n\n证据：\n{evidence}",
                },
            ],
            temperature=0.0,
            max_tokens=200,
        )
        sufficient = bool(obj.get("sufficient"))
        return {
            "sufficient": sufficient,
            "missing": list(obj.get("missing") or []),
            "reason": str(obj.get("reason") or ""),
            "used_llm": True,
            "force_web": (not sufficient) and needs_howto,
        }
    except Exception as exc:  # noqa: BLE001
        print(f"[ReAct] 充足度判断失败: {exc}")
        return {
            "sufficient": False if needs_howto else len(hits) >= 2,
            "missing": ["充足度判断失败"] if needs_howto else [],
            "reason": f"判断失败降级: {exc}",
            "used_llm": False,
            "force_web": needs_howto,
        }


def iter_react_stream(
    *,
    tools: Any,
    query: str,
    user_id: str,
    session_id: str | None,
    top_k: int = 5,
    history_text: str = "",
    trace_id: str = "",
    step_base: int = 3,
    cache_key_query: str | None = None,
    intent_payload: dict[str, Any] | None = None,
    stage_ms: dict[str, float] | None = None,
    persist: bool = True,
    stream_answer: bool = True,
) -> Iterator[dict[str, Any]]:
    """完整 ReAct 流式事件，最后 yield final。"""
    t0 = time.perf_counter()
    stage_ms = stage_ms if stage_ms is not None else {}
    steps_acc: list[dict[str, Any]] = []
    max_iters = max(1, int(config.REACT_MAX_ITERS))
    react_iters = 0
    bing_used = False
    bing_skipped = False
    all_hits: list[dict[str, Any]] = []
    debug: dict[str, Any] = {}
    strategy: dict[str, Any] = {}

    def emit_step(index: int, title: str, items: list[dict[str, str]]):
        steps_acc.append({"title": title, "items": list(items)})
        yield thinking_step(index, title, [])
        for it in items:
            yield thinking_item(index, it.get("label") or "", it.get("text") or "")
            time.sleep(0.05)

    # ---- Reason ----
    t_reason = time.perf_counter()
    strategy = reason_retrieval_strategy(query, history_text=history_text)
    stage_ms["reason"] = round((time.perf_counter() - t_reason) * 1000, 1)
    search_q = strategy.get("search_query") or query
    yield from emit_step(
        step_base,
        "Reason：检索策略规划",
        [
            {
                "label": "主查询",
                "text": search_q,
            },
            {
                "label": "关键词",
                "text": " · ".join(strategy.get("keywords") or [query]),
            },
            {
                "label": "多路/HyDE",
                "text": (
                    f"多路={'是' if strategy.get('need_multi') else '否'} · "
                    f"HyDE建议={'开' if strategy.get('hyde') else '关'}"
                    + ("（LLM）" if strategy.get("used_llm") else "（规则）")
                ),
            },
        ],
    )

    # ---- Act RAG (+ optional Bing) 受 max_iters 约束 ----
    for it in range(max_iters):
        react_iters = it + 1
        t_act = time.perf_counter()
        try:
            result = tools.kb.search_with_debug(
                search_q, top_k=top_k, history_text=history_text
            )
        except Exception as exc:  # noqa: BLE001
            yield evt(
                "final",
                ok=False,
                answer=f"检索失败：{exc}",
                hits=[],
                retrieval={},
                cache_hit=False,
                pipeline_mode="react",
                trace_id=trace_id,
                intent=intent_payload or {},
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
                debug={
                    "react_iters": react_iters,
                    "bing_used": bing_used,
                    "stage_ms": stage_ms,
                },
            )
            return

        hits = result.get("hits") or []
        debug = result.get("debug") or {}
        debug["react_strategy"] = strategy
        stage_ms[f"rag_iter_{react_iters}"] = round(
            (time.perf_counter() - t_act) * 1000, 1
        )
        all_hits = list(hits)

        yield evt(
            "retrieval_meta",
            rewrite=debug.get("rewrite") or search_q,
            expansions=debug.get("expansions") or [],
            recall_lists=debug.get("recall_lists"),
            candidate_count=debug.get("candidate_count"),
            hyde_used=bool(debug.get("hyde_used")),
            hyde_reason=debug.get("hyde_reason") or "",
            rerank_backend=debug.get("rerank_backend") or "",
            react_iter=react_iters,
        )

        yield from emit_step(
            step_base + 1,
            f"Act：RAG 多路检索（第 {react_iters} 轮）",
            [
                {
                    "label": "通路",
                    "text": (
                        f"召回 {debug.get('recall_lists', 0)} 路 · "
                        f"候选 {debug.get('candidate_count', 0)} · "
                        f"重排 {debug.get('rerank_backend') or '-'} · "
                        f"证据 {len(hits)} 条"
                    ),
                },
                {
                    "label": "Query 重写",
                    "text": str(debug.get("rewrite") or search_q),
                },
            ],
        )

        t_suf = time.perf_counter()
        suf = judge_sufficiency(query, hits)
        stage_ms[f"sufficiency_{react_iters}"] = round(
            (time.perf_counter() - t_suf) * 1000, 1
        )
        debug["sufficiency"] = suf

        yield from emit_step(
            step_base + 2,
            "Reason：知识充足度判断",
            [
                {
                    "label": "结论",
                    "text": (
                        "知识库信息足够"
                        if suf.get("sufficient")
                        else (
                            "知识库未覆盖目标设备，改用外搜作答"
                            if suf.get("drop_kb") or suf.get("product_mismatch")
                            else "知识库内容不足，需外部搜索补充"
                        )
                    ),
                },
                {
                    "label": "说明",
                    "text": suf.get("reason")
                    or ("缺失: " + "、".join(suf.get("missing") or [])),
                },
            ],
        )

        if suf.get("sufficient"):
            break

        # 不足（或 force_web）：百度/千帆外搜补证（每链路最多一次）
        if not bing_used:
            t_bing = time.perf_counter()
            web_kws = list(strategy.get("web_keywords") or strategy.get("keywords") or [])
            drop_kb = bool(suf.get("drop_kb") or suf.get("product_mismatch"))
            targets = query_target_devices(query)

            if drop_kb or targets:
                # 按目标设备搜索，禁止塞入办公本锚点词
                for t in targets:
                    for extra in (f"讯飞{t}", f"{t} 介绍", f"{t} 功能 规格"):
                        if extra not in web_kws:
                            web_kws.append(extra)
            elif any(k in query for k in ("配对", "连接", "绑定")):
                for extra in (
                    "讯飞智能办公本 电磁笔 配对",
                    "讯飞办公本 手写笔 连接 使用",
                    "讯飞星火办公本 电磁笔 是否需要配对",
                ):
                    if extra not in web_kws:
                        web_kws.append(extra)

            search_queries = build_officebook_search_queries(query, web_kws)
            bing_res = search_bing(search_queries, relevance_query=query)
            stage_ms["bing"] = round((time.perf_counter() - t_bing) * 1000, 1)
            bing_used = not bing_res.get("skipped")
            bing_skipped = bool(bing_res.get("skipped") or bing_res.get("bing_skipped"))
            debug["bing"] = bing_res.get("debug") or {}
            debug["bing_skipped"] = bing_skipped
            debug["web_search_queries"] = search_queries
            debug["force_web"] = bool(suf.get("force_web"))
            debug["drop_kb"] = drop_kb
            debug["product_mismatch"] = bool(suf.get("product_mismatch"))
            bing_hits = bing_res.get("hits") or []
            # 产品错配：丢弃跑题知识库命中，仅用外搜作答
            kb_keep = [] if drop_kb else list(hits)
            all_hits = merge_evidence(kb_keep, bing_hits)
            if drop_kb:
                all_hits = filter_hits_for_query(query, all_hits, drop_kb=True)
            yield from emit_step(
                step_base + 3,
                "Act：百度搜索补证",
                [
                    {
                        "label": "搜索词",
                        "text": " · ".join(search_queries) or query,
                    },
                    {
                        "label": "策略",
                        "text": (
                            "已丢弃跑题知识库命中，仅依据外搜结果作答"
                            if drop_kb
                            else "知识库 + 外搜合并"
                        ),
                    },
                    {
                        "label": "状态",
                        "text": (
                            f"已合并 {len(bing_hits)} 条高相关网页摘要"
                            f"（已过滤跑题结果 {(bing_res.get('debug') or {}).get('filtered_offtopic', 0)} 条）"
                            if bing_hits
                            else (
                                f"已跳过：{(bing_res.get('debug') or {}).get('reason') or '无结果'}"
                                if bing_skipped
                                else (
                                    f"无高相关结果：{(bing_res.get('debug') or {}).get('reason') or '已过滤跑题内容'}，"
                                    + (
                                        "将如实说明材料不足"
                                        if drop_kb
                                        else "将主要依据知识库作答"
                                    )
                                )
                            )
                        ),
                    },
                ],
            )
            # Bing 后直接进入生成，不再强制第二轮 RAG
            break

        # 已 Bing 过仍不足：用关键词再检索一轮
        if strategy.get("keywords"):
            search_q = strategy["keywords"][min(it + 1, len(strategy["keywords"]) - 1)]
        else:
            break

    # ---- Generate ----
    t_gen = time.perf_counter()
    yield from emit_step(
        step_base + 4,
        "Generate：结构化约束生成",
        [
            {
                "label": "Prompt 约束",
                "text": (
                    "围绕核心诉求综合作答；事实标注 [证据N]/[搜索N]；"
                    "结论先行、主次分明；搜索内容写入正文并列出搜索来源"
                    if any(
                        (h.get("source_type") or "").lower() in ("bing", "baidu", "web")
                        for h in all_hits
                    )
                    else "围绕核心诉求；专业严谨；结论先行、主次分明；事实标注 [证据N]；禁止编造"
                ),
            },
            {
                "label": "证据池",
                "text": (
                    f"共 {len(all_hits)} 条 · "
                    f"知识库 {sum(1 for h in all_hits if (h.get('source_type') or 'kb').lower() not in ('bing','baidu','web'))} · "
                    f"搜索 {sum(1 for h in all_hits if (h.get('source_type') or '').lower() in ('bing','baidu','web'))}"
                ),
            },
        ],
    )

    reasoning_parts: list[str] = []
    answer_parts: list[str] = []
    answer_started = False
    reasoning_emitted = False

    for kind, piece in tools.iter_answer_events(
        query, all_hits, retrieval_debug=debug, history_text=history_text
    ):
        if kind == "reasoning":
            reasoning_parts.append(piece)
            continue
        if not reasoning_emitted and reasoning_parts:
            reason_text = "".join(reasoning_parts).strip()
            if reason_text:
                preview = reason_text[:320] + ("…" if len(reason_text) > 320 else "")
                yield thinking_item(step_base + 4, "模型思考", preview)
                if steps_acc:
                    steps_acc[-1]["items"].append(
                        {"label": "模型思考", "text": preview}
                    )
            reasoning_emitted = True
        if not answer_started:
            if stream_answer:
                yield evt("answer_start")
            answer_started = True
        answer_parts.append(piece)
        if stream_answer:
            yield evt("answer_delta", text=piece)

    if not reasoning_emitted and reasoning_parts:
        reason_text = "".join(reasoning_parts).strip()
        if reason_text:
            preview = reason_text[:320] + ("…" if len(reason_text) > 320 else "")
            yield thinking_item(step_base + 4, "模型思考", preview)
    if not answer_started and stream_answer:
        yield evt("answer_start")
    answer = "".join(answer_parts).strip()
    if reasoning_parts:
        debug["llm_reasoning_preview"] = "".join(reasoning_parts).strip()[:400]

    # ---- Hallucination ----
    hall = check_hallucination(answer, all_hits)
    if hall.get("need_regen"):
        # 一次二次生成：提示模型避免未证实数值
        regen_debug = dict(debug)
        regen_debug["hallucination_regen"] = True
        answer_parts2: list[str] = []
        for kind, piece in tools.iter_answer_events(
            query
            + "\n（系统：上次答案含证据未覆盖的数值，请删除无来源参数并仅依据证据重写）",
            all_hits,
            retrieval_debug=regen_debug,
            history_text=history_text,
        ):
            if kind == "answer" and piece:
                answer_parts2.append(piece)
        if answer_parts2:
            new_ans = "".join(answer_parts2).strip()
            if new_ans:
                # 流式追加说明
                if stream_answer:
                    extra = "\n\n（已根据证据二次校对）"
                    yield evt("answer_delta", text=extra)
                answer = new_ans
                hall = check_hallucination(answer, all_hits)

    if hall.get("patched_answer") and not hall.get("need_regen"):
        patch = hall["patched_answer"]
        if patch != answer:
            if stream_answer:
                extra = patch[len(answer) :] if patch.startswith(answer) else "\n" + patch
                if extra.strip() and hall.get("action") != "strip":
                    yield evt("answer_delta", text=extra)
                elif hall.get("action") == "strip":
                    # 删段后整体替换提示
                    yield evt("answer_delta", text="\n\n（已移除证据未覆盖的参数段落）")
            answer = patch

    yield thinking_item(
        step_base + 4,
        "幻觉校验",
        hall.get("note")
        or ("通过：关键参数可在证据中定位" if hall.get("ok", True) else "已处理风险"),
    )
    if steps_acc:
        steps_acc[-1]["items"].append(
            {
                "label": "幻觉校验",
                "text": hall.get("note")
                or ("通过" if hall.get("ok", True) else "风险已处理"),
            }
        )

    if stream_answer:
        yield evt("answer_done", text=answer)
    stage_ms["generate"] = round((time.perf_counter() - t_gen) * 1000, 1)

    # ---- Persist ----
    if persist:
        tools.memory.append_chat(user_id, "user", query, session_id=session_id)
        tools.memory.append_chat(
            user_id,
            "assistant",
            answer,
            meta={
                "hit_count": len(all_hits),
                "rewrite": debug.get("rewrite"),
                "pipeline_mode": "react",
                "bing_used": bing_used,
            },
            session_id=session_id,
        )
        tools.memory.touch(user_id, qa_count=1)

    debug["hallucination"] = {
        "ok": hall.get("ok", True),
        "risk_spans": hall.get("risk_spans") or [],
        "note": hall.get("note") or "",
        "action": hall.get("action") or "",
    }
    debug["bing_used"] = bing_used
    debug["bing_skipped"] = bing_skipped
    debug["react_iters"] = react_iters

    elapsed_ms = (time.perf_counter() - t0) * 1000
    thinking = {
        "summary": f"已思考（用时 {round(elapsed_ms/1000, 1)} 秒）",
        "elapsed_sec": round(elapsed_ms / 1000, 1),
        "steps": steps_acc,
        "cache_hit": False,
        "intent": (intent_payload or {}).get("intent") or "clear_qa",
        "pipeline_mode": "react",
    }
    yield evt(
        "thinking_status",
        status="done",
        summary=thinking["summary"],
        elapsed_sec=thinking["elapsed_sec"],
    )

    sources = []
    for i, h in enumerate(all_hits, 1):
        sources.append(
            {
                "index": i,
                "source_type": h.get("source_type") or "kb",
                "source": h.get("source") or h.get("url") or "",
                "heading_path": h.get("heading_path") or "",
            }
        )

    out = {
        "ok": True,
        "query": cache_key_query or query,
        "answer": answer,
        "raw_answer": answer,
        "hits": all_hits,
        "sources": sources,
        "retrieval": debug,
        "thinking": thinking,
        "evidence_markdown": tools._format_evidence(all_hits),
        "hallucination": debug["hallucination"],
        "cache_hit": False,
        "elapsed_ms": int(elapsed_ms),
        "intent": intent_payload or {},
        "pipeline_mode": "react",
        "trace_id": trace_id,
        "plan_thought": "ReAct：Reason→Act RAG→充足度→Bing→Generate",
        "debug": {
            "cache": False,
            "react_iters": react_iters,
            "bing_used": bing_used,
            "bing_skipped": bing_skipped,
            "clarify_rounds": 0,
            "stage_ms": stage_ms,
        },
        "debug_log": {
            "react_iters": react_iters,
            "bing_used": bing_used,
            "bing_skipped": bing_skipped,
            "strategy": strategy,
            "sufficiency": debug.get("sufficiency"),
        },
    }
    yield evt("final", **out)
