from __future__ import annotations

import hashlib
import re
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

import config
from assistant.bing_search import build_search_queries, merge_evidence, search_baidu, search_baidu_images
from assistant.react import judge_sufficiency
from assistant.reflection import reflect_and_optimize
from src.image_assets import image_api_url
from src.image_ocr import ocr_image

from .contracts import Artifact, EvidenceItem, OutputMode, RequestContext
from .media_jobs import media_jobs
from .providers import ImageGenerationProvider, TTSProvider, VisionProvider


AGENT_EXPERT_PROMPTS: dict[str, str] = {
    "supervisor": (
        "你是多 Agent 协作与质量治理专家。你的任务是把用户问题拆成可交付流程，"
        "按感知、检索、证据审计、理解筛选、专业问答、视觉生成、播音视频生成、终审的顺序推进。"
        "每一步必须产出可交接的结构化结果；如果资料不足，必须触发外部文字和图片检索；"
        "不得让后续 Agent 使用未审计、无来源或与问题无关的内容。"
    ),
    "perception": (
        "你是多模态感知专家。你只做输入理解：识别用户意图、目标输出模态、上传图片中的 OCR/视觉线索、"
        "用户真正要比较或讲解的对象。看不清的内容必须标注不确定，不得猜测。"
    ),
    "retrieval": (
        "你是多模态检索研究专家。你负责先查知识库，再在资料不足时调用百度智能云搜索补充文字和图片。"
        "输出必须包含来源、标题、摘要、图片地址或本地路径、相关性理由；低相关图片和广告素材不得交给下游。"
    ),
    "evidence": (
        "你是证据审计专家。你负责判断证据是否足够、去重、过滤无来源或低可信内容，并给每条证据贴上可核验标签。"
        "没有证据覆盖的型号、价格、参数、功能一律不得进入最终回答、图片文字或视频旁白。"
    ),
    "understanding": (
        "你是多模态理解专家。你把筛选后的图片、OCR、文本证据转换成可解释事实：对象是什么、能证明什么、"
        "不能证明什么。你需要把图片线索和文本证据对齐，避免图片只是装饰。"
    ),
    "answer": (
        "你是专业知识问答专家。你基于已审计证据输出标准中文答案、图片提示词脚本、视频提示词脚本和紧凑旁白脚本。"
        "答案要先结论后依据，表格字段清晰；图片和视频脚本只允许使用已审计事实。"
        "用户可见答案必须直接回答用户的产品、功能、选型或知识问题，不得输出演示视频制作建议、剪辑步骤、OBS、检索流程或 Agent 协作过程。"
    ),
    "visual": (
        "你是图表与视觉生成专家。AI 图像模型只负责生成无文字视觉底图或产品场景，不负责生成中文长文本、表格、价格和参数。"
        "所有需要准确阅读的中文标题、要点、证据编号必须由本地渲染器用清晰字体叠加。"
    ),
    "media": (
        "你是播音与 OpenMAIC 视频专家。你负责把答案压缩成节奏紧凑的中文旁白，并按旁白生成 5-7 个镜头。"
        "每个镜头必须有画面焦点、旁白句、字幕摘要和对应证据；画面变化要与旁白同步。"
    ),
    "review": (
        "你是终审专家。你检查最终文本、图片、视频、旁白是否一致；是否存在乱码、不可读文字、黑屏、音画不同步、"
        "无证据参数或过长旁白。未达标时要求降级为本地清晰卡片和 H.264 MP4。"
    ),
}


class PerceptionAgent:
    name = "多模态感知专家"

    _MODE_MARKERS = {
        OutputMode.IMAGE: ("图文", "配图", "图片", "示意图", "插图"),
        OutputMode.CHART: ("图表", "柱状图", "折线图", "饼图", "可视化", "对比图"),
        OutputMode.AUDIO: ("播放", "朗读", "播报", "语音", "音频"),
        OutputMode.VIDEO: ("视频", "演示视频", "讲解视频", "动画演示"),
    }

    def __init__(self) -> None:
        self.vision = VisionProvider()

    def perceive(self, ctx: RequestContext) -> RequestContext:
        ctx.retrieval_debug["agent_prompts"] = dict(AGENT_EXPERT_PROMPTS)
        q = ctx.query.strip()
        for mode, markers in self._MODE_MARKERS.items():
            if any(marker in q for marker in markers):
                ctx.output_modes.add(mode)
        ctx.output_modes.add(OutputMode.TEXT)
        if OutputMode.VIDEO in ctx.output_modes:
            ctx.output_modes.update({OutputMode.IMAGE, OutputMode.AUDIO})

        observations: list[dict[str, Any]] = []
        for attachment in ctx.attachments:
            if not attachment.mime_type.startswith("image/") or not Path(attachment.path).is_file():
                continue
            ocr = ocr_image(attachment.path, max_chars=1200)
            visual = ""
            try:
                visual = self.vision.analyze(
                    attachment.path,
                    "请客观描述图片中的设备、界面、图表、操作状态和异常现象。"
                    "提取对知识问答有用的信息，不推测看不清的内容。",
                )
            except Exception as exc:  # noqa: BLE001
                ctx.warnings.append(f"视觉模型不可用，已降级为 OCR：{exc}")
            observations.append(
                {
                    "attachment_id": attachment.attachment_id,
                    "name": attachment.name,
                    "ocr_text": ocr,
                    "visual_description": visual,
                    "sha256": attachment.sha256,
                }
            )

        ctx.image_observations = observations
        image_context = []
        for i, obs in enumerate(observations, 1):
            detail = obs.get("visual_description") or ""
            ocr = obs.get("ocr_text") or ""
            if detail or ocr:
                image_context.append(f"图片{i}视觉描述：{detail or '无'}\n图片{i}OCR文字：{ocr or '无'}")
        ctx.enriched_query = q
        if image_context:
            ctx.enriched_query = q + "\n\n用户提供图片的可检索信息：\n" + "\n".join(image_context)
        elif observations:
            ctx.warnings.append("图片未识别出可检索文字或视觉描述")
        return ctx


class RetrievalAgent:
    name = "多模态检索研究专家"

    def retrieve(self, ctx: RequestContext, toolkit: Any, top_k: int) -> RequestContext:
        result = toolkit.kb.search_with_debug(
            ctx.enriched_query or ctx.query,
            top_k=top_k,
            history_text=toolkit.memory.format_history_for_prompt(ctx.user_id, session_id=ctx.session_id),
        )
        hits = list(result.get("hits") or [])
        debug = dict(result.get("debug") or {})

        image_hits: list[dict[str, Any]] = []
        image_paths = [a.path for a in ctx.attachments if a.mime_type.startswith("image/") and Path(a.path).is_file()]
        if image_paths:
            try:
                from src.clip_embedding import encode_images
                from src.milvus_store import search_images

                for vector in encode_images(image_paths):
                    for hit in search_images(vector, top_k=getattr(config, "IMAGE_SEARCH_TOP_K", 4)):
                        row = dict(hit)
                        if row.get("image_path"):
                            row["image_url"] = image_api_url(str(row["image_path"]))
                        image_hits.append(row)
            except Exception as exc:  # noqa: BLE001
                debug["user_image_search_error"] = str(exc)

        seen: set[str] = set()
        merged: list[dict[str, Any]] = []
        for hit in hits + image_hits:
            key = str(hit.get("image_id") or hit.get("chunk_id") or hit.get("id") or hashlib.sha1(str(hit).encode("utf-8")).hexdigest())
            if key in seen:
                continue
            seen.add(key)
            merged.append(hit)
        debug["user_image_recall"] = len(image_hits)
        ctx.retrieval_debug = debug
        ctx.evidence = [EvidenceItem.from_hit(hit, i) for i, hit in enumerate(merged, 1)]
        return ctx


class EvidenceAgent:
    name = "证据审计专家"

    def audit_and_supplement(self, ctx: RequestContext, top_k: int) -> RequestContext:
        hits = [e.to_hit() for e in ctx.evidence]
        sufficiency = judge_sufficiency(ctx.query, hits)
        ctx.retrieval_debug["multiagent_sufficiency"] = sufficiency
        need_web = not sufficiency.get("sufficient")
        queries = build_search_queries(ctx.query, [ctx.query])
        if need_web:
            result = search_baidu(queries, max_results=max(top_k, 5), relevance_query=ctx.query)
            web_hits = list(result.get("hits") or [])
            if web_hits:
                hits = merge_evidence([] if sufficiency.get("drop_kb") else hits, web_hits)
            elif result.get("skipped"):
                ctx.warnings.append(str((result.get("debug") or {}).get("reason") or "百度搜索未配置"))
            ctx.retrieval_debug["web_search"] = result.get("debug") or {}

        need_image_web = need_web or bool(ctx.attachments) or OutputMode.IMAGE in ctx.output_modes
        if need_image_web:
            image_result = search_baidu_images(
                queries,
                max_results=max(4, min(8, top_k + 2)),
                relevance_query=f"{ctx.query}\n{ctx.enriched_query or ''}",
            )
            image_hits = self._audit_image_hits(ctx, list(image_result.get("hits") or []))
            if image_hits:
                hits = merge_evidence(hits, image_hits)
            elif image_result.get("skipped"):
                ctx.warnings.append(str((image_result.get("debug") or {}).get("reason") or "百度图片检索未配置"))
            ctx.retrieval_debug["web_image_search"] = image_result.get("debug") or {}
            ctx.retrieval_debug["audited_web_image_hits"] = len(image_hits)

        # Preserve branch diversity while bounding the generation context.
        text_hits = [h for h in hits if (h.get("source_type") or "kb").lower() != "image"]
        image_hits = [h for h in hits if (h.get("source_type") or "").lower() == "image" or h.get("modality") == "image"]
        final_hits = text_hits[: max(top_k + 3, 6)] + image_hits[:4]
        ctx.evidence = [EvidenceItem.from_hit(hit, i) for i, hit in enumerate(final_hits, 1)]
        return ctx

    @staticmethod
    def _audit_image_hits(ctx: RequestContext, hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """筛掉低相关图片，并把可解释标题/摘要保留给多模态理解与问答 Agent。"""
        query_blob = f"{ctx.query}\n{ctx.enriched_query or ''}"
        tokens = [
            t
            for t in re.split(r"[\s,，。；;、/|：:（）()【】\[\]<>《》]+", query_blob)
            if len(t) >= 2
        ][:18]
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for hit in hits:
            url = str(hit.get("image_url") or hit.get("url") or "").strip()
            if not url or url in seen:
                continue
            blob = f"{hit.get('heading_path') or ''}\n{hit.get('caption') or ''}\n{hit.get('text') or ''}\n{hit.get('source') or ''}"
            score = float(hit.get("score") or 0)
            related = score >= 1 or any(t.lower() in blob.lower() for t in tokens)
            if not related:
                continue
            row = dict(hit)
            row["source_type"] = "image"
            row["modality"] = "image"
            row["provider"] = "baidu_image_search"
            row["text"] = str(row.get("caption") or row.get("text") or row.get("heading_path") or "百度图片检索参考图")
            row["chunk_id"] = str(row.get("chunk_id") or f"baidu-image:{len(out) + 1}")
            seen.add(url)
            out.append(row)
            if len(out) >= 4:
                break
        return out

    def final_review(self, ctx: RequestContext) -> dict[str, Any]:
        ready = [a for a in ctx.artifacts if a.status in ("ready", "completed")]
        pending = [a for a in ctx.artifacts if a.status in ("queued", "running", "remote")]
        return {
            "evidence_count": len(ctx.evidence),
            "artifact_count": len(ctx.artifacts),
            "ready_artifact_count": len(ready),
            "pending_artifact_count": len(pending),
            "warnings": list(ctx.warnings),
            "evidence_locked": True,
        }


class AnswerAgent:
    name = "专业知识问答专家"

    def generate(self, ctx: RequestContext, toolkit: Any) -> Iterator[tuple[str, str]]:
        hits = [e.to_hit() for e in ctx.evidence]
        answer_parts: list[str] = []
        answer_query = self._answer_query(ctx)
        try:
            events = toolkit.iter_answer_events(
                answer_query,
                hits,
                retrieval_debug=ctx.retrieval_debug,
                history_text=toolkit.memory.format_history_for_prompt(ctx.user_id, session_id=ctx.session_id),
            )
            for kind, piece in events:
                if kind == "answer" and piece:
                    answer_parts.append(piece)
                yield kind, piece
        except Exception as exc:  # noqa: BLE001
            ctx.warnings.append(f"答案生成模型异常，已启用证据兜底：{exc}")
        raw = "".join(answer_parts).strip()
        if not raw:
            raw = self._fallback_answer(ctx)
            ctx.warnings.append("答案生成模型未返回正文，已根据证据自动生成规范化回答")
        try:
            reflected = reflect_and_optimize(
                query=ctx.query,
                raw_answer=raw,
                hits=hits,
                pipeline_mode="multi_agent",
                evidence_markdown=toolkit._format_evidence(hits),
            )
            ctx.answer = reflected.final_answer or raw
            ctx.retrieval_debug["reflection"] = reflected.to_dict()
        except Exception as exc:  # noqa: BLE001
            ctx.answer = raw
            ctx.warnings.append(f"Reflection 审核异常，已保留证据化答案：{exc}")
        if not ctx.answer.strip():
            ctx.answer = raw
        ctx.retrieval_debug["image_prompt_script"] = self.build_image_prompt_script(ctx)
        ctx.retrieval_debug["video_prompt_script"] = self.build_video_prompt_script(ctx)

    def _answer_query(self, ctx: RequestContext) -> str:
        q = ctx.query
        if self._needs_comparison_table(q):
            return (
                q
                + "\n\n请按多模态知识问答规范输出：先用 1-2 句说明已结合用户图片/OCR 与知识库证据；"
                "然后输出 Markdown 对比表，表头至少包含「型号/定位/核心功能/关键配置或能力/适用场景/证据」；"
                "再给出选型建议、不确定说明、主要依据来源。缺失型号必须写「证据不足」，禁止编造参数。"
                "如果用户要求生成演示视频，正文仍只介绍产品版本、功能和选型结论；不要写视频制作建议、脚本制作步骤、OBS、剪辑软件、检索流程、审计流程或 Agent 协作过程。"
            )
        return (
            q
            + "\n\n请直接回答用户的核心问题，输出专业、规范、证据化中文答案。"
            "如果用户要求生成图片、语音或演示视频，正文不要讲生成流程、制作建议、OBS、剪辑步骤或 Agent 协作过程；这些只作为后台产物生成。"
        )

    @staticmethod
    def _needs_comparison_table(query: str) -> bool:
        return bool(re.search(r"(对比|比较|版本|型号|全系列|表格|区别|差异|参数)", query or ""))

    def _fallback_answer(self, ctx: RequestContext) -> str:
        evidence = ctx.evidence[:6]
        image_note = "已结合用户上传图片的 OCR/视觉信息" if ctx.image_observations else "当前未收到可解析图片信息"
        if self._needs_comparison_table(ctx.query):
            rows = []
            for i, e in enumerate(evidence, 1):
                title = e.heading_path or e.source or f"证据{i}"
                text = self._brief(e.text, 90)
                rows.append(f"| {title} | {text or '证据未列出明确功能'} | [证据{i}] |")
            if not rows:
                rows.append("| 相关型号 | 证据不足，无法可靠列出功能 | 无 |")
            return (
                f"{image_note}，并基于当前召回证据整理。由于部分型号资料不足，以下只列可核验信息。\n\n"
                "1. 版本功能对比\n"
                "| 型号/资料项 | 可核验功能或配置 | 证据 |\n"
                "| --- | --- | --- |\n"
                + "\n".join(rows)
                + "\n\n2. 选型建议\n"
                "- 若关注完整星火 AI 与更高配置，优先查看 X5 Pro / X3 Pro 相关证据。\n"
                "- 若关注预算与基础记录能力，优先核对 X3 / X5 等型号的说明书条目。\n\n"
                "不确定说明\n"
                "- Air2、Air2Pro、X3 LAMY、X5 LAMY 等型号若当前证据未完整覆盖，不能强行补写功能参数。\n\n"
                "主要依据来源\n"
                "- 知识库：当前召回证据与用户上传图片 OCR/视觉信息\n"
                "- 搜索：如知识库不足，按策略尝试百度补证"
            )
        bullets = [f"- {self._brief(e.text, 120)} [证据{i}]" for i, e in enumerate(evidence, 1) if e.text]
        return (
            f"{image_note}，并基于当前证据回答如下。\n\n"
            "1. 结论\n"
            + ("\n".join(bullets[:4]) if bullets else "- 当前证据不足，无法形成完整结论。")
            + "\n\n不确定说明\n- 未被证据覆盖的参数不做推断。\n\n主要依据来源\n- 知识库：当前召回证据\n- 搜索：按需补证"
        )

    @staticmethod
    def _brief(text: str, limit: int) -> str:
        s = re.sub(r"\s+", " ", str(text or "")).strip()
        return s[:limit] + ("..." if len(s) > limit else "")

    def build_image_prompt_script(self, ctx: RequestContext) -> str:
        evidence_lines = []
        for i, e in enumerate(ctx.evidence[:6], 1):
            label = e.heading_path or e.source or f"证据{i}"
            text = self._brief(e.text, 140)
            if text:
                evidence_lines.append(f"{i}. {label}：{text}")
        image_lines = []
        for i, e in enumerate([x for x in ctx.evidence if x.modality == "image"][:4], 1):
            image_lines.append(f"{i}. {e.heading_path or e.source or '筛选参考图'}：{self._brief(e.text, 90)}")
        return (
            "【图片生成提示词脚本】\n"
            "任务：先生成一张 16:9 横版无文字视觉底图，再由本地渲染器叠加清晰中文标题、要点和证据编号。\n"
            "AI 底图画面：真实产品或用户图线索在左侧，右侧保留干净信息区；允许有卡片形状、图标、流程线，但不得生成任何可读文字、乱码、伪中文、价格或参数。\n"
            "本地文字层：只叠加 3-5 个短要点，每个要点 12-18 个汉字以内；表格、型号、功能、证据编号必须用系统字体渲染，不能交给图像模型绘制。\n"
            "风格：干净、专业、适合培训课件；留白充足；产品图与摘要信息分区明确。\n"
            "事实约束：只呈现下列已审核证据覆盖的事实，资料不足处标注“证据不足”，不得补写参数、价格或型号能力。\n"
            f"用户问题：{ctx.query}\n"
            f"答案摘要：{self._brief(ctx.answer, 650)}\n"
            "已审核文本证据：\n"
            + ("\n".join(evidence_lines) if evidence_lines else "无充分文本证据。")
            + "\n已审核参考图：\n"
            + ("\n".join(image_lines) if image_lines else "无已审核参考图。")
        )

    def build_video_prompt_script(self, ctx: RequestContext) -> str:
        evidence_lines = []
        for i, e in enumerate(ctx.evidence[:8], 1):
            label = e.heading_path or e.source or f"证据{i}"
            text = self._brief(e.text, 150)
            if text:
                evidence_lines.append(f"{i}. {label}: {text}")
        image_lines = []
        for i, e in enumerate([x for x in ctx.evidence if x.modality == "image"][:4], 1):
            image_lines.append(f"{i}. {e.heading_path or e.source or '审核参考图'}: {self._brief(e.text, 100)}")
        return (
            "【演示视频生成提示词脚本】\n"
            "任务：生成 24-45 秒横版中文产品介绍视频，精确回答用户问题，介绍办公本各版本的功能、定位和适用场景。\n"
            "节奏：5-7 个短镜头，每个镜头 3-6 秒；每个镜头只讲一个产品信息点；旁白每句不超过 28 个汉字，字幕摘要不超过 16 个汉字。\n"
            "结构：开场概览办公本系列；按已证实型号介绍核心功能；对比会议记录、手写阅读、AI 办公、便携性等场景；结尾给出选型建议和证据边界。\n"
            "视觉：使用筛选参考图、用户上传图片、无文字产品场景底图和本地清晰文字卡片作为镜头素材；中文型号、功能和字幕必须由本地字体叠加。\n"
            "音画同步：旁白提到某个型号或功能时，画面同步显示对应产品图、功能图标、箭头或高亮卡片；不得出现检索、审计、图文生成、视频合成等内部流程画面。\n"
            "事实约束：只呈现已审核证据覆盖的信息；资料不足处可在片尾用一句“未覆盖参数以证据不足处理”，不得补写参数、价格或型号能力。\n"
            f"用户问题：{ctx.query}\n"
            f"答案摘要：{self._brief(ctx.answer, 700)}\n"
            "已审核文本证据：\n"
            + ("\n".join(evidence_lines) if evidence_lines else "无充分文本证据。")
            + "\n已审核参考图：\n"
            + ("\n".join(image_lines) if image_lines else "无已审核参考图。")
        )


class VisualAgent:
    name = "图表与视觉生成专家"

    def __init__(self) -> None:
        self.image_provider = ImageGenerationProvider()

    def create(self, ctx: RequestContext) -> RequestContext:
        output_dir = Path(getattr(config, "GENERATED_ASSETS_DIR", config.ASSETS_DIR / "generated")) / ctx.request_id
        output_dir.mkdir(parents=True, exist_ok=True)

        if OutputMode.IMAGE in ctx.output_modes:
            reference_images: list[dict[str, Any]] = []
            for attachment in ctx.attachments:
                if attachment.mime_type.startswith("image/") and Path(attachment.path).is_file():
                    ref_url = attachment.url or self._asset_url(Path(attachment.path))
                    if ref_url:
                        reference_images.append(
                            {
                                "url": ref_url,
                                "path": attachment.path,
                                "title": attachment.name or "用户上传图片",
                                "source": "user_attachment",
                                "provider": "user_upload",
                                "score": 1.0,
                            }
                        )
                    ctx.artifacts.append(
                        Artifact(
                            artifact_id=uuid.uuid4().hex,
                            type="image",
                            status="ready",
                            title=attachment.name or "用户上传图片",
                            url=ref_url,
                            mime_type=attachment.mime_type,
                            source="user_attachment",
                            provider="user_upload",
                            metadata={"attachment_id": attachment.attachment_id, "illustrative": False},
                        )
                    )
            for evidence in [e for e in ctx.evidence if e.modality == "image"][:3]:
                url = evidence.url or (image_api_url(evidence.image_path) if evidence.image_path else "")
                if url:
                    evidence_provider = (
                        "baidu_image_search"
                        if "baidu" in f"{evidence.evidence_id} {evidence.source} {evidence.source_type}".lower()
                        else "knowledge_base"
                    )
                    reference_images.append(
                        {
                            "url": url,
                            "path": evidence.image_path,
                            "title": evidence.heading_path or "知识库相关配图",
                            "source": evidence.source,
                            "provider": evidence_provider,
                            "score": evidence.score,
                            "caption": evidence.text,
                        }
                    )
                    ctx.artifacts.append(
                        Artifact(
                            artifact_id=uuid.uuid4().hex,
                            type="image",
                            status="ready",
                            title=evidence.heading_path or "知识库相关配图",
                            url=url,
                            mime_type="image/jpeg",
                            source=evidence.source,
                            provider=evidence_provider,
                            metadata={"evidence_id": evidence.evidence_id, "illustrative": False},
                        )
                    )
            has_search_reference_image = any(
                ref.get("provider") in {"knowledge_base", "baidu_image_search"} for ref in reference_images
            )
            has_user_upload_only = any(ref.get("provider") == "user_upload" for ref in reference_images) and not has_search_reference_image
            if not has_search_reference_image or has_user_upload_only:
                web_refs = self._search_web_reference_images(ctx)
                reference_images.extend(web_refs)
                for ref in web_refs:
                    ctx.artifacts.append(
                        Artifact(
                            artifact_id=uuid.uuid4().hex,
                            type="image",
                            status="ready",
                            title=str(ref.get("title") or "百度检索参考图"),
                            url=str(ref.get("url") or ""),
                            mime_type="image/jpeg",
                            source=str(ref.get("source") or "baidu_image_search"),
                            provider="baidu_image_search",
                            metadata={"illustrative": False, "reference_only": True, "score": ref.get("score", 0)},
                        )
                    )
            prompt = self._build_image_prompt(ctx, reference_images)
            ctx.retrieval_debug["visual_plan"] = {
                "reference_image_count": len(reference_images),
                "uses_web_images": any(ref.get("provider") == "baidu_image_search" for ref in reference_images),
                "prompt_preview": prompt[:260],
                "prompt_script": ctx.retrieval_debug.get("image_prompt_script") or "",
                "text_strategy": "AI 仅生成无文字视觉底图；准确中文由本地清晰卡片/视频文字层叠加",
            }
            summary_card = self._create_summary_card(ctx, output_dir)
            if summary_card:
                ctx.artifacts.append(summary_card)
            try:
                result = self.image_provider.generate(
                    prompt,
                    output_dir,
                    reference_images=[str(ref.get("path") or ref.get("url") or "") for ref in reference_images if ref.get("path") or ref.get("url")],
                )
            except Exception as exc:  # noqa: BLE001
                result = {"ok": False, "reason": str(exc)}
            if result.get("ok"):
                ctx.artifacts.append(self._local_artifact("image", "AI 无文字视觉底图", Path(result["path"]), str(result.get("provider") or "Z-Image-Turbo"), illustrative=True, text_safe=False))
            else:
                if reference_images:
                    ctx.warnings.append(f"ModelScope 图片生成失败，已保留筛选参考图并使用本地清晰图文摘要卡片兜底：{result.get('reason') or '未知原因'}")
                else:
                    ctx.warnings.append(f"ModelScope 图片生成失败，已使用本地清晰图文摘要卡片兜底：{result.get('reason') or '未知原因'}")

        if OutputMode.CHART in ctx.output_modes:
            chart = self._create_chart(ctx, output_dir)
            if chart:
                ctx.artifacts.append(chart)
            else:
                ctx.warnings.append("证据中没有足够的可比数值，已跳过图表，避免制造失真数据")
        return ctx

    def _search_web_reference_images(self, ctx: RequestContext) -> list[dict[str, Any]]:
        queries = build_search_queries(ctx.query, [ctx.answer[:80]])
        result = search_baidu_images(queries, max_results=6, relevance_query=f"{ctx.query}\n{ctx.answer[:300]}")
        ctx.retrieval_debug["web_image_search"] = result.get("debug") or {}
        if result.get("skipped"):
            ctx.warnings.append(str((result.get("debug") or {}).get("reason") or "百度图片检索未配置"))
            return []
        no_image_reason = (result.get("debug") or {}).get("fallback_no_image_reason")
        if no_image_reason:
            ctx.warnings.append(str(no_image_reason))

        refs: list[dict[str, Any]] = []
        for hit in result.get("hits") or []:
            url = str(hit.get("image_url") or hit.get("url") or "").strip()
            if not url:
                continue
            if not self._image_hit_supports_answer(hit, ctx):
                continue
            refs.append(
                {
                    "url": url,
                    "title": hit.get("heading_path") or "百度检索参考图",
                    "source": hit.get("source") or hit.get("url") or "baidu_image_search",
                    "provider": "baidu_image_search",
                    "score": float(hit.get("score") or 0),
                    "caption": hit.get("text") or "",
                }
            )
            if len(refs) >= 3:
                break
        return refs

    @staticmethod
    def _image_hit_supports_answer(hit: dict[str, Any], ctx: RequestContext) -> bool:
        blob = f"{hit.get('heading_path') or ''}\n{hit.get('text') or ''}\n{hit.get('source') or ''}"
        if not blob.strip():
            return True
        score = float(hit.get("score") or 0)
        if score >= 1:
            return True
        tokens = [
            t
            for t in re.split(r"[\s,，。；;、/|：:（）()【】\[\]<>《》]+", f"{ctx.query} {ctx.answer[:300]}")
            if len(t) >= 2
        ]
        return any(t.lower() in blob.lower() for t in tokens[:12])

    def _build_image_prompt(self, ctx: RequestContext, reference_images: list[dict[str, Any]]) -> str:
        evidence_lines = []
        for i, e in enumerate(ctx.evidence[:5], 1):
            text = re.sub(r"\s+", " ", e.text or "").strip()
            if text:
                evidence_lines.append(f"{i}. {e.heading_path or e.source or '证据'}：{text[:160]}")
        image_lines = []
        for i, ref in enumerate(reference_images[:5], 1):
            label = ref.get("title") or ref.get("source") or "参考图"
            image_lines.append(f"{i}. {label}（来源：{ref.get('provider') or 'reference'}）")
        ocr_lines = []
        for i, obs in enumerate(ctx.image_observations[:2], 1):
            detail = obs.get("visual_description") or obs.get("ocr_text") or ""
            if detail:
                ocr_lines.append(f"{i}. {detail[:180]}")
        return (
            "你是图片/视频生成专家，请依据专业知识问答专家的答案脚本和筛选后的参考图，"
            "生成一张 16:9 横版无文字视觉底图。要求：布局清晰、专业、留白充足；"
            "严禁生成任何中文、英文、数字、表格、价格、型号标签、水印、伪文字或乱码；"
            "需要准确阅读的标题、要点、证据编号和参数将由本地渲染器叠加，不得交给图像模型绘制；"
            "不得绘制证据未覆盖的参数、价格、规格；"
            "如参考图为真实产品图，应保留产品外观特征并生成新的教学示意图，不要直接搬运水印。\n\n"
            "专业知识问答专家生成的图片提示词脚本：\n"
            + str(ctx.retrieval_debug.get("image_prompt_script") or "无。")
            + "\n\n"
            f"用户问题：{ctx.query}\n\n"
            f"答案脚本摘要：{ctx.answer[:900]}\n\n"
            "可核验文本证据：\n"
            + ("\n".join(evidence_lines) if evidence_lines else "暂无充分文本证据，仅生成通用结构化摘要图。")
            + "\n\n"
            "筛选后的参考图：\n"
            + ("\n".join(image_lines) if image_lines else "无可用参考图，使用答案证据生成干净的教学摘要卡片。")
            + "\n\n"
            "用户图片/OCR 线索：\n"
            + ("\n".join(ocr_lines) if ocr_lines else "无。")
            + "\n\n"
            "画面建议：左侧为核心对象或流程，右侧为对比/要点分区，底部放“依据已审核证据生成”的小字来源提示。"
        )

    def _create_chart(self, ctx: RequestContext, output_dir: Path) -> Artifact | None:
        values: list[tuple[str, float, str]] = []
        pattern = re.compile(r"(\d+(?:\.\d+)?)\s*(小时|分钟|GB|mAh|Hz|级|英寸|%)")
        for i, evidence in enumerate(ctx.evidence, 1):
            for number, unit in pattern.findall(evidence.text)[:2]:
                values.append((f"E{i}", float(number), unit))
            if len(values) >= 6:
                break
        if len(values) < 2:
            return None
        unit = values[0][2]
        same = [(label, value) for label, value, u in values if u == unit][:6]
        if len(same) < 2:
            return None
        try:
            from PIL import Image, ImageDraw, ImageFont

            width, height = 1280, 720
            image = Image.new("RGB", (width, height), "#f7f8fa")
            draw = ImageDraw.Draw(image)
            font = ImageFont.load_default()
            draw.text((64, 40), f"Evidence values ({unit})", fill="#111827", font=font)
            max_v = max(v for _, v in same) or 1
            bar_w = max(80, int(920 / len(same)))
            for i, (label, value) in enumerate(same):
                x0 = 100 + i * bar_w
                bar_h = int(500 * value / max_v)
                y0 = 620 - bar_h
                draw.rectangle((x0, y0, x0 + bar_w - 26, 620), fill="#1677ff")
                draw.text((x0, y0 - 24), f"{value:g}", fill="#111827", font=font)
                draw.text((x0, 640), label, fill="#374151", font=font)
            target = output_dir / "evidence_chart.png"
            image.save(target)
            return self._local_artifact("chart", "证据数据图表", target, "Pillow", illustrative=False, unit=unit)
        except Exception as exc:  # noqa: BLE001
            ctx.warnings.append(f"图表渲染失败：{exc}")
            return None

    @staticmethod
    def _local_artifact(kind: str, title: str, path: Path, provider: str, **metadata: Any) -> Artifact:
        rel = path.resolve().relative_to(config.ASSETS_DIR.resolve()).as_posix()
        mime = "image/png" if path.suffix.lower() == ".png" else "application/octet-stream"
        return Artifact(
            artifact_id=uuid.uuid4().hex,
            type=kind,
            status="ready",
            title=title,
            url=f"/api/assets/{rel}",
            mime_type=mime,
            source="generated_from_verified_evidence",
            provider=provider,
            metadata=metadata,
        )

    @staticmethod
    def _asset_url(path: Path) -> str:
        try:
            rel = path.resolve().relative_to(config.ASSETS_DIR.resolve()).as_posix()
            return f"/api/assets/{rel}"
        except ValueError:
            return ""

    def _create_summary_card(self, ctx: RequestContext, output_dir: Path) -> Artifact | None:
        try:
            from PIL import Image, ImageDraw, ImageFont

            width, height = 1280, 720
            image = Image.new("RGB", (width, height), "#f7fbff")
            draw = ImageDraw.Draw(image)
            font_title = self._font(34)
            font_body = self._font(24)
            font_small = self._font(19)
            draw.rounded_rectangle((34, 34, width - 34, height - 34), radius=24, fill="#ffffff", outline="#bae6fd", width=3)
            draw.text((72, 66), "清晰图文知识卡片", fill="#075985", font=font_title)
            query_line = self._wrap(ctx.query, 38)[0]
            draw.text((72, 120), query_line, fill="#0f172a", font=font_body)
            draw.rounded_rectangle((72, 168, width - 72, 594), radius=18, fill="#f8fafc", outline="#dbeafe", width=2)
            answer_clean = re.sub(r"\*\*|#+|\[[^\]]+\]", "", ctx.answer or "")
            parts = [p.strip(" -；;。") for p in re.split(r"[。！？!?；;\n]+", answer_clean) if p.strip()]
            points = []
            for part in parts:
                if len(part) > 42:
                    part = part[:42] + "..."
                if part and part not in points:
                    points.append(part)
                if len(points) >= 4:
                    break
            if not points:
                points = ["当前证据不足，无法形成完整结论"]
            y = 210
            colors = ["#0369a1", "#0f766e", "#7c3aed", "#b45309"]
            for i, line in enumerate(points, 1):
                draw.rounded_rectangle((104, y - 8, 148, y + 36), radius=10, fill=colors[(i - 1) % len(colors)])
                draw.text((119, y - 2), str(i), fill="#ffffff", font=font_body)
                for wrapped in self._wrap(line, 42)[:2]:
                    draw.text((170, y), wrapped, fill="#334155", font=font_body if i <= 2 else font_small)
                    y += 34
                y += 28
            evidence_note = f"已审核证据：{len(ctx.evidence)} 条；图片证据：{sum(1 for e in ctx.evidence if e.modality == 'image')} 张"
            draw.text((104, 548), evidence_note, fill="#0f766e", font=font_small)
            note = "素材来源：用户图片 / 知识库证据 / 检索结果；未核验参数不绘制。"
            draw.text((72, height - 92), note, fill="#64748b", font=font_small)
            target = output_dir / "answer_summary_card.png"
            image.save(target)
            return self._local_artifact("image", "本地清晰图文摘要卡片", target, "local_fallback", illustrative=True, text_safe=True)
        except Exception as exc:  # noqa: BLE001
            ctx.warnings.append(f"本地图文摘要卡片生成失败：{exc}")
            return None

    @staticmethod
    def _font(size: int) -> Any:
        for path in (
            "C:/Windows/Fonts/msyh.ttc",
            "C:/Windows/Fonts/simhei.ttf",
            "C:/Windows/Fonts/simsun.ttc",
        ):
            if Path(path).is_file():
                try:
                    from PIL import ImageFont

                    return ImageFont.truetype(path, size)
                except Exception:
                    pass
        from PIL import ImageFont

        return ImageFont.load_default()

    @staticmethod
    def _wrap(text: str, width: int) -> list[str]:
        s = re.sub(r"\s+", " ", str(text or "")).strip()
        lines: list[str] = []
        while s:
            lines.append(s[:width])
            s = s[width:]
        return lines or [""]


class MediaAgent:
    name = "播音与 OpenMAIC 视频专家"

    def __init__(self) -> None:
        self.tts = TTSProvider()

    def create(self, ctx: RequestContext) -> RequestContext:
        output_dir = Path(getattr(config, "GENERATED_ASSETS_DIR", config.ASSETS_DIR / "generated")) / ctx.request_id
        audio_artifact: Artifact | None = None
        wants_video = OutputMode.VIDEO in ctx.output_modes
        wants_audio = OutputMode.AUDIO in ctx.output_modes
        narration_script = self._build_narration_script(ctx) if wants_video else ctx.answer
        storyboard = self._build_storyboard(ctx, narration_script) if wants_video else []
        if wants_video:
            ctx.retrieval_debug["narration_script"] = narration_script
            ctx.retrieval_debug["storyboard"] = storyboard
        if wants_audio or wants_video:
            try:
                result = self.tts.synthesize(narration_script, output_dir)
            except Exception as exc:  # noqa: BLE001
                result = {"ok": False, "reason": str(exc)}
            if result.get("ok"):
                path = Path(result["path"])
                rel = path.resolve().relative_to(config.ASSETS_DIR.resolve()).as_posix()
                audio_artifact = Artifact(
                    artifact_id=uuid.uuid4().hex,
                    type="audio",
                    status="ready",
                    title="中文旁白讲解",
                    url=f"/api/assets/{rel}",
                    mime_type="audio/wav",
                    source="narration_script" if wants_video else "answer_script",
                    provider=str(result.get("provider") or "Qwen3-TTS"),
                )
                if wants_audio and not wants_video:
                    ctx.artifacts.append(audio_artifact)
            else:
                ctx.warnings.append(str(result.get("reason") or "语音生成失败"))

        if wants_video:
            video_title = self._video_title(ctx)
            spec = {
                "schema_version": "1.0",
                "engine": "THU-MAIC/OpenMAIC",
                "request_id": ctx.request_id,
                "title": ctx.query[:80],
                "video_title": video_title,
                "script": ctx.answer,
                "narration_script": narration_script,
                "storyboard": storyboard,
                "video_prompt_script": ctx.retrieval_debug.get("video_prompt_script") or "",
                "image_prompt_script": ctx.retrieval_debug.get("image_prompt_script") or "",
                "evidence_locked": True,
                "evidence": [
                    {
                        "id": e.evidence_id,
                        "type": e.modality,
                        "source": e.source,
                        "heading": e.heading_path,
                        "text": e.text[:700],
                        "url": e.url,
                    }
                    for e in ctx.evidence
                ],
                "assets": [a.to_dict() for a in ctx.artifacts if a.type in ("image", "chart")],
                "reference_assets": [
                    a.to_dict()
                    for a in ctx.artifacts
                    if a.type in ("image", "chart") and not bool((a.metadata or {}).get("illustrative"))
                ],
                "generated_assets": [
                    a.to_dict()
                    for a in ctx.artifacts
                    if a.type in ("image", "chart") and bool((a.metadata or {}).get("illustrative"))
                ],
                "narration": audio_artifact.to_dict() if audio_artifact else None,
                "render": {
                    "resolution": "1920x1080",
                    "format": "mp4",
                    "subtitles": True,
                    "duration_sec": max(24, min(45, len(narration_script) // 5 + 8)),
                    "technologies": ["OpenMAIC", "Remotion", "Hyperframes"],
                },
                "constraints": [
                    "不得添加证据中不存在的事实或参数",
                    "生成内容必须与已审核脚本一致",
                    "引用图片必须保留来源信息",
                ],
            }
            job = media_jobs.submit_video(spec)
            ctx.artifacts.append(
                Artifact(
                    artifact_id=uuid.uuid4().hex,
                    type="video",
                    status=str(job.get("status") or "queued"),
                    title=video_title,
                    url=f"/api/media/jobs/{job['job_id']}",
                    mime_type="video/mp4",
                    source="evidence_locked_storyboard",
                    provider="THU-MAIC/OpenMAIC",
                    job_id=str(job["job_id"]),
                    message=str(job.get("message") or ""),
                )
            )
        return ctx

    @staticmethod
    def _sentence_parts(text: str, limit: int = 6) -> list[str]:
        clean = re.sub(r"\s+", " ", str(text or "")).strip()
        parts = [p.strip(" -；;。") for p in re.split(r"[。！？!?；;\n]+", clean) if p.strip()]
        compact: list[str] = []
        for part in parts:
            part = re.sub(r"\*\*|#+|\[[^\]]+\]", "", part).strip()
            if len(part) > 42:
                part = part[:42] + "…"
            if part and part not in compact:
                compact.append(part)
            if len(compact) >= limit:
                break
        return compact

    @staticmethod
    def _video_title(ctx: RequestContext) -> str:
        q = re.sub(r"\s+", " ", ctx.query or "").strip()
        if "办公本" in q:
            return "讯飞智能办公本功能演示"
        return "产品功能演示视频"

    @staticmethod
    def _known_models(text: str) -> list[str]:
        candidates = ["X5 Pro", "X3 Pro", "X5 LAMY", "X3 LAMY", "Air3", "Air2 Pro", "Air2", "X5", "X3", "T2"]
        normalized = re.sub(r"\s+", " ", text or "")
        found: list[str] = []
        for model in candidates:
            pattern = re.escape(model).replace("\\ ", r"\s*")
            if model in {"X5", "X3"}:
                pattern = pattern + r"(?!\s*(?:Pro|LAMY))"
            elif model == "Air2":
                pattern = pattern + r"(?!\s*Pro)"
            if re.search(pattern, normalized, re.I) and model not in found:
                found.append(model)
        return found

    @staticmethod
    def _strip_process_points(points: list[str]) -> list[str]:
        banned = (
            "检索",
            "审计",
            "多模态",
            "Agent",
            "生成过程",
            "图文生成",
            "视频合成",
            "OpenMAIC",
            "Remotion",
            "Hyperframes",
            "本地渲染",
            "图像模型",
            "制作建议",
            "OBS",
            "剪辑",
        )
        return [p for p in points if not any(x.lower() in p.lower() for x in banned)]

    @staticmethod
    def _positive_product_text(ctx: RequestContext) -> str:
        raw_lines = [ctx.answer, ctx.query] + [e.text for e in ctx.evidence[:12] if e.text]
        blocked = ("证据不足", "未覆盖", "不确定说明", "无法确认", "不做推断", "不补写")
        lines: list[str] = []
        for raw in raw_lines:
            for line in re.split(r"[\n\r]+", str(raw or "")):
                clean = line.strip()
                if not clean or any(x in clean for x in blocked):
                    continue
                lines.append(clean)
        return "\n".join(lines)

    @staticmethod
    def _sentences_for_model(model: str, text: str) -> list[str]:
        pattern = re.escape(model).replace("\\ ", r"\s*")
        sentences = [s.strip(" -*•；;。") for s in re.split(r"[。！？!?；;\n]+", text or "") if s.strip()]
        out: list[str] = []
        for sentence in sentences:
            if not re.search(pattern, sentence, re.I):
                continue
            if any(x in sentence for x in ("证据不足", "未覆盖", "无法确认", "不做推断")):
                continue
            sentence = re.sub(r"\s+", " ", sentence)
            sentence = re.sub(r"\*\*|#+|\[[^\]]+\]", "", sentence).strip()
            if sentence and sentence not in out:
                out.append(sentence)
        return out[:4]

    @staticmethod
    def _compact_bullet(text: str, limit: int = 28) -> str:
        text = re.sub(r"^[\d一二三四五六七八九十]+[、.)]\s*", "", str(text or "")).strip()
        text = re.sub(r"^(?:X5 Pro|X3 Pro|X5 LAMY|X3 LAMY|Air3|Air2 Pro|Air2|X5|X3|T2)\s*[：:，,、-]*", "", text, flags=re.I)
        text = text.strip(" 。；;")
        return (text[:limit] + "…") if len(text) > limit else text

    def _model_card(self, model: str, ctx: RequestContext, fallback_points: list[str]) -> dict[str, Any]:
        text = self._positive_product_text(ctx)
        sentences = self._sentences_for_model(model, text)
        blob = "\n".join(sentences + fallback_points)
        feature_bank = [
            ("会议录音转写", ("录音", "转写", "会议")),
            ("AI 摘要与纪要整理", ("AI", "摘要", "纪要", "整理")),
            ("手写笔记与文档批注", ("手写", "笔记", "批注", "阅读")),
            ("资料处理与内容改写", ("文档", "资料", "改写", "处理")),
            ("适合高频办公与会议场景", ("办公", "会议", "商务")),
            ("适合阅读学习和日常记录", ("阅读", "学习", "日常", "记录")),
            ("便携移动办公", ("便携", "轻薄", "移动", "外出")),
        ]
        bullets: list[str] = []
        for sentence in sentences:
            bullet = self._compact_bullet(sentence)
            if bullet and bullet not in bullets:
                bullets.append(bullet)
            if len(bullets) >= 3:
                break
        for label, keys in feature_bank:
            if len(bullets) >= 3:
                break
            if any(k.lower() in blob.lower() for k in keys) and label not in bullets:
                bullets.append(label)
        while len(bullets) < 3:
            fallback = fallback_points[len(bullets) % max(1, len(fallback_points))] if fallback_points else "以知识库已核验功能为准"
            bullet = self._compact_bullet(fallback)
            if bullet not in bullets:
                bullets.append(bullet)
            else:
                bullets.append("未覆盖参数不做推断")
        subtitle = "功能定位与适用场景"
        if "Pro" in model:
            subtitle = "高阶会议与 AI 办公"
        elif "LAMY" in model:
            subtitle = "手写体验与专业记录"
        elif model in {"X3", "Air3", "Air2", "T2"}:
            subtitle = "日常记录与便携办公"
        narration = f"{model} 重点看{bullets[0]}，同时兼顾{bullets[1]}。{bullets[2]}，适合围绕这些核心问题做选型。"
        return {
            "title": model,
            "subtitle": subtitle,
            "narration": narration,
            "subtitle_text": subtitle,
            "bullets": bullets[:3],
            "visual_focus": f"画面突出 {model} 产品图，右侧同步展示功能要点。",
        }

    def _product_storyboard(self, ctx: RequestContext) -> list[dict[str, Any]]:
        source_text = self._positive_product_text(ctx)
        models = self._known_models(source_text)
        answer_points = self._strip_process_points(self._sentence_parts(ctx.answer, 8))
        function_points = answer_points or [
            "会议场景关注录音、转写和纪要整理",
            "阅读学习场景关注手写批注和墨水屏体验",
            "移动办公场景关注轻薄便携和续航表现",
            "AI 办公能力适合摘要、改写和内容整理",
        ]
        scenes: list[dict[str, Any]] = [
            {
                "title": "全系列概览",
                "subtitle": "先看版本，再看场景",
                "narration": "这段演示聚焦图中讯飞智能办公本的版本定位、核心功能和选型要点。",
                "subtitle_text": "办公本版本概览",
                "bullets": [
                    "会议记录、手写阅读、AI 办公",
                    "按旗舰、高阶、标准、便携区分",
                    "只讲知识库和图片中可核验内容",
                ],
                "visual_focus": "展示用户上传产品图或筛选参考图，叠加各版本定位标签。",
            }
        ]
        for model in models[:5]:
            scenes.append(self._model_card(model, ctx, function_points))
        scenes.append(
            {
                "title": "选型建议",
                "subtitle": "按核心使用场景选择",
                "narration": "如果主要用于会议和访谈，优先关注录音转写、纪要和 AI 整理；如果用于阅读学习，重点看手写批注和资料管理；外出办公则关注便携和续航。",
                "subtitle_text": "场景化选择",
                "bullets": [
                    "重会议：录音转写、纪要、摘要",
                    "重阅读：手写、批注、资料整理",
                    "重移动：轻薄、续航、快速记录",
                ],
                "visual_focus": "用三列卡片对比会议、学习、移动办公场景的优先版本。",
            }
        )
        scenes.append(
            {
                "title": "证据边界",
                "subtitle": "未覆盖内容不补写",
                "narration": "未被资料覆盖的参数、价格和版本差异不做推断，最终介绍以知识库、图片识别和已审核证据为准。",
                "subtitle_text": "证据锁定",
                "bullets": [
                    "不编造未覆盖参数",
                    "不讲视频生成流程",
                    "回答用户真正关心的办公本功能",
                ],
                "visual_focus": "展示简洁证据提示和已确认功能清单，不展示内部流程。",
            }
        )
        return scenes[:7]

    def _build_narration_script(self, ctx: RequestContext) -> str:
        scenes = self._product_storyboard(ctx)
        script = "。".join([str(s.get("narration") or "").strip("。 ") for s in scenes if s.get("narration")])
        return re.sub(r"\s+", " ", script).strip("。 ") + "。"

    def _build_storyboard(self, ctx: RequestContext, narration_script: str) -> list[dict[str, Any]]:
        return self._product_storyboard(ctx)


class SupervisorAgent:
    name = "多 Agent 协作与治理专家"

    def __init__(self) -> None:
        self.perception = PerceptionAgent()
        self.retrieval = RetrievalAgent()
        self.evidence = EvidenceAgent()
        self.answer = AnswerAgent()
        self.visual = VisualAgent()
        self.media = MediaAgent()

    @staticmethod
    def status(agent: Any, status: str, detail: str = "", **extra: Any) -> dict[str, Any]:
        return {
            "event": "agent_status",
            "data": {
                "agent": agent.name,
                "status": status,
                "detail": detail,
                "ts": round(time.time(), 3),
                **extra,
            },
        }
