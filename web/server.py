"""
讯飞星火智能硬件助理 — Web 后端
启动：python -m web.server
"""
from __future__ import annotations

import hashlib
import shutil
import sys
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from assistant.multi_agent import MultiAgentOfficeBookAgent
from assistant.multi_agent.media_jobs import media_jobs
from assistant.multi_agent.providers import TTSProvider
from assistant.multi_agent.security import resolve_chat_attachments
from src import ingest_progress as progress
from web.kb_catalog import catalog

try:
    from fastapi import FastAPI, File, Form, UploadFile, Query, Request
    from fastapi.responses import FileResponse, StreamingResponse
    from fastapi.staticfiles import StaticFiles
    from pydantic import BaseModel, Field
except ImportError as exc:  # pragma: no cover
    raise SystemExit("请安装依赖：pip install fastapi uvicorn python-multipart") from exc

STATIC_DIR = Path(__file__).resolve().parent / "static"
agent = MultiAgentOfficeBookAgent()
app = FastAPI(title="讯飞星火智能硬件助理", version="2.0")
_ingest_lock = threading.Lock()


@app.on_event("startup")
def _warm_kb_cache() -> None:
    """启动时预热知识目录与 BGE，避免首次检索冷启动卡顿。"""

    def _run() -> None:
        try:
            st = catalog.list_articles(page=1, page_size=1)
            print(f"[KB] 目录预热完成: {st['total']} 条卡片")
        except Exception as exc:  # noqa: BLE001
            print(f"[KB] 目录预热失败: {exc}")
        try:
            from src.embedding import encode_queries

            encode_queries(["预热"])
            print("[KB] BGE 模型预热完成")
        except Exception as exc:  # noqa: BLE001
            print(f"[KB] BGE 预热失败: {exc}")

    threading.Thread(target=_run, daemon=True).start()


class ChatReq(BaseModel):
    user_id: str = "web_user"
    query: str
    top_k: int = 5
    session_id: str | None = None
    token: str | None = None
    attachments: list[dict[str, Any]] = Field(default_factory=list)
    output_modes: list[str] = Field(default_factory=lambda: ["text"])


class NoteReq(BaseModel):
    user_id: str = "web_user"
    content: str


class MediaTTSReq(BaseModel):
    text: str


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health():
    st = catalog.list_articles(page=1, page_size=1)
    return {
        "ok": True,
        "name": "讯飞星火智能硬件助理",
        "collection": config.COLLECTION_NAME,
        "image_collection": getattr(config, "IMAGE_COLLECTION_NAME", ""),
        "model": config.BGE_MODEL_ID,
        "chunk_count": st["total"],
        "endpoints": {
            "chat": "/api/chat",
            "chat_stream": "/api/chat/stream",
            "assets": "/api/assets/{path}",
        },
    }


def _safe_asset_path(rel: str) -> Path | None:
    """仅允许访问 data/assets 下文件，防止路径穿越。"""
    raw = (rel or "").replace("\\", "/").lstrip("/")
    if ".." in raw.split("/"):
        return None
    base = config.ASSETS_DIR.resolve()
    # 支持 /api/assets/images/... 与遗留 data/assets/...
    if raw.startswith("data/assets/"):
        raw = raw[len("data/assets/") :]
    candidate = (base / raw).resolve()
    try:
        candidate.relative_to(base)
    except ValueError:
        return None
    if candidate.is_file():
        return candidate
    return None


@app.get("/api/assets/{asset_path:path}")
def serve_asset(asset_path: str):
    """操作手册插图等静态资产（受控目录）。"""
    path = _safe_asset_path(asset_path)
    if path is None:
        from fastapi.responses import JSONResponse

        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    return FileResponse(path)


# ---------- 智能助手 ----------
@app.post("/api/chat")
def chat(req: ChatReq):
    result = agent.ask(
        req.user_id,
        req.query,
        top_k=req.top_k,
        session_id=req.session_id,
        token=req.token,
        attachments=resolve_chat_attachments(req.attachments),
        output_modes=req.output_modes,
    )
    return {
        "ok": bool(result.get("ok", True)),
        "answer": result.get("answer"),
        "hits": result.get("hits") or [],
        "sources": result.get("sources") or [],
        "retrieval": result.get("retrieval") or {},
        "thinking": result.get("thinking") or {},
        "evidence_markdown": result.get("evidence_markdown"),
        "plan_thought": result.get("plan_thought"),
        "cache_hit": bool(result.get("cache_hit")),
        "elapsed_ms": result.get("elapsed_ms"),
        "intent": result.get("intent") or {},
        "pipeline_mode": result.get("pipeline_mode"),
        "trace_id": result.get("trace_id"),
        "awaiting_clarify": bool(result.get("awaiting_clarify")),
        "clarify_options": result.get("clarify_options") or [],
        "clarify_kind": result.get("clarify_kind") or "",
        "debug": result.get("debug") or {},
        "artifacts": result.get("artifacts") or [],
        "media_jobs": result.get("media_jobs") or [],
        "warnings": result.get("warnings") or [],
        "multimodal": result.get("multimodal") or {},
        "quality_review": result.get("quality_review") or {},
    }


@app.post("/api/chat/stream")
def chat_stream(req: ChatReq):
    """SSE：流式推送思考过程与答案增量。"""
    import json

    def event_gen():
        try:
            for item in agent.ask_stream(
                req.user_id,
                req.query,
                top_k=req.top_k,
                session_id=req.session_id,
                token=req.token,
                attachments=resolve_chat_attachments(req.attachments),
                output_modes=req.output_modes,
            ):
                name = item.get("event") or "message"
                payload = item.get("data") if "data" in item else item
                body = json.dumps(payload, ensure_ascii=False, default=str)
                yield f"event: {name}\ndata: {body}\n\n"
        except Exception as exc:  # noqa: BLE001
            err = json.dumps({"ok": False, "answer": f"流式异常：{exc}"}, ensure_ascii=False)
            yield f"event: error\ndata: {err}\n\n"
            yield f"event: final\ndata: {err}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/chat/upload")
@app.post("/api/chat/uploads")
async def chat_uploads(files: list[UploadFile] = File(...)):
    """Upload validated chat images first; chat requests reference returned attachment records."""
    from fastapi.responses import JSONResponse
    from PIL import Image

    max_files = 1
    if not files or len(files) > max_files:
        return JSONResponse(
            {"ok": False, "error": f"每次最多上传 {max_files} 张图片"},
            status_code=400,
        )
    config.ensure_dirs()
    allowed = {".png", ".jpg", ".jpeg", ".webp"}
    attachments: list[dict[str, Any]] = []
    for upload in files:
        suffix = Path(upload.filename or "").suffix.lower()
        if suffix not in allowed:
            return JSONResponse({"ok": False, "error": f"不支持的图片类型：{suffix or '未知'}"}, status_code=415)
        data = await upload.read(config.MAX_CHAT_IMAGE_BYTES + 1)
        if len(data) > config.MAX_CHAT_IMAGE_BYTES:
            return JSONResponse({"ok": False, "error": f"图片超过 {config.MAX_CHAT_IMAGE_BYTES // 1024 // 1024}MB"}, status_code=413)
        digest = hashlib.sha256(data).hexdigest()
        attachment_id = uuid.uuid4().hex
        target = config.CHAT_UPLOAD_DIR / f"{attachment_id}{suffix}"
        target.write_bytes(data)
        try:
            with Image.open(target) as image:
                image.verify()
        except Exception:
            target.unlink(missing_ok=True)
            return JSONResponse({"ok": False, "error": f"图片文件损坏：{upload.filename}"}, status_code=400)
        rel = target.relative_to(config.ASSETS_DIR).as_posix()
        attachments.append(
            {
                "attachment_id": attachment_id,
                "name": Path(upload.filename or target.name).name,
                "path": str(target),
                "mime_type": upload.content_type or f"image/{suffix.lstrip('.')}",
                "size": len(data),
                "sha256": digest,
                "url": f"/api/assets/{rel}",
            }
        )
    return {"ok": True, "attachments": attachments}


@app.get("/api/media/jobs/{job_id}")
def media_job(job_id: str):
    from fastapi.responses import JSONResponse

    if not job_id.isalnum() or len(job_id) > 64:
        return JSONResponse({"ok": False, "error": "invalid job id"}, status_code=400)
    data = media_jobs.get(job_id)
    if data is None:
        return JSONResponse({"ok": False, "error": "job not found"}, status_code=404)
    return {"ok": True, **data}


@app.get("/api/media/files/{media_path:path}")
def media_file(media_path: str):
    raw = (media_path or "").replace("\\", "/").lstrip("/")
    if ".." in raw.split("/"):
        from fastapi.responses import JSONResponse

        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    base = (config.ROOT / "data").resolve()
    candidate = (base / raw).resolve()
    try:
        candidate.relative_to(base)
    except ValueError:
        candidate = Path("")
    if not candidate.is_file() or candidate.suffix.lower() not in {".mp4", ".webm", ".vtt", ".srt"}:
        from fastapi.responses import JSONResponse

        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    return FileResponse(candidate)


@app.post("/api/media/tts")
def media_tts(req: MediaTTSReq):
    from fastapi.responses import JSONResponse

    text = (req.text or "").strip()
    if not text:
        return JSONResponse({"ok": False, "error": "缺少播报文本"}, status_code=400)
    config.ensure_dirs()
    output_dir = config.GENERATED_ASSETS_DIR / "tts_actions"
    try:
        result = TTSProvider().synthesize(text[:8000], output_dir)
    except Exception as exc:  # noqa: BLE001
        result = {"ok": False, "reason": str(exc)}
    if not result.get("ok"):
        return JSONResponse({"ok": False, "error": result.get("reason") or "语音生成失败"}, status_code=400)
    path = Path(str(result["path"]))
    try:
        rel = path.resolve().relative_to(config.ASSETS_DIR.resolve()).as_posix()
    except ValueError:
        return JSONResponse({"ok": False, "error": "语音文件不在受控资源目录"}, status_code=500)
    url = f"/api/assets/{rel}"
    return {
        "ok": True,
        "url": url,
        "artifact": {
            "type": "audio",
            "status": "ready",
            "title": "语音播放",
            "url": url,
            "mime_type": "audio/mpeg" if path.suffix.lower() == ".mp3" else "audio/wav",
            "provider": str(result.get("provider") or getattr(config, "TTS_MODEL", "Qwen3-TTS")),
        },
    }


@app.post("/api/assistant/init")
def assistant_init(user_id: str = "web_user"):
    return agent.initialize(user_id)


# ---------- 知识库 ----------
@app.get("/api/kb/meta")
def kb_meta():
    cats = catalog.categories()
    sources = sorted(
        {
            str(r.get("source") or "").strip()
            for r in catalog._refresh()
            if (r.get("source") or "").strip()
        }
    )
    md_names: list[str] = []
    try:
        from src.parse_mineru import find_markdown_files

        md_names = [p.name for p in find_markdown_files(config.MARKDOWN_DIR)]
    except Exception:  # noqa: BLE001
        md_names = []
    return {
        "ok": True,
        "total": cats["total"],
        "categories": cats["categories"],
        "hot_subs": cats["hot_subs"],
        "tags": catalog.hot_tags(),
        "sources": sources,
        "markdown_files": md_names,
        "pipeline": {
            "steps": [
                {"name": "MinerU → Markdown", "status": "ready"},
                {"name": "智能切块", "status": f"{cats['total']} 块"},
                {"name": "BGE 向量化", "status": f"{config.BGE_DIM} 维"},
                {"name": "Milvus 入库", "status": f"{config.COLLECTION_NAME}"},
            ]
        },
    }


def _vector_boost_ids(query: str, top_k: int = 16) -> list[str]:
    """轻量向量召回（仅 BGE 编码 + Milvus），供知识园地智能检索使用。"""
    from src.embedding import encode_queries
    from src.milvus_store import search as milvus_search

    vec = encode_queries([query.strip()])[0]
    hits = milvus_search(vec, top_k=top_k)
    ids: list[str] = []
    seen: set[str] = set()
    for h in hits:
        cid = str(h.get("chunk_id") or h.get("id") or "").strip()
        if cid and cid not in seen:
            seen.add(cid)
            ids.append(cid)
    return ids


@app.get("/api/kb/articles")
def kb_articles(
    category: str = "all",
    q: str = "",
    sort: str = "latest",
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=50),
    mode: str = Query("keyword", pattern="^(keyword|semantic)$"),
):
    boost_ids: list[str] = []
    if q.strip() and mode == "semantic":
        try:
            boost_ids = _vector_boost_ids(q.strip(), top_k=16)
        except Exception as exc:  # noqa: BLE001
            print(f"[KB] 轻量向量召回失败，降级关键词: {exc}")
            boost_ids = []
    data = catalog.list_articles(
        category=category,
        q=q,
        sort=sort,
        page=page,
        page_size=page_size,
        boost_ids=boost_ids,
        boost_order=boost_ids if mode == "semantic" else None,
    )
    return {"ok": True, "mode": mode, "hybrid": bool(boost_ids), **data}


@app.get("/api/kb/articles/{article_id}")
def kb_article(article_id: str, user_id: str = "web_user"):
    item = catalog.get_article(article_id, user_id=user_id)
    if not item:
        return {"ok": False, "message": "未找到该知识条目"}
    return {"ok": True, "item": item}


@app.get("/api/kb/recent")
def kb_recent(user_id: str = "web_user"):
    return {"ok": True, "items": catalog.recent(user_id)}


@app.get("/api/kb/search")
def kb_vector_search(q: str, top_k: int = 8):
    """语义检索（走 Milvus + BGE）。"""
    if not q.strip():
        return {"ok": True, "hits": []}
    hits = agent.tools.search_knowledge(q, top_k=top_k)
    return {"ok": True, "hits": hits}


@app.get("/api/kb/ingest/status")
def kb_ingest_status():
    """实时创建进度（前端轮询）。"""
    return {"ok": True, **progress.get_status()}


@app.post("/api/kb/ingest")
async def kb_ingest(user_id: str = "web_user", files: list[UploadFile] = File(...)):
    """上传文档并跑通 MinerU→切块→BGE→Milvus 流水线。"""
    config.ensure_dirs()
    upload_dir = config.ROOT / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []
    for f in files:
        dest = upload_dir / f"{uuid.uuid4().hex[:8]}_{Path(f.filename or 'doc').name}"
        with dest.open("wb") as out:
            shutil.copyfileobj(f.file, out)
        saved.append(str(dest))
    if not _ingest_lock.acquire(blocking=False):
        return {"ok": False, "message": "已有入库任务进行中，请稍后再试"}
    try:
        result = agent.load_documents(user_id, saved)
        catalog._cache = None
        return {"ok": True, **result}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": str(exc)}
    finally:
        _ingest_lock.release()


@app.post("/api/kb/suggest")
async def kb_suggest(request: Request):
    """上传文件后自动识别标题 / 分类 / 标签 / 类型 / 正文预览，供弹窗填充。"""
    from web.doc_suggest import extract_text_preview, suggest_from_name

    form = await request.form()
    suggestions: list[dict] = []
    for key, value in form.multi_items():
        if key != "files":
            continue
        filename = getattr(value, "filename", None)
        if not filename:
            continue
        config.ensure_dirs()
        tmp = config.ROOT / "uploads" / f"_suggest_{uuid.uuid4().hex[:8]}_{Path(filename).name}"
        with tmp.open("wb") as out:
            shutil.copyfileobj(value.file, out)
        try:
            preview = extract_text_preview(tmp)
            sug = suggest_from_name(filename, preview)
            sug["filename"] = Path(filename).name
            suggestions.append(sug)
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass

    if not suggestions:
        return {"ok": False, "message": "未收到可识别的文件"}
    main = dict(suggestions[0])
    if len(suggestions) > 1:
        tag_set: list[str] = []
        for s in suggestions:
            for t in str(s.get("tags") or "").split(","):
                t = t.strip()
                if t and t not in tag_set:
                    tag_set.append(t)
        main["tags"] = ",".join(tag_set[:10])
    return {"ok": True, "suggestion": main, "items": suggestions}


@app.post("/api/kb/article")
async def kb_create_article(request: Request):
    """弹窗新建知识：后台增量入库，前端轮询 /api/kb/ingest/status 看真实进度。"""
    from web.doc_suggest import extract_text_preview, suggest_from_name

    form = await request.form()
    user_id = str(form.get("user_id") or "web_user")
    title = str(form.get("title") or "").strip()
    category = str(form.get("category") or "").strip()
    tags = str(form.get("tags") or "").strip()
    severity = str(form.get("severity") or "指南").strip()
    body = str(form.get("content") or "").strip()

    config.ensure_dirs()
    upload_dir = config.ROOT / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    uploaded: list[Path] = []
    for key, value in form.multi_items():
        if key != "files":
            continue
        filename = getattr(value, "filename", None)
        if not filename:
            continue
        dest = upload_dir / f"{uuid.uuid4().hex[:8]}_{Path(filename).name}"
        with dest.open("wb") as out:
            shutil.copyfileobj(value.file, out)
        uploaded.append(dest)

    if uploaded:
        preview = extract_text_preview(uploaded[0])
        auto = suggest_from_name(uploaded[0].name, preview)
        title = title or auto["title"]
        category = category or auto["category"]
        tags = tags or auto["tags"]
        severity = severity or auto["kind"]
        if not body:
            body = auto.get("content") or ""

    meta = {
        "title": title or "新知识条目",
        "category": category or "使用指南",
        "tags": tags or "手册",
        "severity": severity or "指南",
        "kind": severity or "指南",
        "content": body,
    }

    to_ingest: list[str] = [str(p) for p in uploaded]
    if body and not uploaded:
        md_path = upload_dir / f"{uuid.uuid4().hex[:8]}_{(title or '新知识')[:40]}.md"
        md_path.write_text(
            f"# {meta['title']}\n\n"
            f"> 分类：{meta['category']}  \n"
            f"> 类型：{meta['severity']}  \n"
            f"> 标签：{meta['tags']}  \n\n"
            f"{body}\n",
            encoding="utf-8",
        )
        to_ingest.append(str(md_path))

    if not to_ingest:
        return {"ok": False, "message": "请填写正文内容或拖拽上传文件"}

    if not _ingest_lock.acquire(blocking=False):
        return {"ok": False, "message": "已有入库任务进行中，请稍后再试"}

    progress.start([Path(p).name for p in to_ingest])

    def _job() -> None:
        try:
            agent.load_documents(user_id, to_ingest, meta=meta)
            catalog._cache = None
        except Exception as exc:  # noqa: BLE001
            # ingest_files 内部已 finish(failed)；此处兜底
            st = progress.get_status()
            if st.get("running"):
                progress.finish(ok=False, message="入库失败", detail=str(exc), error=str(exc))
        finally:
            _ingest_lock.release()

    threading.Thread(target=_job, daemon=True, name="kb-ingest").start()
    return {
        "ok": True,
        "accepted": True,
        "message": "已开始创建，正在后台执行检索流水线",
        "suggestion": meta,
    }


# ---------- 硬件设备 ----------
@app.get("/api/devices")
def devices():
    return {
        "ok": True,
        "items": [
            {
                "id": "x5-pro",
                "name": "讯飞智能办公本 X5 Pro",
                "tag": "旗舰",
                "price": "约 5599 元",
                "highlights": ["本地端侧星火", "4G 全网通", "800 万扫描镜头", "8 麦阵列"],
                "status": "在册",
            },
            {
                "id": "x3-pro",
                "name": "讯飞智能办公本 X3 Pro",
                "tag": "主力",
                "price": "约 4299 元",
                "highlights": ["性价比主力", "会议转写", "电磁笔手写", "Wi-Fi"],
                "status": "在册",
            },
            {
                "id": "x3",
                "name": "讯飞智能办公本 X3",
                "tag": "入门",
                "price": "入门款",
                "highlights": ["基础手写阅读", "轻办公", "云端 AI"],
                "status": "在册",
            },
            {
                "id": "t2",
                "name": "智能办公本 T2",
                "tag": "手册",
                "price": "培训样例",
                "highlights": ["T2 使用说明书已入库", "电源/电磁笔/笔记", "170+ 切片"],
                "status": "语料就绪",
            },
        ],
    }


# ---------- 系统设置 / 笔记 ----------
@app.get("/api/settings")
def settings():
    return {
        "ok": True,
        "settings": {
            "collection": config.COLLECTION_NAME,
            "embedding_model": config.BGE_MODEL_ID,
            "embedding_dim": config.BGE_DIM,
            "chunk_size": config.CHUNK_SIZE,
            "chunk_overlap": config.CHUNK_OVERLAP,
            "mineru_model": config.MINERU_MODEL_VERSION,
            "milvus_db": str(config.MILVUS_DB),
            "metric": config.MILVUS_METRIC,
            "mysql_database": config.MYSQL_DATABASE,
            "mysql_user": config.MYSQL_USER,
            "mysql_host": f"{config.MYSQL_HOST}:{config.MYSQL_PORT}",
        },
    }


@app.post("/api/notes")
def save_note(req: NoteReq):
    return agent.save_note(req.user_id, req.content)


@app.get("/api/notes")
def list_notes(user_id: str = "web_user"):
    return agent.list_notes(user_id)


@app.get("/api/stats")
def stats(user_id: str = "web_user"):
    return agent.stats(user_id)


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def main() -> None:
    import uvicorn

    config.ensure_dirs()
    uvicorn.run("web.server:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
