"""Action / Tools：可执行工具集合。"""
from __future__ import annotations

import re
from typing import Any

from .hallucination import check_hallucination
from .knowledge_base import KnowledgeBaseService
from .memory import UserMemory
from .profile import DEFAULT_PROFILE
from .answer_style import ANSWER_STRUCTURE_RULES, CORE_FOCUS_RULES

_HTML_TAG_RE = re.compile(
    r"</?(?:table|thead|tbody|tfoot|tr|td|th|p|div|span|br|ul|ol|li|h[1-6]|img|a|strong|em|b|i)[^>]*>",
    re.I,
)

_CHAT_REPLIES = [
    "你好！我是讯飞星火智能办公本小助手，可以问我电磁笔、续航、投屏、录音转写等产品问题。",
    "不客气～有办公本使用或故障排查问题随时问我。",
    "我是面向讯飞智能办公本的产品助理，擅长手册指导与规格答疑。直接描述你的设备问题即可。",
]


def _plain_text(text: str, max_len: int = 220) -> str:
    """去掉 MinerU 残留 HTML，压缩空白，便于展示。"""
    s = _HTML_TAG_RE.sub(" ", text or "")
    s = re.sub(r"&nbsp;?", " ", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_len:
        s = s[:max_len] + "..."
    return s


class ActionToolkit:
    def __init__(self, kb: KnowledgeBaseService | None = None, memory: UserMemory | None = None):
        self.kb = kb or KnowledgeBaseService()
        self.memory = memory or UserMemory()

    def initialize(self, user_id: str) -> dict[str, Any]:
        self.memory.ensure_user(user_id)
        kb_info = self.kb.initialize(warm_model=True)
        stats = self.memory.get_stats(user_id)
        ok = bool(kb_info.get("ok", True))
        msg = (
            f"[OK] 助手初始化成功！\n"
            f"- 用户：`{user_id}`\n"
            f"- 角色：{DEFAULT_PROFILE.name}\n"
            f"- 知识库：{kb_info.get('message', '')}\n"
            f"- 当前统计：问答 {stats.get('qa_count', 0)} 次，笔记 {stats.get('note_count', 0)} 条"
        )
        return {"ok": ok, "message": msg, "stats": stats, "kb": kb_info}

    def load_documents(self, user_id: str, files: list[str], meta: dict | None = None) -> dict[str, Any]:
        result = self.kb.ingest_files(files, skip_download=True, meta=meta)
        stats = self.memory.get_stats(user_id)
        stats["doc_count"] = result.get("doc_count", 0)
        stats["chunk_count"] = result.get("chunk_count", 0)
        stats["last_load_seconds"] = result.get("elapsed_sec", 0.0)
        import json
        from datetime import datetime

        path = self.memory._user_dir(user_id) / "stats.json"
        stats["last_active"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        path.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
        return result

    def search_knowledge(self, query: str, top_k: int = 5) -> list[dict[str, Any]]:
        return self.kb.search(query, top_k=top_k)

    def chat_reply(
        self,
        user_id: str,
        query: str,
        *,
        session_id: str | None = None,
        persist: bool = True,
    ) -> dict[str, Any]:
        """闲聊短路：不走 RAG。"""
        q = (query or "").strip()
        if re.search(r"谢谢|多谢|感谢", q):
            answer = _CHAT_REPLIES[1]
        elif re.search(r"你是谁|你叫什么|能做什么", q):
            answer = _CHAT_REPLIES[2]
        else:
            answer = _CHAT_REPLIES[0]
        if persist:
            self.memory.append_chat(user_id, "user", q, session_id=session_id)
            self.memory.append_chat(user_id, "assistant", answer, session_id=session_id)
        return {
            "ok": True,
            "query": q,
            "answer": answer,
            "raw_answer": answer,
            "hits": [],
            "retrieval": {"answer_model": "chat-shortcircuit", "recall_lists": 0},
            "evidence_markdown": "_闲聊短路，未检索知识库_",
            "hallucination": {"ok": True, "skipped": True},
        }

    def answer_question(self, user_id: str, query: str, top_k: int = 5) -> dict[str, Any]:
        history_text = self.memory.format_history_for_prompt(user_id)
        result = self.kb.search_with_debug(query, top_k=top_k, history_text=history_text)
        hits = result.get("hits") or []
        debug = result.get("debug") or {}
        answer = self._compose_answer(
            query, hits, retrieval_debug=debug, history_text=history_text
        )
        hall = check_hallucination(answer, hits)
        if hall.get("patched_answer"):
            answer = hall["patched_answer"]
        debug["hallucination"] = {
            "ok": hall.get("ok", True),
            "risk_spans": hall.get("risk_spans") or [],
            "note": hall.get("note") or "",
        }

        self.memory.append_chat(user_id, "user", query)
        self.memory.append_chat(
            user_id,
            "assistant",
            answer,
            meta={"hit_count": len(hits), "rewrite": debug.get("rewrite")},
        )
        self.memory.touch(user_id, qa_count=1)
        return {
            "ok": True,
            "query": query,
            "answer": answer,
            "hits": hits,
            "retrieval": debug,
            "evidence_markdown": self._format_evidence(hits),
            "hallucination": debug["hallucination"],
        }

    def save_note(self, user_id: str, content: str) -> dict[str, Any]:
        if not content.strip():
            return {"ok": False, "message": "笔记内容为空"}
        data = self.memory.add_note(user_id, content)
        return {"ok": True, "message": "笔记已保存", **data}

    def get_stats(self, user_id: str) -> dict[str, Any]:
        stats = self.memory.get_stats(user_id)
        kb_status = self.kb.status()
        return {
            "ok": True,
            "stats": stats,
            "kb_status": kb_status,
            "message": self._format_stats(user_id, stats, kb_status),
        }

    def list_notes(self, user_id: str) -> dict[str, Any]:
        notes = self.memory.list_notes(user_id)
        if not notes:
            return {"ok": True, "message": "暂无笔记", "notes": []}
        lines = [f"- [{n.get('ts', '')}] {n.get('content', '')}" for n in notes]
        return {"ok": True, "message": "\n".join(lines), "notes": notes}

    def _build_answer_messages(
        self,
        query: str,
        hits: list[dict[str, Any]],
        *,
        retrieval_debug: dict[str, Any] | None = None,
        history_text: str = "",
    ) -> list[dict[str, str]]:
        kb_hits: list[dict[str, Any]] = []
        web_hits: list[dict[str, Any]] = []
        for h in hits or []:
            st = (h.get("source_type") or "kb").lower()
            if st in ("bing", "baidu", "web"):
                web_hits.append(h)
            else:
                kb_hits.append(h)

        parts: list[str] = []
        for i, h in enumerate(kb_hits[:6], 1):
            parts.append(
                f"[证据{i}] 来源={PathName(h.get('source') or h.get('url'))} "
                f"章节={h.get('heading_path') or '无'}\n"
                f"{(h.get('text') or '')[:900]}"
            )
        for i, h in enumerate(web_hits[:6], 1):
            parts.append(
                f"[搜索{i}] 网页标题={h.get('heading_path') or '无'} "
                f"网址={h.get('url') or h.get('source') or '无'}\n"
                f"{(h.get('text') or '')[:900]}"
            )
        evidence = "\n\n".join(parts)
        rewrite = (retrieval_debug or {}).get("rewrite") or query
        history_block = (
            f"滑动窗口历史对话：\n{history_text}\n\n" if history_text else ""
        )
        has_web = bool(web_hits)
        has_kb = bool(kb_hits)
        drop_kb = bool((retrieval_debug or {}).get("drop_kb"))
        if retrieval_debug is not None:
            retrieval_debug["answer_kb_count"] = len(kb_hits)
            retrieval_debug["answer_web_count"] = len(web_hits)
            retrieval_debug["answer_has_web_search"] = has_web

        web_rules = ""
        if has_web and (drop_kb or not has_kb):
            web_rules = (
                f"\n【重要：本次以百度搜索为主作答，共 {len(web_hits)} 条网页摘要】\n"
                "知识库未覆盖用户询问的设备/产品（或已丢弃跑题知识库命中）。\n"
                "- 必须依据 [搜索N] 介绍用户询问的目标产品本身；\n"
                "- 禁止用办公本、电磁笔等无关产品内容冒充回答；\n"
                "- 不得输出知识库未收录设备时的「办公本翻译功能」等旁支硬凑；\n"
                "- 「主要依据来源」中知识库写「无」，搜索列出网页标题/网址；\n"
                "- 搜索仍不足时，在不确定说明中如实说明，勿编造型号参数。\n"
            )
        elif has_web and has_kb:
            web_rules = (
                f"\n【重要：已启用百度搜索补证，共 {len(web_hits)} 条网页摘要】\n"
                "必须把知识库证据与搜索摘要交叉比对后综合作答：\n"
                "- 优先采用能直接回答用户核心诉求的搜索信息，写入正文并标注 [搜索N]；\n"
                "- 不得只用知识库旁支内容而忽略搜索中对准核心问题的要点；\n"
                "- 知识库与搜索冲突时，写清差异并分别标注 [证据N]/[搜索N]；\n"
                "- 「主要依据来源」中必须同时列出知识库章节与搜索网页标题/网址；\n"
                "- 不要声称「未检索到」若搜索摘要中已有相关信息。\n"
            )
        else:
            web_rules = "\n当前仅有知识库证据，请仅依据 [证据N] 作答；不得引入证据外产品信息。\n"

        user_prompt = (
            f"{history_block}"
            f"用户原问题：{query}\n"
            f"检索查询（已重写）：{rewrite}\n"
            f"{web_rules}\n"
            f"{CORE_FOCUS_RULES}\n"
            f"请围绕用户核心诉求作答；禁止编造证据中不存在的信息。\n"
            f"{ANSWER_STRUCTURE_RULES}\n"
            f"检索证据：\n{evidence or '（暂无证据）'}"
        )
        return [
            {"role": "system", "content": DEFAULT_PROFILE.system_prompt()},
            {"role": "user", "content": user_prompt},
        ]

    def _extractive_fallback(self, query: str, hits: list[dict[str, Any]]) -> str:
        parts = [f"针对问题「{query}」，根据知识库证据整理如下：\n"]
        for i, h in enumerate(hits[:3], 1):
            heading = _plain_text(h.get("heading_path") or "（无标题）", 80)
            source = PathName(h.get("source", ""))
            text = _plain_text(h.get("text") or "", 220)
            parts.append(f"{i}. 【{heading}】（来源：{source}）\n   {text}")
        parts.append("\n（DeepSeek 暂不可用，已使用抽取式回答）")
        return "\n".join(parts)

    def iter_answer_tokens(
        self,
        query: str,
        hits: list[dict[str, Any]],
        *,
        retrieval_debug: dict[str, Any] | None = None,
        history_text: str = "",
    ):
        """流式产出答案文本增量（兼容旧调用，自动剥离 <think> 块）。"""
        for kind, text in self.iter_answer_events(
            query, hits, retrieval_debug=retrieval_debug, history_text=history_text
        ):
            if kind == "answer" and text:
                yield text

    def iter_answer_events(
        self,
        query: str,
        hits: list[dict[str, Any]],
        *,
        retrieval_debug: dict[str, Any] | None = None,
        history_text: str = "",
    ):
        """流式产出 (kind, text)：kind 为 reasoning | answer。

        模型先在 <think> 中思考，再对证据做总结与格式化输出。
        """
        if not hits:
            yield (
                "answer",
                "未检索到与该问题直接相关的材料（知识库与外搜均无可用证据）。"
                "请换个问法，或检查是否已配置外搜后重试。",
            )
            return
        try:
            from src.llm.deepseek import DeepSeekError, chat_stream
            import config as _cfg
        except Exception:  # noqa: BLE001
            yield ("answer", self._extractive_fallback(query, hits))
            return

        messages = self._build_answer_messages(
            query, hits, retrieval_debug=retrieval_debug, history_text=history_text
        )
        try:
            for kind, text in _stream_think_then_answer(
                chat_stream(messages, temperature=0.2, max_tokens=1400)
            ):
                yield (kind, text)
            if retrieval_debug is not None:
                retrieval_debug["answer_model"] = _cfg.DEEPSEEK_MODEL
                retrieval_debug["answer_llm"] = True
                retrieval_debug["llm_think_first"] = True
        except DeepSeekError as exc:
            print(f"[Answer] DeepSeek 流式失败，降级抽取：{exc}")
            if retrieval_debug is not None:
                retrieval_debug["answer_llm"] = False
                retrieval_debug["answer_error"] = str(exc)
            yield ("answer", self._extractive_fallback(query, hits))

    def _compose_answer(
        self,
        query: str,
        hits: list[dict[str, Any]],
        *,
        retrieval_debug: dict[str, Any] | None = None,
        history_text: str = "",
    ) -> str:
        if not hits:
            return (
                "未在知识库中检索到相关内容。请先在知识库加载办公本说明书或全套资料后重试。"
            )
        buf: list[str] = []
        for piece in self.iter_answer_tokens(
            query, hits, retrieval_debug=retrieval_debug, history_text=history_text
        ):
            buf.append(piece)
        text = "".join(buf).strip()
        if text:
            return text
        return self._extractive_fallback(query, hits)

    def _deepseek_answer(
        self,
        query: str,
        hits: list[dict[str, Any]],
        *,
        retrieval_debug: dict[str, Any] | None = None,
        history_text: str = "",
    ) -> str | None:
        try:
            from src.llm.deepseek import DeepSeekError, chat
            import config as _cfg
        except Exception:  # noqa: BLE001
            return None

        messages = self._build_answer_messages(
            query, hits, retrieval_debug=retrieval_debug, history_text=history_text
        )
        try:
            text = chat(messages, temperature=0.2, max_tokens=1200)
            if retrieval_debug is not None:
                retrieval_debug["answer_model"] = _cfg.DEEPSEEK_MODEL
                retrieval_debug["answer_llm"] = True
            return text
        except DeepSeekError as exc:
            print(f"[Answer] DeepSeek 作答失败，降级抽取：{exc}")
            if retrieval_debug is not None:
                retrieval_debug["answer_llm"] = False
                retrieval_debug["answer_error"] = str(exc)
            return None

    def _format_evidence(self, hits: list[dict[str, Any]]) -> str:
        if not hits:
            return "_暂无检索依据_"
        lines = []
        for i, h in enumerate(hits, 1):
            score = h.get("rerank_score", h.get("rrf_score", h.get("score")))
            score_s = f"{score:.4f}" if isinstance(score, (int, float)) else str(score)
            st = (h.get("source_type") or "kb").lower()
            if st == "image" or h.get("modality") == "image":
                from src.image_assets import image_api_url

                path = h.get("image_path") or ""
                url = h.get("image_url") or (image_api_url(path) if path else "")
                caption = _plain_text(h.get("caption") or h.get("text") or "", 200)
                img_md = f"![手册配图]({url})" if url else ""
                lines.append(
                    f"**[{i}·图]** score={score_s}  \n"
                    f"- 来源：`{PathName(h.get('source', ''))}`  \n"
                    f"- 章节：{h.get('heading_path') or '(无)'}  \n"
                    f"- 图注：{caption}  \n"
                    f"{img_md}"
                )
            else:
                lines.append(
                    f"**[{i}]** score={score_s}  \n"
                    f"- 来源：`{PathName(h.get('source', ''))}`  \n"
                    f"- 章节：{h.get('heading_path') or '(无)'}  \n"
                    f"- 片段：{_plain_text(h.get('text') or '', 300)}"
                )
        return "\n\n".join(lines)

    def _format_stats(self, user_id: str, stats: dict, kb_status: dict) -> str:
        return (
            f"### 学习统计（`{user_id}`）\n\n"
            f"- 知识库 Markdown 文档数：{kb_status.get('markdown_count', 0)}\n"
            f"- 知识切片数：{kb_status.get('chunk_count', 0)}\n"
            f"- 问答次数：{stats.get('qa_count', 0)}\n"
            f"- 笔记条数：{stats.get('note_count', 0)}\n"
            f"- 最近文档加载耗时：{stats.get('last_load_seconds', 0)} 秒\n"
            f"- 最近活跃：{stats.get('last_active', '-')}\n"
        )


def PathName(source: str) -> str:
    from pathlib import Path

    try:
        return Path(source).name
    except Exception:
        return source or "-"


def _stream_think_then_answer(token_iter):
    """从模型流中拆分 <think>…</think> 与正式答案。

    yield ("reasoning", text) / ("answer", text)
    若模型未输出 think 标签，全部视为 answer。
    """
    buf = ""
    mode = "pre"  # pre | think | answer
    open_tag = "<think>"
    close_tag = "</think>"

    for piece in token_iter:
        if not piece:
            continue
        buf += piece
        while buf:
            if mode == "pre":
                stripped = buf.lstrip()
                lead_ws_len = len(buf) - len(stripped)
                if stripped.startswith(open_tag):
                    buf = stripped[len(open_tag) :]
                    mode = "think"
                    continue
                idx = stripped.find(open_tag)
                if idx >= 0:
                    before = stripped[:idx]
                    if before.strip():
                        yield ("answer", before)
                    buf = stripped[idx + len(open_tag) :]
                    mode = "think"
                    continue
                # 半截开标签：继续等；否则把确定部分当答案
                lower = stripped.lower()
                if any(open_tag.startswith(lower[:k]) for k in range(1, len(open_tag)) if len(lower) >= k):
                    # 可能是 < / <t / <th ... 前缀
                    if len(stripped) < len(open_tag):
                        buf = (" " * lead_ws_len) + stripped if lead_ws_len else stripped
                        break
                # 已有足够非标签文本 → 进入 answer
                if len(stripped) >= 12 or (stripped and not stripped.startswith("<")):
                    yield ("answer", buf)
                    buf = ""
                    mode = "answer"
                break

            if mode == "think":
                j = buf.find(close_tag)
                if j < 0:
                    keep = len(close_tag) - 1
                    if len(buf) > keep:
                        ready, buf = buf[:-keep], buf[-keep:]
                        if ready:
                            yield ("reasoning", ready)
                    break
                if j > 0:
                    yield ("reasoning", buf[:j])
                buf = buf[j + len(close_tag) :].lstrip("\n")
                mode = "answer"
                continue

            # mode == answer
            yield ("answer", buf)
            buf = ""
            break

    if buf.strip():
        if mode == "think":
            yield ("reasoning", buf)
        else:
            yield ("answer", buf)