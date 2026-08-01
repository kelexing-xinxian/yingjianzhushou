"""OfficeBookAgent：全链路编排（网关 → 缓存 → 意图 → ReAct / Plan-and-Solve → 后置）。"""
from __future__ import annotations

import time
from typing import Any, Iterator

import config
from .actions import ActionToolkit
from .intent import classify_intent, route_intent
from .perception import perceive
from .planning import make_plan
from .plan_solve import iter_clarify_stream, prepare_fuzzy_plan, resume_from_clarify
from .preprocess import auth_check, check_rate_limit, clean_and_validate
from .profile import DEFAULT_PROFILE
from .query_cache import get_query_cache
from .react import iter_react_stream
from .reflection import iter_reflection_stream, schedule_async_learning
from .stream_events import evt, thinking_item, thinking_step
from .thinking import build_thinking
from .trace import new_trace_id


def _merge_thinking_steps(
    gateway_steps: list[dict[str, Any]] | None,
    payload_steps: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """合并网关前置步骤与业务链（ReAct/Clarify）步骤，避免 final 覆盖丢失中间链路。"""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for src in (gateway_steps or [], payload_steps or []):
        for step in src:
            if not isinstance(step, dict):
                continue
            title = str(step.get("title") or "").strip()
            key = title or str(len(out))
            if key in seen:
                # 同名保留 items 更完整者
                for i, existing in enumerate(out):
                    if str(existing.get("title") or "").strip() == title:
                        cur_n = len(existing.get("items") or [])
                        neu_n = len(step.get("items") or [])
                        if neu_n > cur_n:
                            out[i] = dict(step)
                        break
                continue
            seen.add(key)
            out.append(dict(step))
    return out


class OfficeBookAgent:
    def __init__(self) -> None:
        self.profile = DEFAULT_PROFILE
        self.tools = ActionToolkit()
        self.cache = get_query_cache()

    @property
    def name(self) -> str:
        return self.profile.name

    def _apply_reflection_and_finalize(
        self,
        data: dict[str, Any],
        *,
        query: str,
        user_id: str,
        session_id: str | None,
        steps_acc: list[dict[str, Any]],
        persist: bool = True,
        write_cache: bool = False,
        cache_key: str | None = None,
        step_index: int = 90,
    ) -> Iterator[dict[str, Any]]:
        """原始答案 → Reflection → 流式输出精加工答案 → final + 异步学习。"""
        payload = dict(data or {})
        raw = (payload.get("raw_answer") or payload.get("answer") or "").strip()
        mode = str(payload.get("pipeline_mode") or "react")
        hits = list(payload.get("hits") or [])
        evidence = str(payload.get("evidence_markdown") or "")

        # 先把业务链 steps（Reason/Act/Generate）并入网关 steps，再追加 Reflection
        payload_thinking = payload.get("thinking") if isinstance(payload.get("thinking"), dict) else {}
        merged_before_reflect = _merge_thinking_steps(
            steps_acc, list((payload_thinking or {}).get("steps") or [])
        )
        steps_acc[:] = merged_before_reflect

        reflect_meta: dict[str, Any] | None = None
        for event in iter_reflection_stream(
            query=query,
            raw_answer=raw,
            hits=hits,
            pipeline_mode=mode,
            evidence_markdown=evidence,
            step_index=step_index,
            stream_answer=True,
        ):
            name = event.get("event")
            edata = event.get("data") or {}
            if name == "reflection_done":
                reflect_meta = edata
                continue
            if name == "thinking_step":
                steps_acc.append(
                    {
                        "title": edata.get("title") or "Reflection",
                        "items": [],
                    }
                )
                yield event
                continue
            if name == "thinking_item":
                if steps_acc:
                    steps_acc[-1].setdefault("items", []).append(
                        {
                            "label": edata.get("label") or "",
                            "text": edata.get("text") or "",
                        }
                    )
                yield event
                continue
            yield event

        final_answer = (
            (reflect_meta or {}).get("final_answer") or raw or payload.get("answer") or ""
        ).strip()
        payload["raw_answer"] = raw
        payload["answer"] = final_answer
        payload["reflection"] = reflect_meta or {}
        thinking = payload.get("thinking")
        if isinstance(thinking, dict):
            thinking = dict(thinking)
            thinking["steps"] = list(steps_acc)
            thinking["reflection"] = {
                "action": (reflect_meta or {}).get("action"),
                "score": ((reflect_meta or {}).get("defect_report") or {}).get("score"),
                "has_defect": ((reflect_meta or {}).get("defect_report") or {}).get(
                    "has_defect"
                ),
            }
            payload["thinking"] = thinking
        else:
            payload["thinking"] = {
                "steps": list(steps_acc),
                "pipeline_mode": mode,
                "reflection": {
                    "action": (reflect_meta or {}).get("action"),
                    "score": ((reflect_meta or {}).get("defect_report") or {}).get("score"),
                    "has_defect": ((reflect_meta or {}).get("defect_report") or {}).get(
                        "has_defect"
                    ),
                },
            }

        dbg = dict(payload.get("debug") or {})
        dbg["reflection"] = {
            "action": (reflect_meta or {}).get("action"),
            "elapsed_ms": (reflect_meta or {}).get("elapsed_ms"),
            "has_defect": ((reflect_meta or {}).get("defect_report") or {}).get(
                "has_defect"
            ),
        }
        payload["debug"] = dbg

        if persist and final_answer:
            try:
                self.tools.memory.append_chat(
                    user_id, "user", query, session_id=session_id
                )
                self.tools.memory.append_chat(
                    user_id,
                    "assistant",
                    final_answer,
                    meta={
                        "pipeline_mode": mode,
                        "reflection_action": (reflect_meta or {}).get("action"),
                        "hit_count": len(hits),
                        "awaiting_clarify": bool(payload.get("awaiting_clarify")),
                        "cache_hit": bool(payload.get("cache_hit")),
                    },
                    session_id=session_id,
                )
                if mode == "react":
                    self.tools.memory.touch(user_id, qa_count=1)
            except Exception as exc:  # noqa: BLE001
                print(f"[Agent] Reflection 后写记忆失败：{exc}")

        if write_cache and payload.get("ok") and mode in ("react", "cache_hit"):
            key = (cache_key or query or "").strip()
            if key:
                # 缓存精加工后的答案
                try:
                    self.cache.set(user_id, key, payload)
                except Exception as exc:  # noqa: BLE001
                    print(f"[Agent] Reflection 后写缓存失败：{exc}")

        schedule_async_learning(
            {
                "trace_id": payload.get("trace_id"),
                "query": query,
                "pipeline_mode": mode,
                "raw_answer": raw,
                "final_answer": final_answer,
                "action": (reflect_meta or {}).get("action"),
                "defect_report": (reflect_meta or {}).get("defect_report"),
                "hit_count": len(hits),
                "evidence_excerpt": ((reflect_meta or {}).get("evidence_excerpt") or "")[
                    :1500
                ],
            }
        )
        yield evt("final", **payload)

    def _pipe_with_reflection(
        self,
        events: Iterator[dict[str, Any]],
        *,
        query: str,
        user_id: str,
        session_id: str | None,
        steps_acc: list[dict[str, Any]],
        persist: bool = True,
        write_cache: bool = False,
        cache_key: str | None = None,
        enrich_final: dict[str, Any] | None = None,
    ) -> Iterator[dict[str, Any]]:
        """转发上游事件；拦截 answer_*，在 final 处统一 Reflection。"""
        for event in events:
            name = event.get("event")
            if name in ("answer_start", "answer_delta", "answer_done"):
                continue
            if name == "final":
                data = dict(event.get("data") or {})
                if enrich_final:
                    for k, v in enrich_final.items():
                        if v is None:
                            continue
                        if k == "debug":
                            data["debug"] = {
                                **(data.get("debug") or {}),
                                **(v or {}),
                            }
                        else:
                            data[k] = v
                # 澄清挂起态：跳过 Reflection，避免把版本选项改写成功能方向问答
                if data.get("awaiting_clarify"):
                    answer = (data.get("answer") or data.get("raw_answer") or "").strip()
                    if persist and answer:
                        try:
                            self.tools.memory.append_chat(
                                user_id, "user", query, session_id=session_id
                            )
                            self.tools.memory.append_chat(
                                user_id,
                                "assistant",
                                answer,
                                meta={
                                    "pipeline_mode": data.get("pipeline_mode")
                                    or "plan_clarify",
                                    "awaiting_clarify": True,
                                    "clarify_mode": (data.get("debug") or {}).get(
                                        "clarify_mode"
                                    ),
                                },
                                session_id=session_id,
                            )
                        except Exception as exc:  # noqa: BLE001
                            print(f"[Agent] 澄清态写记忆失败：{exc}")
                    thinking = data.get("thinking")
                    if not isinstance(thinking, dict):
                        thinking = {}
                    thinking = dict(thinking)
                    thinking["steps"] = list(steps_acc) + list(
                        (thinking.get("steps") or [])
                    )
                    data["thinking"] = thinking
                    data["raw_answer"] = answer
                    data["answer"] = answer
                    yield evt("answer_start")
                    chunk = 12
                    for i in range(0, len(answer), chunk):
                        yield evt("answer_delta", text=answer[i : i + chunk])
                    yield evt("answer_done", text=answer)
                    yield evt("final", **data)
                    return
                yield from self._apply_reflection_and_finalize(
                    data,
                    query=query,
                    user_id=user_id,
                    session_id=session_id,
                    steps_acc=steps_acc,
                    persist=persist,
                    write_cache=write_cache,
                    cache_key=cache_key,
                )
                return
            yield event

    def initialize(self, user_id: str = "web_user") -> dict[str, Any]:
        perception = perceive(user_id=user_id, explicit_intent="init")
        plan = make_plan(perception)
        return self._execute(plan)

    def load_documents(
        self, user_id: str, files: list[str], meta: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        perception = perceive(user_id=user_id, files=files, explicit_intent="build_kb")
        plan = make_plan(perception)
        if plan.steps and meta:
            plan.steps[0].args["meta"] = meta
        return self._execute(plan)

    def ask(
        self,
        user_id: str,
        query: str,
        top_k: int = 5,
        *,
        token: str | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        """同步问答：聚合 ask_stream 最终事件。"""
        final: dict[str, Any] = {}
        for event in self.ask_stream(
            user_id, query, top_k=top_k, token=token, session_id=session_id
        ):
            if event.get("event") == "final":
                final = event.get("data") or {}
        return final or {"ok": False, "answer": "无结果", "hits": [], "thinking": {}}

    def ask_stream(
        self,
        user_id: str,
        query: str,
        top_k: int = 5,
        *,
        token: str | None = None,
        session_id: str | None = None,
    ) -> Iterator[dict[str, Any]]:
        """
        流式问答事件：
          thinking_status / thinking_step / thinking_item / retrieval_meta
          clarify_options / answer_* / final
        """
        t0 = time.perf_counter()
        trace_id = new_trace_id()
        uid = (user_id or "web_user").strip() or "web_user"
        sid = (session_id or "").strip() or None
        steps_acc: list[dict[str, Any]] = []
        stage_ms: dict[str, float] = {}
        debug_base: dict[str, Any] = {
            "trace_id": trace_id,
            "cache": False,
            "rate_limit": "",
            "react_iters": 0,
            "bing_used": False,
            "clarify_rounds": 0,
            "stage_ms": stage_ms,
        }

        def elapsed() -> float:
            return time.perf_counter() - t0

        def push_status(phase: str, detail: str = "") -> dict[str, Any]:
            return evt(
                "thinking_status",
                status="thinking",
                phase=phase,
                detail=detail,
                elapsed_sec=round(elapsed(), 1),
                summary=f"思考中…（{round(elapsed(), 1)} 秒）",
                trace_id=trace_id,
            )

        def emit_step(index: int, title: str, items: list[dict[str, str]]):
            steps_acc.append({"title": title, "items": list(items)})
            yield thinking_step(index, title, [])
            for it in items:
                yield thinking_item(index, it.get("label") or "", it.get("text") or "")
                time.sleep(0.06)
            time.sleep(0.08)

        yield push_status("start", "接入 Agent 网关")
        yield evt(
            "thinking_open",
            summary="思考中…",
            elapsed_sec=0,
            trace_id=trace_id,
        )

        # ---------- 鉴权（优先于限流）----------
        t_auth = time.perf_counter()
        auth = auth_check(uid, token)
        stage_ms["auth"] = round((time.perf_counter() - t_auth) * 1000, 1)
        if not auth.get("ok"):
            msg = auth.get("reason") or "未授权访问。"
            yield from emit_step(
                1,
                "分析用户的请求",
                [
                    {"label": "鉴权", "text": msg},
                    {"label": "TraceID", "text": trace_id},
                ],
            )
            yield from self._stream_early_final(
                query,
                msg,
                t0,
                steps_acc,
                intent={"intent": "blocked", "confidence": 1.0, "reason": "auth"},
                trace_id=trace_id,
                pipeline_mode="blocked",
                debug={**debug_base, "auth_mode": auth.get("auth_mode")},
            )
            return

        uid = (auth.get("user_id") or uid).strip() or uid

        # ---------- 限流 ----------
        t_rl = time.perf_counter()
        ok_rl, rl_msg, rl_backend = check_rate_limit(uid)
        stage_ms["rate_limit"] = round((time.perf_counter() - t_rl) * 1000, 1)
        debug_base["rate_limit"] = rl_backend
        if not ok_rl:
            yield from emit_step(
                1,
                "分析用户的请求",
                [
                    {"label": "限流拦截", "text": rl_msg},
                    {"label": "TraceID", "text": trace_id},
                ],
            )
            yield from self._stream_early_final(
                query,
                rl_msg,
                t0,
                steps_acc,
                intent={"intent": "blocked", "confidence": 1.0, "reason": "rate_limit"},
                trace_id=trace_id,
                pipeline_mode="blocked",
                debug=debug_base,
            )
            return

        # ---------- 输入清洗 ----------
        cleaned = clean_and_validate(query)
        if not cleaned.ok:
            yield from emit_step(
                1,
                "分析用户的请求",
                [
                    {"label": "原始问题", "text": query},
                    {"label": "校验结果", "text": cleaned.reason},
                    {"label": "TraceID", "text": trace_id},
                ],
            )
            yield from self._stream_early_final(
                query,
                cleaned.reason,
                t0,
                steps_acc,
                intent={"intent": "blocked", "confidence": 1.0, "reason": cleaned.reason},
                cleaned_text=cleaned.cleaned,
                trace_id=trace_id,
                pipeline_mode="blocked",
                debug=debug_base,
            )
            return

        norm_q = cleaned.cleaned
        history_rounds = self.tools.memory.window_rounds(uid, session_id=sid)

        yield from emit_step(
            1,
            "分析用户的请求",
            [
                {"label": "原始问题", "text": query},
                {
                    "label": "标准化清洗",
                    "text": norm_q if norm_q != query else "无需额外清洗，保留原语义",
                },
                {
                    "label": "会话上下文",
                    "text": (
                        f"本会话滑动窗口已加载最近 {history_rounds} 轮对话"
                        if history_rounds
                        else "本会话暂无历史对话，按单轮问答处理"
                    ),
                },
                {"label": "TraceID", "text": trace_id},
                {
                    "label": "鉴权",
                    "text": f"mode={auth.get('auth_mode')} role={auth.get('role')}",
                },
            ],
        )
        yield push_status("analyze", "已完成请求分析")

        # ---------- 澄清挂起态续问（跳过缓存 / 首轮意图）----------
        clarify_state = self.tools.memory.get_clarify_state(uid, session_id=sid)
        if clarify_state:
            history = self.tools.memory.get_chat(uid, session_id=sid)
            history_text = self.tools.memory.format_history_for_prompt(
                uid, session_id=sid
            )
            resume = resume_from_clarify(
                user_text=norm_q,
                user_id=uid,
                session_id=sid,
                memory=self.tools.memory,
                history=history,
            )
            if resume.get("action") == "continue_clarify":
                debug_base["clarify_rounds"] = resume.get("clarify_round") or 1
                yield from emit_step(
                    2,
                    "澄清续轮",
                    [
                        {
                            "label": "选择",
                            "text": str(resume.get("selected") or norm_q),
                        },
                        {
                            "label": "判断",
                            "text": "需求仍模糊，继续 Plan-and-Solve",
                        },
                    ],
                )
                for event in self._pipe_with_reflection(
                    iter_clarify_stream(
                        query=str(resume.get("original_query") or norm_q),
                        user_id=uid,
                        session_id=sid,
                        memory=self.tools.memory,
                        history_text=history_text,
                        clarify_round=int(resume.get("clarify_round") or 2),
                        trace_id=trace_id,
                        step_base=3,
                        persist=False,
                        stream_answer=False,
                    ),
                    query=str(resume.get("original_query") or norm_q),
                    user_id=uid,
                    session_id=sid,
                    steps_acc=steps_acc,
                    persist=True,
                    write_cache=False,
                    enrich_final={
                        "auth_role": auth.get("role"),
                        "intent": resume.get("intent"),
                        "debug": debug_base,
                    },
                ):
                    yield event
                return

            if resume.get("action") == "goto_react":
                precise = str(resume.get("precise_query") or norm_q)
                debug_base["clarify_rounds"] = resume.get("clarify_round") or 1
                yield from emit_step(
                    2,
                    "澄清收敛",
                    [
                        {
                            "label": "用户选择",
                            "text": str(resume.get("selected") or ""),
                        },
                        {
                            "label": "精准 Query",
                            "text": precise,
                        },
                        {
                            "label": "策略",
                            "text": "跳转完整 ReAct 链路",
                        },
                    ],
                )
                for event in self._pipe_with_reflection(
                    iter_react_stream(
                        tools=self.tools,
                        query=precise,
                        user_id=uid,
                        session_id=sid,
                        top_k=top_k,
                        history_text=history_text,
                        trace_id=trace_id,
                        step_base=3,
                        cache_key_query=precise,
                        intent_payload=resume.get("intent")
                        or {"intent": "clear_qa", "confidence": 0.8, "reason": "clarify"},
                        stage_ms=stage_ms,
                        persist=False,
                        stream_answer=False,
                    ),
                    query=precise,
                    user_id=uid,
                    session_id=sid,
                    steps_acc=steps_acc,
                    persist=True,
                    write_cache=True,
                    cache_key=precise,
                    enrich_final={
                        "auth_role": auth.get("role"),
                        "debug": debug_base,
                    },
                ):
                    yield event
                return

        # ---------- 缓存命中 ----------
        t_cache = time.perf_counter()
        cached = self.cache.get(uid, norm_q)
        stage_ms["cache_lookup"] = round((time.perf_counter() - t_cache) * 1000, 1)
        if cached:
            debug_base["cache"] = True
            yield from emit_step(
                2,
                "确定意图与隐含需求",
                [
                    {"label": "缓存匹配", "text": "命中历史结构化答案，跳过 RAG/LLM"},
                    {"label": "策略", "text": "复用缓存原文 → Reflection 精加工后输出"},
                ],
            )
            answer = cached.get("answer") or ""
            thinking = build_thinking(
                query=query,
                cleaned=norm_q,
                intent={"intent": "qa", "confidence": 1.0, "reason": "缓存命中"},
                cache_hit=True,
                history_turns=history_rounds,
                retrieval=cached.get("retrieval") or {},
                hallucination={},
                elapsed_ms=elapsed() * 1000,
                plan_thought="缓存命中，跳过 Agent/RAG/LLM，经 Reflection 输出",
            )
            thinking["steps"] = steps_acc or thinking.get("steps")
            thinking["pipeline_mode"] = "cache_hit"
            yield evt(
                "thinking_status",
                status="done",
                summary=thinking.get("summary")
                or f"已思考（用时 {round(elapsed(), 1)} 秒）",
                elapsed_sec=round(elapsed(), 1),
            )
            out = dict(cached)
            out.update(
                {
                    "ok": True,
                    "cache_hit": True,
                    "thinking": thinking,
                    "elapsed_ms": int(elapsed() * 1000),
                    "answer": answer,
                    "raw_answer": answer,
                    "pipeline_mode": "cache_hit",
                    "trace_id": trace_id,
                    "auth_role": auth.get("role"),
                    "debug": {
                        **debug_base,
                        "cache_backend": cached.get("_cache_backend"),
                    },
                }
            )
            yield from self._apply_reflection_and_finalize(
                out,
                query=norm_q,
                user_id=uid,
                session_id=sid,
                steps_acc=steps_acc,
                persist=True,
                write_cache=False,
            )
            return

        history = self.tools.memory.get_chat(uid, session_id=sid)
        history_text = self.tools.memory.format_history_for_prompt(uid, session_id=sid)

        # ---------- 意图识别 ----------
        yield push_status("intent", "正在识别意图…")
        t_intent = time.perf_counter()
        intent_res = classify_intent(norm_q, history)
        stage_ms["intent"] = round((time.perf_counter() - t_intent) * 1000, 1)
        intent_payload = {
            "intent": intent_res.intent,
            "confidence": intent_res.confidence,
            "reason": intent_res.reason,
            "used_llm": intent_res.used_llm,
        }
        routed = route_intent(intent_res)

        conf_s = f"{intent_res.confidence:.2f}"
        route_label = {
            "chat": "闲聊短路",
            "clear_qa": "清晰业务 → ReAct",
            "fuzzy_qa": "模糊业务 → Plan-and-Solve",
            "out_of_scope": "非讯飞硬件 → 委婉拒答",
        }.get(routed, routed)
        yield from emit_step(
            2,
            "确定意图与隐含需求",
            [
                {
                    "label": "意图分类",
                    "text": f"{intent_res.intent}（置信度 {conf_s}）· {intent_res.reason}",
                },
                {"label": "路由", "text": route_label},
            ],
        )

        # ---------- 分支：非讯飞硬件 → 委婉拒答 ----------
        if routed == "out_of_scope":
            from .product_scope import analyze_product_scope, polite_refuse_non_iflytek

            scope = analyze_product_scope(norm_q)
            answer = polite_refuse_non_iflytek(norm_q, scope)
            yield from emit_step(
                3,
                "起草答复并自我检查",
                [
                    {
                        "label": "输出策略",
                        "text": "检测到非讯飞硬件/竞品，委婉拒答并引导讯飞产品",
                    },
                    {
                        "label": "产品域",
                        "text": str(scope.get("reason") or "out_of_scope"),
                    },
                ],
            )
            thinking = {
                "summary": f"已思考（用时 {round(elapsed(), 1)} 秒）",
                "elapsed_sec": round(elapsed(), 1),
                "steps": steps_acc,
                "cache_hit": False,
                "intent": "out_of_scope",
                "pipeline_mode": "out_of_scope",
            }
            yield evt(
                "thinking_status",
                status="done",
                summary=thinking["summary"],
                elapsed_sec=thinking["elapsed_sec"],
            )
            yield from self._apply_reflection_and_finalize(
                {
                    "ok": True,
                    "answer": answer,
                    "raw_answer": answer,
                    "hits": [],
                    "sources": [],
                    "retrieval": {"answer_model": "scope-refuse", "recall_lists": 0},
                    "thinking": thinking,
                    "cache_hit": False,
                    "elapsed_ms": int(elapsed() * 1000),
                    "intent": intent_payload,
                    "auth_role": auth.get("role"),
                    "pipeline_mode": "out_of_scope",
                    "trace_id": trace_id,
                    "debug": {
                        **debug_base,
                        "stage_ms": stage_ms,
                        "product_scope": scope,
                    },
                },
                query=norm_q,
                user_id=uid,
                session_id=sid,
                steps_acc=steps_acc,
                persist=True,
                write_cache=False,
            )
            return

        # ---------- 分支：闲聊 ----------
        if routed == "chat":
            chat_res = self.tools.chat_reply(uid, norm_q, session_id=sid, persist=False)
            answer = chat_res.get("answer") or ""
            yield from emit_step(
                3,
                "起草答复并自我检查",
                [
                    {
                        "label": "输出策略",
                        "text": "跳过向量检索，预设话术 → Reflection 专业化润色",
                    },
                    {"label": "自检", "text": "不涉及参数/步骤，无幻觉风险"},
                ],
            )
            thinking = {
                "summary": f"已思考（用时 {round(elapsed(), 1)} 秒）",
                "elapsed_sec": round(elapsed(), 1),
                "steps": steps_acc,
                "cache_hit": False,
                "intent": "chat",
                "pipeline_mode": "chat",
            }
            yield evt(
                "thinking_status",
                status="done",
                summary=thinking["summary"],
                elapsed_sec=thinking["elapsed_sec"],
            )
            yield from self._apply_reflection_and_finalize(
                {
                    "ok": True,
                    "answer": answer,
                    "raw_answer": answer,
                    "hits": [],
                    "sources": [],
                    "retrieval": chat_res.get("retrieval") or {},
                    "thinking": thinking,
                    "cache_hit": False,
                    "elapsed_ms": int(elapsed() * 1000),
                    "intent": intent_payload,
                    "auth_role": auth.get("role"),
                    "pipeline_mode": "chat",
                    "trace_id": trace_id,
                    "debug": {**debug_base, "stage_ms": stage_ms},
                },
                query=norm_q,
                user_id=uid,
                session_id=sid,
                steps_acc=steps_acc,
                persist=True,
                write_cache=False,
            )
            return

        # ---------- 分支：模糊 → Plan-and-Solve（版本优先）----------
        if routed == "fuzzy_qa":
            debug_base["clarify_rounds"] = 1
            plan = prepare_fuzzy_plan(norm_q, history_text=history_text)

            # 单版本已锁定：改写 Query 后直达 ReAct（跳过多轮功能澄清）
            if plan.get("action") == "direct_react":
                precise = str(plan.get("precise_query") or norm_q)
                yield from emit_step(
                    3,
                    "Plan：版本发现（单版本直达）",
                    [
                        {
                            "label": "多维重写",
                            "text": " · ".join(plan.get("rewrites") or [])
                            or "宽泛介绍 → 带版本功能介绍",
                        },
                        {
                            "label": "版本锁定",
                            "text": str(plan.get("selected_version") or ""),
                        },
                        {
                            "label": "改写 Query",
                            "text": precise,
                        },
                        {
                            "label": "策略",
                            "text": f"source={plan.get('source')} → 跳转 ReAct",
                        },
                    ],
                )
                for event in self._pipe_with_reflection(
                    iter_react_stream(
                        tools=self.tools,
                        query=precise,
                        user_id=uid,
                        session_id=sid,
                        top_k=top_k,
                        history_text=history_text,
                        trace_id=trace_id,
                        step_base=4,
                        cache_key_query=precise,
                        intent_payload={
                            **intent_payload,
                            "intent": "clear_qa",
                            "reason": (
                                f"单版本锁定「{plan.get('selected_version')}」后改写，"
                                "置信度满足进 ReAct"
                            ),
                            "confidence": max(
                                float(intent_payload.get("confidence") or 0.8), 0.85
                            ),
                        },
                        stage_ms=stage_ms,
                        persist=False,
                        stream_answer=False,
                    ),
                    query=precise,
                    user_id=uid,
                    session_id=sid,
                    steps_acc=steps_acc,
                    persist=True,
                    write_cache=True,
                    cache_key=precise,
                    enrich_final={
                        "auth_role": auth.get("role"),
                        "intent": intent_payload,
                        "debug": {
                            **debug_base,
                            "clarify_mode": "version_select",
                            "version_source": plan.get("source"),
                            "selected_version": plan.get("selected_version"),
                        },
                    },
                ):
                    yield event
                return

            for event in self._pipe_with_reflection(
                iter_clarify_stream(
                    query=norm_q,
                    user_id=uid,
                    session_id=sid,
                    memory=self.tools.memory,
                    history_text=history_text,
                    clarify_round=1,
                    trace_id=trace_id,
                    step_base=3,
                    persist=False,
                    stream_answer=False,
                    plan=plan,
                ),
                query=norm_q,
                user_id=uid,
                session_id=sid,
                steps_acc=steps_acc,
                persist=True,
                write_cache=False,
                enrich_final={
                    "auth_role": auth.get("role"),
                    "intent": intent_payload,
                    "debug": {
                        **debug_base,
                        "clarify_mode": plan.get("clarify_mode"),
                        "version_source": plan.get("source"),
                    },
                },
            ):
                yield event
            return

        # ---------- 分支：清晰 → ReAct ----------
        yield push_status("retrieve", "进入 ReAct：Reason → Act RAG…")
        for event in self._pipe_with_reflection(
            iter_react_stream(
                tools=self.tools,
                query=norm_q,
                user_id=uid,
                session_id=sid,
                top_k=top_k,
                history_text=history_text,
                trace_id=trace_id,
                step_base=3,
                cache_key_query=norm_q,
                intent_payload=intent_payload,
                stage_ms=stage_ms,
                persist=False,
                stream_answer=False,
            ),
            query=norm_q,
            user_id=uid,
            session_id=sid,
            steps_acc=steps_acc,
            persist=True,
            write_cache=True,
            cache_key=norm_q,
            enrich_final={
                "auth_role": auth.get("role"),
                "debug": debug_base,
            },
        ):
            yield event

    def _stream_early_final(
        self,
        query: str,
        message: str,
        t0: float,
        steps_acc: list[dict[str, Any]],
        *,
        intent: dict[str, Any] | None = None,
        cleaned_text: str = "",
        trace_id: str = "",
        pipeline_mode: str = "blocked",
        debug: dict[str, Any] | None = None,
        user_id: str = "web_user",
        session_id: str | None = None,
    ) -> Iterator[dict[str, Any]]:
        elapsed_ms = (time.perf_counter() - t0) * 1000
        thinking = {
            "summary": f"已思考（用时 {round(elapsed_ms / 1000, 1)} 秒）",
            "elapsed_sec": round(elapsed_ms / 1000, 1),
            "steps": steps_acc,
            "cache_hit": False,
            "intent": (intent or {}).get("intent") or "blocked",
            "pipeline_mode": pipeline_mode,
        }
        yield evt(
            "thinking_status",
            status="done",
            summary=thinking["summary"],
            elapsed_sec=thinking["elapsed_sec"],
        )
        yield from self._apply_reflection_and_finalize(
            {
                "ok": False,
                "answer": message,
                "raw_answer": message,
                "hits": [],
                "sources": [],
                "retrieval": {},
                "thinking": thinking,
                "cache_hit": False,
                "elapsed_ms": int(elapsed_ms),
                "intent": intent or {},
                "query": cleaned_text or query,
                "pipeline_mode": pipeline_mode,
                "trace_id": trace_id,
                "debug": debug or {},
            },
            query=cleaned_text or query,
            user_id=user_id,
            session_id=session_id,
            steps_acc=steps_acc,
            persist=False,
            write_cache=False,
        )

    def save_note(self, user_id: str, content: str) -> dict[str, Any]:
        perception = perceive(user_id=user_id, query=content, explicit_intent="note")
        plan = make_plan(perception)
        return self._execute(plan)

    def stats(self, user_id: str) -> dict[str, Any]:
        perception = perceive(user_id=user_id, explicit_intent="stats")
        plan = make_plan(perception)
        return self._execute(plan)

    def list_notes(self, user_id: str) -> dict[str, Any]:
        return self.tools.list_notes(user_id)

    def _execute(self, plan) -> dict[str, Any]:
        if not plan.steps:
            return {
                "ok": False,
                "message": f"无法执行：{plan.thought or '未知意图'}",
                "answer": plan.thought or "无法识别意图",
            }

        outputs: list[dict[str, Any]] = []
        last: dict[str, Any] = {}
        for step in plan.steps:
            fn = getattr(self.tools, step.tool, None)
            if fn is None:
                return {
                    "ok": False,
                    "message": f"未知工具：{step.tool}",
                    "answer": f"未知工具：{step.tool}",
                }
            last = fn(**step.args)
            outputs.append({"tool": step.tool, "result": last})

        last = dict(last)
        last["plan_thought"] = plan.thought
        last["trace"] = outputs
        if "answer" not in last and last.get("message"):
            last["answer"] = last["message"]
        return last
