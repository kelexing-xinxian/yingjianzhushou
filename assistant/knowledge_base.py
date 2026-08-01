"""知识库服务门面：封装 MinerU→切块→BGE→Milvus 全流程。"""
from __future__ import annotations

import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from src.chunking import chunk_files_in_memory, write_chunks_jsonl
from src.embedding import download_bge_model, encode_documents, load_bge_model
from src import ingest_progress as progress
from src.milvus_store import insert_chunks
from src.mysql_store import load_stored_chunks
from src.parse_mineru import find_markdown_files, parse_document


def _inject_meta_header(text: str, meta: dict[str, Any], title_fallback: str) -> str:
    """仅注入元数据引用块，避免额外制造「空壳一级标题」切片。"""
    title = (meta.get("title") or title_fallback or "知识条目").strip()
    category = (meta.get("category") or "产品资料").strip()
    tags = (meta.get("tags") or "").strip()
    kind = (meta.get("severity") or meta.get("kind") or "指南").strip()
    body = (meta.get("content") or "").strip()
    header = (
        f"> 文档：{title}  \n"
        f"> 分类：{category}  \n"
        f"> 类型：{kind}  \n"
        f"> 标签：{tags or '手册'}  \n\n"
    )
    core = text.lstrip()
    # 已有同名元数据则不强插
    if core.startswith("> 文档：") or core.startswith("> 分类："):
        return text
    extra = f"{body}\n\n" if body and body not in core[:500] else ""
    if not core.startswith("#"):
        return f"# {title}\n\n{header}{extra}{core}"
    return header + extra + core


def _dedupe_markdown_dir(md_dir: Path) -> list[Path]:
    """同一正文只保留一份 Markdown（去掉 uuid 前缀重复文件）。"""
    files = sorted(p for p in md_dir.rglob("*.md") if p.is_file())
    keep: dict[str, Path] = {}
    for p in files:
        clean = re.sub(r"^[0-9a-f]{8}_", "", p.stem, flags=re.I)
        cur = keep.get(clean)
        if cur is None:
            keep[clean] = p
            continue
        cur_uuid = bool(re.match(r"^[0-9a-f]{8}_", cur.stem, re.I))
        new_uuid = bool(re.match(r"^[0-9a-f]{8}_", p.stem, re.I))
        if cur_uuid and not new_uuid:
            try:
                cur.unlink()
            except OSError:
                pass
            keep[clean] = p
        else:
            try:
                p.unlink()
            except OSError:
                pass
    out: list[Path] = []
    for clean, p in keep.items():
        target = md_dir / f"{clean}.md"
        if p.resolve() != target.resolve():
            content = p.read_text(encoding="utf-8", errors="ignore")
            target.write_text(content, encoding="utf-8")
            try:
                p.unlink()
            except OSError:
                pass
            out.append(target)
        else:
            out.append(p)
    return sorted(out)


class KnowledgeBaseService:
    def __init__(self) -> None:
        self._ready = False
        self._last_build: dict[str, Any] = {}

    def ensure_dirs(self) -> None:
        config.ensure_dirs()
        (config.ROOT / "uploads").mkdir(parents=True, exist_ok=True)

    def initialize(self, warm_model: bool = True) -> dict[str, Any]:
        self.ensure_dirs()
        if warm_model:
            try:
                download_bge_model()
                load_bge_model()
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "message": f"模型预热失败（可稍后加载文档时再试）: {exc}"}
        self._ready = True
        return {
            "ok": True,
            "message": "知识库组件已就绪（Milvus + BGE）",
            "collection": config.COLLECTION_NAME,
            "model": config.BGE_MODEL_ID,
        }

    def status(self) -> dict[str, Any]:
        md_files = find_markdown_files(config.MARKDOWN_DIR)
        chunk_n = 0
        if config.CHUNKS_JSONL.exists():
            chunk_n = sum(1 for _ in config.CHUNKS_JSONL.open(encoding="utf-8") if _.strip())
        return {
            "ready": self._ready,
            "markdown_files": [p.name for p in md_files],
            "markdown_count": len(md_files),
            "chunk_count": chunk_n,
            "last_build": self._last_build,
            "ingest": progress.get_status(),
        }

    def ingest_files(
        self,
        files: list[str | Path],
        *,
        model_version: str | None = None,
        skip_download: bool = True,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """增量入库：只解析/切块/向量化本次文档，复用 MySQL 旧向量，成功后才写 jsonl。"""
        self.ensure_dirs()
        t0 = time.time()
        input_paths = [Path(f) for f in files]
        for p in input_paths:
            if not p.exists():
                raise FileNotFoundError(f"文件不存在: {p}")

        progress.start([p.name for p in input_paths])
        try:
            return self._ingest_files_inner(
                input_paths,
                model_version=model_version,
                skip_download=skip_download,
                meta=meta,
                t0=t0,
            )
        except Exception as exc:  # noqa: BLE001
            progress.finish(ok=False, message="入库失败", detail=str(exc), error=str(exc))
            raise

    def _ingest_files_inner(
        self,
        input_paths: list[Path],
        *,
        model_version: str | None,
        skip_download: bool,
        meta: dict[str, Any] | None,
        t0: float,
    ) -> dict[str, Any]:
        local_exts = {".md", ".markdown", ".txt"}
        mineru_exts = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".png", ".jpg", ".jpeg"}

        progress.update(step=1, percent=8, stage="parse", message="文档解析中…", detail="准备文件")

        saved: list[Path] = []
        upload_dir = config.ROOT / "uploads"
        for src in input_paths:
            dest = upload_dir / src.name
            if src.resolve() != dest.resolve():
                shutil.copy2(src, dest)
            saved.append(dest)

        md_files: list[Path] = []
        for i, path in enumerate(saved):
            suffix = path.suffix.lower()
            clean_stem = re.sub(r"^[0-9a-f]{8}_", "", path.stem, flags=re.I)
            out_md = config.MARKDOWN_DIR / f"{clean_stem}.md"
            pct = 8 + int(22 * (i + 1) / max(1, len(saved)))
            progress.update(
                step=1,
                percent=pct,
                stage="parse",
                message="文档解析中…",
                detail=f"{path.name} → Markdown",
            )

            if suffix in local_exts:
                text = path.read_text(encoding="utf-8", errors="ignore")
                if meta:
                    text = _inject_meta_header(text, meta, clean_stem)
                out_md.write_text(text, encoding="utf-8")
                md_files.append(out_md)
                continue

            if suffix not in mineru_exts:
                raise ValueError(
                    f"不支持的文件类型: {path.name}（请上传 PDF/DOCX 或 Markdown/TXT）"
                )

            if out_md.exists():
                out_md.unlink()
            parsed = parse_document(
                path,
                config.MARKDOWN_DIR,
                model_version=model_version or config.MINERU_MODEL_VERSION,
                skip_if_exists=False,
            )
            for p in parsed:
                content = p.read_text(encoding="utf-8", errors="ignore")
                if meta:
                    content = _inject_meta_header(content, meta, clean_stem)
                if p.resolve() != out_md.resolve():
                    out_md.write_text(content, encoding="utf-8")
                    if p.exists() and p.name != out_md.name:
                        try:
                            p.unlink()
                        except OSError:
                            pass
                else:
                    out_md.write_text(content, encoding="utf-8")
                md_files.append(out_md)

        # 去重目录内同名 md
        _dedupe_markdown_dir(config.MARKDOWN_DIR)
        # 确保使用干净路径
        new_md: list[Path] = []
        seen: set[str] = set()
        for p in md_files:
            clean = config.MARKDOWN_DIR / f"{re.sub(r'^[0-9a-f]{8}_', '', p.stem, flags=re.I)}.md"
            target = clean if clean.exists() else p
            key = target.name.lower()
            if key in seen:
                continue
            seen.add(key)
            new_md.append(target)

        if not new_md:
            raise RuntimeError("未能生成 Markdown，无法入库")

        progress.update(step=2, percent=36, stage="chunk", message="智能切块中…", detail="处理本次文档")
        new_chunks = chunk_files_in_memory(new_md)
        progress.update(
            step=2,
            percent=48,
            stage="chunk",
            message="智能切块完成",
            detail=f"新增 {len(new_chunks)} 块",
        )

        exclude_names = {p.name.lower() for p in new_md}
        # 同 stem 不同后缀也排除（历史路径差异）
        exclude_stems = {p.stem.lower() for p in new_md}
        exclude_names |= {f"{s}.md" for s in exclude_stems}

        progress.update(step=3, percent=52, stage="embed", message="复用旧向量…", detail="读取 MySQL")
        old_chunks, old_vectors = load_stored_chunks(exclude_source_names=exclude_names)

        # MySQL 空库时：其余已有 md 需一次性补齐（仅此冷启动路径）
        if not old_chunks:
            all_md = find_markdown_files(config.MARKDOWN_DIR)
            other_md = [p for p in all_md if p.name.lower() not in exclude_names]
            if other_md:
                progress.update(
                    step=3,
                    percent=55,
                    stage="embed",
                    message="首建补齐旧文档向量…",
                    detail=f"{len(other_md)} 个历史文档",
                )
                other_chunks = chunk_files_in_memory(other_md)
                if other_chunks:
                    if not skip_download:
                        download_bge_model()
                    old_vectors = encode_documents([c["text"] for c in other_chunks])
                    old_chunks = other_chunks

        progress.update(
            step=3,
            percent=62,
            stage="embed",
            message="BGE 向量化中…",
            detail=f"仅编码新增 {len(new_chunks)} 块（复用 {len(old_chunks)}）",
        )
        if not skip_download:
            download_bge_model()
        if new_chunks:
            new_vectors = encode_documents([c["text"] for c in new_chunks])
        else:
            new_vectors = []

        all_chunks = list(old_chunks) + list(new_chunks)
        all_vectors = list(old_vectors) + list(new_vectors)
        if not all_chunks:
            raise RuntimeError("切块结果为空（正文过短或仅有标题），请补充文档内容后再试")

        progress.update(
            step=4,
            percent=82,
            stage="store",
            message="向量入库中…",
            detail=f"写入 Milvus / MySQL · {len(all_chunks)} 块",
        )
        # 先入向量库，成功后再写 jsonl，避免「失败也能出现卡片」
        write_chunks_jsonl(all_chunks)
        if getattr(config, "MILVUS_LOCAL_FALLBACK", False):
            from src.local_vector_store import invalidate

            invalidate()
            print("[KB] 当前路径启用 NumPy/BGE 本地向量后备，跳过 Milvus Lite 写入")
        else:
            insert_chunks(all_chunks, all_vectors)

        # Build the image sidecar index for the same corpus. A failure must not
        # invalidate the already committed text index.
        image_count = 0
        try:
            from src.clip_embedding import encode_images
            from src.image_index import attach_image_refs_to_chunks, build_image_records_for_files, persist_image_records
            from src.milvus_store import insert_image_chunks

            all_md = find_markdown_files(config.MARKDOWN_DIR)
            image_records = build_image_records_for_files(all_md, all_chunks)
            persist_image_records(image_records)
            if image_records:
                image_paths = [Path(r.get("abs_path") or "") for r in image_records]
                image_vectors = encode_images(image_paths)
                image_count = insert_image_chunks(image_records, image_vectors, drop_if_exists=True)
                all_chunks = attach_image_refs_to_chunks(all_chunks, image_records)
                write_chunks_jsonl(all_chunks)
        except Exception as exc:  # noqa: BLE001
            print(f"[KB] 图片索引构建跳过（文本索引可用）：{exc}")

        elapsed = round(time.time() - t0, 1)
        self._ready = True
        self._last_build = {
            "sources": [p.name for p in saved],
            "markdown": [p.name for p in new_md],
            "chunk_count": len(all_chunks),
            "new_chunk_count": len(new_chunks),
            "reused_chunk_count": len(old_chunks),
            "elapsed_sec": elapsed,
            "image_count": image_count,
        }
        msg = (
            f"文档加载成功！新增 {len(new_chunks)} 块，复用 {len(old_chunks)} 块，"
            f"合计 {len(all_chunks)} · 耗时 {elapsed} 秒"
        )
        progress.finish(ok=True, message=msg, detail=f"新增文档: {', '.join(p.name for p in new_md)}")
        return {
            "ok": True,
            "message": msg,
            "chunk_count": len(all_chunks),
            "new_chunk_count": len(new_chunks),
            "reused_chunk_count": len(old_chunks),
            "doc_count": len(find_markdown_files(config.MARKDOWN_DIR)),
            "elapsed_sec": elapsed,
            "sources": [p.name for p in saved],
            "image_count": image_count,
        }

    def search(self, query: str, top_k: int = 5) -> list[dict[str, Any]]:
        result = self.search_with_debug(query, top_k=top_k)
        return result.get("hits") or []

    def search_with_debug(
        self, query: str, top_k: int = 5, *, history_text: str = ""
    ) -> dict[str, Any]:
        """高级检索：Rewrite / Multi-Query / HyDE / RRF / Rerank。"""
        if not query.strip():
            return {"hits": [], "debug": {}}
        from src.retrieval.pipeline import retrieve

        return retrieve(query, top_k=top_k, history_text=history_text)
