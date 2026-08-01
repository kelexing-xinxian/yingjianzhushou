"""Plan-and-Solve：版本优先澄清 → 收敛后改写 Query → ReAct。

设计要点（产品介绍类模糊问）：
1. 意图阶段只识别「品类 + 版本未指定」，不预判 KB。
2. 规划阶段做多维重写思考 + 版本发现（KB 多/单/无→外搜）。
3. 澄清选项为「机型/版本」，禁止多轮功能方向拆解。
4. 单版本自动改写后直达 ReAct；多版本/外搜三选一后同样改写进 ReAct。
"""
from __future__ import annotations

import time
from typing import Any, Iterator

import config
from .stream_events import evt, thinking_item, thinking_step


_DEFAULT_OPTIONS = [
    {"id": "opt1", "label": "讯飞星火办公本基础手写、笔记功能"},
    {"id": "opt2", "label": "办公本语音转写、实时翻译、会议记录功能"},
    {"id": "opt3", "label": "办公本配套连接、多设备协同、文件导出功能"},
]


def _fallback_options(query: str) -> list[dict[str, str]]:
    q = (query or "").strip() or "办公本"
    return [
        {"id": "opt1", "label": f"{q}：基础手写与笔记功能"},
        {"id": "opt2", "label": f"{q}：语音转写、实时翻译与会议记录"},
        {"id": "opt3", "label": f"{q}：多设备协同、连接与文件导出"},
    ]


def plan_feature_three_options(
    query: str, *, history_text: str = ""
) -> dict[str, Any]:
    """办公本主域宽泛问：功能方向三选一（非版本路径）。"""
    q = (query or "").strip()
    if not config.DEEPSEEK_API_KEY:
        opts = _fallback_options(q)
        return {
            "guide": "您的问题偏宽泛，请选择最贴近的一个方向，我再给出详细说明：",
            "options": opts,
            "rewrites": [o["label"] for o in opts],
            "used_llm": False,
            "clarify_mode": "feature_select",
        }

    try:
        from src.llm.deepseek import chat_json

        hist = f"历史对话：\n{history_text}\n\n" if history_text else ""
        obj = chat_json(
            [
                {
                    "role": "system",
                    "content": (
                        "你是讯飞智能办公本产品顾问。用户问题模糊时，拆解为恰好 3 个差异化细分方向。\n"
                        "优先覆盖：①手写/笔记 ②语音转写/翻译/会议 ③多设备协同/连接/导出。\n"
                        "仅输出 JSON："
                        '{"guide":"引导话术","options":[{"id":"opt1","label":"..."},'
                        '{"id":"opt2","label":"..."},{"id":"opt3","label":"..."}],'
                        '"rewrites":["...","...","..."]}'
                    ),
                },
                {"role": "user", "content": f"{hist}模糊问题：{q}"},
            ],
            temperature=0.2,
            max_tokens=400,
        )
        options = obj.get("options") or []
        cleaned: list[dict[str, str]] = []
        for i, o in enumerate(options[:3]):
            if isinstance(o, dict):
                label = str(o.get("label") or "").strip()
                oid = str(o.get("id") or f"opt{i+1}").strip()
            else:
                label = str(o).strip()
                oid = f"opt{i+1}"
            if label:
                cleaned.append({"id": oid, "label": label})
        while len(cleaned) < 3:
            cleaned.append(_DEFAULT_OPTIONS[len(cleaned)])
        guide = str(obj.get("guide") or "").strip() or (
            "您的问题偏宽泛，请选择最贴近的一个方向，我再给出详细说明："
        )
        rewrites = obj.get("rewrites") or [c["label"] for c in cleaned]
        return {
            "guide": guide,
            "options": cleaned[:3],
            "rewrites": list(rewrites)[:3],
            "used_llm": True,
            "clarify_mode": "feature_select",
        }
    except Exception as exc:  # noqa: BLE001
        print(f"[PlanSolve] 功能方向规划失败，使用默认选项: {exc}")
        opts = _fallback_options(q)
        return {
            "guide": "您的问题偏宽泛，请选择最贴近的一个方向，我再给出详细说明：",
            "options": opts,
            "rewrites": [o["label"] for o in opts],
            "used_llm": False,
            "clarify_mode": "feature_select",
            "error": str(exc),
        }


def prepare_fuzzy_plan(
    query: str, *, history_text: str = ""
) -> dict[str, Any]:
    """
    模糊问规划入口。

    返回 action:
      - version_clarify: 推送版本选项，等待用户选择
      - direct_react: 单版本已确定，改写后直达 ReAct
      - feature_clarify: 办公本主域功能方向澄清
    """
    q = (query or "").strip()

    try:
        from .product_scope import analyze_product_scope, is_broad_product_intro
        from .version_discover import (
            build_versioned_intro_query,
            discover_device_versions,
            multidimensional_rewrite_hints,
        )

        scope = analyze_product_scope(q)
        kind = scope.get("kind")
        devices = scope.get("devices") or []
        device = str(devices[0]) if devices else ""

        need_version = (
            kind == "iflytek_device"
            and device
            and is_broad_product_intro(q)
        )
        if need_version:
            discovery = discover_device_versions(device, q)
            source = discovery.get("source") or "none"
            versions = discovery.get("versions") or []
            rewrite_hints = multidimensional_rewrite_hints(device, q)
            discovery_rewrites = discovery.get("rewrites") or rewrite_hints

            # 单版本（KB 或外搜）：自动改写 → ReAct
            if source in ("kb_single", "web_single") and versions:
                ver_label = versions[0].get("label") or versions[0].get("version") or f"讯飞{device}"
                precise = build_versioned_intro_query(device, ver_label)
                guide = (
                    f"知识库/资料中确认到讯飞「{device}」主要为「{ver_label}」，"
                    f"将按该版本为您介绍功能与卖点。"
                    if source.startswith("kb")
                    else f"已锁定讯飞「{device}」版本「{ver_label}」，将据此介绍功能与卖点。"
                )
                return {
                    "action": "direct_react",
                    "precise_query": precise,
                    "device": device,
                    "selected_version": ver_label,
                    "guide": guide,
                    "rewrites": discovery_rewrites,
                    "discovery": discovery,
                    "clarify_mode": "version_select",
                    "source": source,
                }

            # 多版本或外搜兜底三款：版本澄清（仅一轮）
            if versions:
                src_tip = {
                    "kb_multi": "知识库中存在多个版本",
                    "web_multi": "知识库暂无完整覆盖，已结合网上公开资料整理出主要版本",
                    "web_single": "结合公开资料",
                    "none": "未能稳定识别版本",
                }.get(source, "已整理可选版本")
                guide = (
                    f"您想了解讯飞「{device}」。{src_tip}，"
                    f"请先选择具体机型/版本，我再按该版本介绍功能、能力与卖点："
                )
                # 不足 3 个时补齐到最多 3（不硬凑虚假型号：仅已有列表）
                options = [
                    {
                        "id": o.get("id") or f"opt{i}",
                        "label": o.get("label") or "",
                        "version": o.get("version") or o.get("label") or "",
                    }
                    for i, o in enumerate(versions[:3], 1)
                    if (o.get("label") or "").strip()
                ]
                while len(options) < 3 and source == "web_multi" and len(versions) < 3:
                    # 已在 discover 里对 web 无版本名给了三档；此处不再编造
                    break
                if len(options) < 2 and source == "none":
                    options = [
                        {"id": "opt1", "label": f"讯飞{device}（新款/旗舰）", "version": f"讯飞{device}旗舰"},
                        {"id": "opt2", "label": f"讯飞{device}（主流款）", "version": f"讯飞{device}主流"},
                        {"id": "opt3", "label": f"讯飞{device}（入门款）", "version": f"讯飞{device}入门"},
                    ]
                    guide = (
                        f"您想了解讯飞「{device}」。资料中版本信息较散，"
                        f"请先选择一个大致定位，我再据此检索并介绍："
                    )
                return {
                    "action": "version_clarify",
                    "guide": guide,
                    "options": options[:3],
                    "rewrites": discovery_rewrites,
                    "device": device,
                    "discovery": discovery,
                    "clarify_mode": "version_select",
                    "source": source,
                    "used_llm": False,
                }

            # 完全无版本线索：仍给三档定位，选后外搜作答
            options = [
                {"id": "opt1", "label": f"讯飞{device}（新款/旗舰）", "version": f"讯飞{device}旗舰"},
                {"id": "opt2", "label": f"讯飞{device}（主流款）", "version": f"讯飞{device}主流"},
                {"id": "opt3", "label": f"讯飞{device}（入门款）", "version": f"讯飞{device}入门"},
            ]
            return {
                "action": "version_clarify",
                "guide": (
                    f"您想了解讯飞「{device}」。知识库与公开资料暂未锁定具体机型，"
                    f"请先选择一个定位，我再检索官方与公开资料为您介绍："
                ),
                "options": options,
                "rewrites": rewrite_hints,
                "device": device,
                "discovery": discovery,
                "clarify_mode": "version_select",
                "source": "none",
                "used_llm": False,
            }
    except Exception as exc:  # noqa: BLE001
        print(f"[PlanSolve] 版本规划失败，回退功能澄清: {exc}")

    feat = plan_feature_three_options(q, history_text=history_text)
    return {
        "action": "feature_clarify",
        **feat,
    }


# 兼容旧名
def plan_three_options(query: str, *, history_text: str = "") -> dict[str, Any]:
    plan = prepare_fuzzy_plan(query, history_text=history_text)
    if plan.get("action") == "direct_react":
        # 旧接口期望 options；direct 时用空 options + guide
        return {
            "guide": plan.get("guide") or "",
            "options": [],
            "rewrites": plan.get("rewrites") or [],
            "used_llm": False,
            "clarify_mode": "version_select",
            "direct_react": True,
            "precise_query": plan.get("precise_query"),
            **{k: plan[k] for k in ("device", "discovery", "source", "selected_version") if k in plan},
        }
    return {
        "guide": plan.get("guide") or "",
        "options": plan.get("options") or [],
        "rewrites": plan.get("rewrites") or [],
        "used_llm": bool(plan.get("used_llm")),
        "clarify_mode": plan.get("clarify_mode") or "feature_select",
        "action": plan.get("action"),
        **{k: plan[k] for k in ("device", "discovery", "source") if k in plan},
    }


def match_option(
    user_text: str, options: list[dict[str, str]]
) -> dict[str, str] | None:
    """匹配用户选择：id、完整 label、或包含关系。"""
    t = (user_text or "").strip()
    if not t:
        return None
    for o in options or []:
        oid = (o.get("id") or "").strip()
        label = (o.get("label") or "").strip()
        if t == oid or t == label:
            return o
        if label and (label in t or t in label):
            return o
        if t in ("1", "①", "一") and oid.endswith("1"):
            return o
        if t in ("2", "②", "二") and oid.endswith("2"):
            return o
        if t in ("3", "③", "三") and oid.endswith("3"):
            return o
    return None


def build_precise_query(original: str, selected_label: str) -> str:
    orig = (original or "").strip()
    sel = (selected_label or "").strip()
    if not orig:
        return sel
    if not sel:
        return orig
    if sel in orig:
        return orig
    return f"{orig}（聚焦：{sel}）"


def iter_clarify_stream(
    *,
    query: str,
    user_id: str,
    session_id: str | None,
    memory: Any,
    history_text: str = "",
    clarify_round: int = 1,
    trace_id: str = "",
    step_base: int = 3,
    persist: bool = True,
    stream_answer: bool = True,
    plan: dict[str, Any] | None = None,
) -> Iterator[dict[str, Any]]:
    """推送引导话术 + 选项，写入挂起态，产出 final(awaiting_clarify)。"""
    t0 = time.perf_counter()
    plan = plan or prepare_fuzzy_plan(query, history_text=history_text)

    # 单版本直达：由 agent 消费 action=direct_react，此处不应被调用；
    # 若误入，退化为写出思考并提示。
    if plan.get("action") == "direct_react":
        yield thinking_step(step_base, "Plan：版本发现（单版本直达）", [])
        yield thinking_item(
            step_base,
            "多维重写",
            " · ".join(plan.get("rewrites") or []),
        )
        yield thinking_item(
            step_base,
            "版本锁定",
            f"{plan.get('selected_version')} → {plan.get('precise_query')}",
        )
        yield evt(
            "final",
            ok=True,
            answer="",
            awaiting_clarify=False,
            pipeline_mode="plan_direct",
            direct_react=True,
            precise_query=plan.get("precise_query"),
            trace_id=trace_id,
            retrieval={"discovery": plan.get("discovery"), "source": plan.get("source")},
        )
        return

    options = plan.get("options") or []
    guide = plan.get("guide") or "请选择一个方向继续："
    clarify_mode = plan.get("clarify_mode") or "feature_select"
    is_version = clarify_mode == "version_select"

    yield thinking_step(
        step_base,
        "Plan：模糊需求拆解" if not is_version else "Plan：版本发现与澄清",
        [],
    )
    yield thinking_item(
        step_base,
        "多维重写",
        " · ".join(plan.get("rewrites") or [o.get("label", "") for o in options]),
    )
    if is_version:
        src = plan.get("source") or ""
        yield thinking_item(
            step_base,
            "版本发现",
            f"source={src} · 候选 {[o.get('label') for o in options]}",
        )
        yield thinking_item(
            step_base,
            "澄清策略",
            "推送机型/版本选项（单轮）；选定后改写为带版本的介绍问句并进入 ReAct",
        )
    else:
        yield thinking_item(
            step_base,
            "澄清策略",
            f"第 {clarify_round} 轮澄清，推送 3 个定向选项供用户选择",
        )

    lines = [guide, ""]
    for i, o in enumerate(options, 1):
        lines.append(f"{i}. {o['label']}")
    answer = "\n".join(lines)

    if stream_answer:
        yield evt("answer_start")
        chunk = 10
        for i in range(0, len(answer), chunk):
            yield evt("answer_delta", text=answer[i : i + chunk])
            time.sleep(0.01)
        yield evt("answer_done", text=answer)

    yield evt(
        "clarify_options",
        options=options,
        clarify_round=clarify_round,
        trace_id=trace_id,
        guide=guide,
        original_query=query,
        clarify_mode=clarify_mode,
    )

    memory.set_clarify_state(
        user_id,
        {
            "original_query": query,
            "options": options,
            "clarify_round": clarify_round,
            "guide": guide,
            "trace_id": trace_id,
            "clarify_mode": clarify_mode,
            "device": plan.get("device") or "",
            "source": plan.get("source") or "",
            "discovery_meta": {
                "source": plan.get("source"),
                "device": plan.get("device"),
                "has_web": bool((plan.get("discovery") or {}).get("web_hits")),
                "has_kb": bool((plan.get("discovery") or {}).get("kb_hits")),
            },
        },
        session_id=session_id,
    )

    if persist:
        memory.append_chat(user_id, "user", query, session_id=session_id)
        memory.append_chat(
            user_id,
            "assistant",
            answer,
            meta={
                "awaiting_clarify": True,
                "clarify_round": clarify_round,
                "clarify_mode": clarify_mode,
            },
            session_id=session_id,
        )

    elapsed_ms = (time.perf_counter() - t0) * 1000
    yield evt(
        "thinking_status",
        status="done",
        summary=f"已思考（用时 {round(elapsed_ms/1000, 1)} 秒）",
        elapsed_sec=round(elapsed_ms / 1000, 1),
    )
    yield evt(
        "final",
        ok=True,
        answer=answer,
        raw_answer=answer,
        hits=[],
        retrieval={
            "plan_rewrites": plan.get("rewrites"),
            "used_llm": plan.get("used_llm"),
            "clarify_mode": clarify_mode,
            "version_source": plan.get("source"),
        },
        cache_hit=False,
        awaiting_clarify=True,
        clarify_options=options,
        clarify_round=clarify_round,
        pipeline_mode="plan_clarify",
        trace_id=trace_id,
        elapsed_ms=int(elapsed_ms),
        debug={
            "clarify_rounds": clarify_round,
            "clarify_mode": clarify_mode,
            "bing_used": bool((plan.get("discovery") or {}).get("web_hits")),
            "react_iters": 0,
            "stage_ms": {"plan_clarify": round(elapsed_ms, 1)},
        },
    )


def resume_from_clarify(
    *,
    user_text: str,
    user_id: str,
    session_id: str | None,
    memory: Any,
    history: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    处理澄清挂起态下的用户反馈。
    返回:
      action: continue_clarify | goto_react | ignore
    """
    from .intent import classify_intent, route_intent

    state = memory.get_clarify_state(user_id, session_id=session_id)
    if not state:
        return {"action": "ignore"}

    options = state.get("options") or []
    original = state.get("original_query") or ""
    round_n = int(state.get("clarify_round") or 1)
    clarify_mode = (state.get("clarify_mode") or "feature_select").strip()
    device = (state.get("device") or "").strip()
    matched = match_option(user_text, options)
    selected_label = (matched or {}).get("label") or (user_text or "").strip()
    selected_version = (
        (matched or {}).get("version")
        or (matched or {}).get("label")
        or selected_label
    )

    # ---------- 版本选择：单轮收敛，禁止再次功能拆解 ----------
    if clarify_mode == "version_select":
        from .version_discover import build_versioned_intro_query

        if not device:
            # 从选项 label 粗提设备名
            for d in ("翻译机", "翻译器", "录音笔", "鼠标", "耳机", "学习机", "助听器"):
                if d in original or d in selected_label:
                    device = d
                    break
            device = device or "硬件"

        precise = build_versioned_intro_query(device, selected_version)
        intent_res = classify_intent(precise, history)
        # 带版本的介绍问句应按清晰业务进 ReAct；若仍标 fuzzy 也强制 goto_react
        memory.clear_clarify_state(user_id, session_id=session_id)
        return {
            "action": "goto_react",
            "precise_query": precise,
            "original_query": original,
            "selected": selected_label,
            "selected_version": selected_version,
            "clarify_round": round_n,
            "clarify_mode": clarify_mode,
            "intent": {
                "intent": "clear_qa",
                "confidence": max(float(intent_res.confidence or 0.8), 0.85),
                "reason": (
                    f"用户已选定版本「{selected_version}」，"
                    f"问句已改写为带版本介绍，置信度满足进 ReAct"
                ),
                "used_llm": intent_res.used_llm,
            },
        }

    # ---------- 功能方向澄清（办公本主域）----------
    precise = build_precise_query(original, selected_label)
    intent_res = classify_intent(precise, history)
    routed = route_intent(intent_res)

    # 最多再澄清一轮；版本模式永不走这里
    if routed == "fuzzy_qa" and round_n < min(2, config.PLAN_MAX_CLARIFY_ROUNDS):
        return {
            "action": "continue_clarify",
            "original_query": precise,
            "clarify_round": round_n + 1,
            "intent": {
                "intent": intent_res.intent,
                "confidence": intent_res.confidence,
                "reason": intent_res.reason,
                "used_llm": intent_res.used_llm,
            },
            "selected": selected_label,
        }

    memory.clear_clarify_state(user_id, session_id=session_id)
    return {
        "action": "goto_react",
        "precise_query": precise,
        "original_query": original,
        "selected": selected_label,
        "clarify_round": round_n,
        "clarify_mode": clarify_mode,
        "intent": {
            "intent": intent_res.intent,
            "confidence": intent_res.confidence,
            "reason": intent_res.reason,
            "used_llm": intent_res.used_llm,
        },
    }
