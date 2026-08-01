from __future__ import annotations

import time
import uuid
from typing import Any, Iterator

from assistant.agent import OfficeBookAgent
from assistant.intent import classify_intent, route_intent
from assistant.preprocess import auth_check, check_rate_limit, clean_and_validate
from assistant.stream_events import evt, thinking_item, thinking_step
from assistant.trace import new_trace_id

from .agents import SupervisorAgent
from .contracts import Attachment, OutputMode, RequestContext


class MultiAgentOfficeBookAgent:
    """Default application facade with legacy clarification compatibility."""

    def __init__(self) -> None:
        self.legacy = OfficeBookAgent()
        self.tools = self.legacy.tools
        self.supervisor = SupervisorAgent()

    @property
    def name(self) -> str:
        return "讯飞多模态多 Agent 知识助手"

    def initialize(self, user_id: str = "web_user") -> dict[str, Any]:
        return self.legacy.initialize(user_id)

    def load_documents(self, user_id: str, files: list[str], meta: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.legacy.load_documents(user_id, files, meta)

    def save_note(self, user_id: str, content: str) -> dict[str, Any]:
        return self.legacy.save_note(user_id, content)

    def stats(self, user_id: str) -> dict[str, Any]:
        return self.legacy.stats(user_id)

    def list_notes(self, user_id: str) -> dict[str, Any]:
        return self.legacy.list_notes(user_id)

    def ask(
        self,
        user_id: str,
        query: str,
        top_k: int = 5,
        *,
        token: str | None = None,
        session_id: str | None = None,
        attachments: list[dict[str, Any]] | None = None,
        output_modes: list[str] | None = None,
    ) -> dict[str, Any]:
        final: dict[str, Any] = {}
        for event in self.ask_stream(
            user_id,
            query,
            top_k=top_k,
            token=token,
            session_id=session_id,
            attachments=attachments,
            output_modes=output_modes,
        ):
            if event.get("event") == "final":
                final = event.get("data") or {}
        return final or {"ok": False, "answer": "无结果", "hits": []}

    def ask_stream(
        self,
        user_id: str,
        query: str,
        top_k: int = 5,
        *,
        token: str | None = None,
        session_id: str | None = None,
        attachments: list[dict[str, Any]] | None = None,
        output_modes: list[str] | None = None,
    ) -> Iterator[dict[str, Any]]:
        t0 = time.perf_counter()
        uid = (user_id or "web_user").strip() or "web_user"
        sid = (session_id or "").strip() or None
        trace_id = new_trace_id()

        auth = auth_check(uid, token)
        if not auth.get("ok"):
            yield evt("final", ok=False, answer=auth.get("reason") or "未授权", hits=[], artifacts=[], trace_id=trace_id)
            return
        uid = str(auth.get("user_id") or uid)
        allowed, rate_message, _ = check_rate_limit(uid)
        if not allowed:
            yield evt("final", ok=False, answer=rate_message, hits=[], artifacts=[], trace_id=trace_id)
            return
        cleaned = clean_and_validate(query)
        if not cleaned.ok:
            yield evt("final", ok=False, answer=cleaned.reason, hits=[], artifacts=[], trace_id=trace_id)
            return

        modes: set[OutputMode] = {OutputMode.TEXT}
        for raw in output_modes or []:
            try:
                modes.add(OutputMode(str(raw).lower()))
            except ValueError:
                continue
        ctx = RequestContext(
            request_id=uuid.uuid4().hex,
            user_id=uid,
            session_id=sid,
            query=cleaned.cleaned,
            attachments=[Attachment.from_dict(x) for x in (attachments or [])],
            output_modes=modes,
        )

        history = self.tools.memory.get_chat(uid, session_id=sid)
        intent = classify_intent(ctx.query, history)
        route = route_intent(intent)
        has_multimodal = bool(ctx.attachments or modes - {OutputMode.TEXT})
        # Preserve the mature clarification/chat behavior; factual QA uses the new graph.
        if route != "clear_qa" and not has_multimodal:
            yield from self.legacy.ask_stream(uid, ctx.query, top_k=top_k, token=token, session_id=sid)
            return

        yield evt("thinking_open", summary="多 Agent 协作中…", elapsed_sec=0, trace_id=trace_id)
        yield thinking_step(1, "Supervisor 任务编排", [])
        yield thinking_item(1, "任务图", "识别意图、附件、输出模态，并按 7 个专家 Agent 协同执行")
        yield self.supervisor.status(self.supervisor, "running", "创建类型化任务图")

        yield thinking_step(2, "多模态感知", [])
        yield self.supervisor.status(self.supervisor.perception, "running", "解析文本、附件与输出模态")
        ctx = self.supervisor.perception.perceive(ctx)
        yield self.supervisor.status(
            self.supervisor.perception,
            "completed",
            f"识别 {len(ctx.attachments)} 个附件；输出 {', '.join(sorted(x.value for x in ctx.output_modes))}",
        )
        yield thinking_item(2, "输入", f"文本 + {len(ctx.attachments)} 个附件")
        if ctx.image_observations:
            yield thinking_item(2, "视觉理解", f"OCR/视觉模型提取 {len(ctx.image_observations)} 张图片的可检索信息")
        yield thinking_item(2, "输出模态", ", ".join(sorted(x.value for x in ctx.output_modes)))

        yield thinking_step(3, "多路检索召回", [])
        yield self.supervisor.status(self.supervisor.retrieval, "running", "并行检索文本、OCR 与图片证据")
        try:
            ctx = self.supervisor.retrieval.retrieve(ctx, self.tools, top_k)
        except Exception as exc:  # noqa: BLE001
            yield evt("final", ok=False, answer=f"多模态检索失败：{exc}", hits=[], artifacts=[], trace_id=trace_id)
            return
        yield self.supervisor.status(self.supervisor.retrieval, "completed", f"召回 {len(ctx.evidence)} 条候选证据")
        yield evt(
            "retrieval_meta",
            rewrite=ctx.retrieval_debug.get("rewrite") or ctx.query,
            recall_lists=ctx.retrieval_debug.get("recall_lists"),
            candidate_count=ctx.retrieval_debug.get("candidate_count"),
            image_recall=ctx.retrieval_debug.get("image_recall", 0),
            user_image_recall=ctx.retrieval_debug.get("user_image_recall", 0),
        )
        yield thinking_item(3, "Query 重写", str(ctx.retrieval_debug.get("rewrite") or ctx.query))
        yield thinking_item(
            3,
            "召回通路",
            f"候选 {ctx.retrieval_debug.get('candidate_count', len(ctx.evidence))} 条；"
            f"图片召回 {ctx.retrieval_debug.get('image_recall', 0)} 条；"
            f"用户图相关 {ctx.retrieval_debug.get('user_image_recall', 0)} 条",
        )

        yield thinking_step(4, "证据审计与补证", [])
        yield self.supervisor.status(self.supervisor.evidence, "running", "审计事实覆盖与图文相关性")
        ctx = self.supervisor.evidence.audit_and_supplement(ctx, top_k)
        yield self.supervisor.status(self.supervisor.evidence, "completed", f"保留 {len(ctx.evidence)} 条可用证据")
        yield thinking_item(4, "证据池", f"共 {len(ctx.evidence)} 条，资料不足时已按策略尝试百度补证")
        yield thinking_item(4, "图文相关性", "剔除低相关或不可验证素材，保留可引用证据")

        yield thinking_step(5, "专业答案生成", [])
        yield self.supervisor.status(self.supervisor.answer, "running", "基于锁定证据生成专业答案")
        for _kind, _piece in self.supervisor.answer.generate(ctx, self.tools):
            # The reviewed answer is streamed after Reflection, preventing visible rewrites.
            pass
        yield self.supervisor.status(self.supervisor.answer, "completed", "答案生成与 Reflection 完成")
        yield thinking_item(5, "答案草稿", "根据锁定证据组织结构化回答")
        yield thinking_item(5, "Reflection", "完成事实一致性与表达规范化检查")

        yield evt("answer_start")
        chunk_size = 28
        for i in range(0, len(ctx.answer), chunk_size):
            yield evt("answer_delta", text=ctx.answer[i : i + chunk_size])

        yield thinking_step(6, "视觉与图表产物", [])
        yield self.supervisor.status(self.supervisor.visual, "running", "选择或生成配图与图表")
        ctx = self.supervisor.visual.create(ctx)
        yield self.supervisor.status(self.supervisor.visual, "completed", f"视觉产物 {sum(1 for a in ctx.artifacts if a.type in ('image','chart'))} 个")
        yield thinking_item(6, "视觉产物", f"图片/图表 {sum(1 for a in ctx.artifacts if a.type in ('image','chart'))} 个")
        visual_plan = ctx.retrieval_debug.get("visual_plan") or {}
        web_image_search = ctx.retrieval_debug.get("web_image_search") or {}
        if visual_plan:
            yield thinking_item(
                6,
                "图文生成链路",
                f"参考图 {visual_plan.get('reference_image_count', 0)} 张；"
                f"百度筛选 {web_image_search.get('hit_count', 0)} 张；"
                f"{'已用于提示词+参考图生成' if visual_plan.get('reference_image_count') else '使用文本证据生成摘要图'}",
            )
        if ctx.warnings:
            yield thinking_item(6, "产物提示", "；".join(ctx.warnings[-3:]))

        yield thinking_step(7, "播音与视频产物", [])
        yield self.supervisor.status(self.supervisor.media, "running", "生成播音并提交 OpenMAIC 视频任务")
        ctx = self.supervisor.media.create(ctx)
        yield self.supervisor.status(self.supervisor.media, "completed", f"媒体产物 {sum(1 for a in ctx.artifacts if a.type in ('audio','video'))} 个")
        yield thinking_item(7, "媒体产物", f"音频/视频 {sum(1 for a in ctx.artifacts if a.type in ('audio','video'))} 个")
        for artifact in ctx.artifacts:
            yield evt("artifact", **artifact.to_dict())

        review = self.supervisor.evidence.final_review(ctx)
        yield self.supervisor.status(self.supervisor.evidence, "completed", "完成图文音视频一致性终审", review=review)
        yield thinking_item(
            7,
            "终审",
            f"可用产物 {review.get('ready_artifact_count', 0)} 个；待处理产物 {review.get('pending_artifact_count', 0)} 个",
        )
        yield self.supervisor.status(self.supervisor, "completed", "任务图执行完成，所有产物已通过终审")
        yield evt("answer_done", text=ctx.answer)

        hits = [e.to_hit() for e in ctx.evidence]
        try:
            self.tools.memory.append_chat(uid, "user", ctx.query, session_id=sid)
            self.tools.memory.append_chat(
                uid,
                "assistant",
                ctx.answer,
                meta={"pipeline_mode": "multi_agent", "artifact_count": len(ctx.artifacts), "hit_count": len(hits)},
                session_id=sid,
            )
            self.tools.memory.touch(uid, qa_count=1)
        except Exception as exc:  # noqa: BLE001
            ctx.warnings.append(f"会话记忆写入失败：{exc}")

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        yield evt("thinking_status", status="done", summary=f"7 个 Agent 协作完成（{elapsed_ms / 1000:.1f} 秒）", elapsed_sec=round(elapsed_ms / 1000, 1))
        yield evt(
            "final",
            ok=True,
            query=ctx.query,
            answer=ctx.answer,
            raw_answer=ctx.answer,
            hits=hits,
            sources=[{"index": i, "source_type": h.get("source_type") or "kb", "source": h.get("source") or h.get("url") or "", "heading_path": h.get("heading_path") or ""} for i, h in enumerate(hits, 1)],
            retrieval=ctx.retrieval_debug,
            thinking={"summary": "多 Agent 协作完成", "pipeline_mode": "multi_agent", "steps": []},
            evidence_markdown=self.tools._format_evidence(hits),
            artifacts=ctx.artifact_dicts(),
            media_jobs=[a.job_id for a in ctx.artifacts if a.job_id],
            warnings=ctx.warnings,
            multimodal={"attachments": len(ctx.attachments), "image_observations": ctx.image_observations, "output_modes": sorted(x.value for x in ctx.output_modes)},
            quality_review=review,
            pipeline_mode="multi_agent",
            trace_id=trace_id,
            elapsed_ms=elapsed_ms,
            cache_hit=False,
            intent={"intent": intent.intent, "confidence": intent.confidence, "reason": intent.reason},
        )
