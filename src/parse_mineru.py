"""通过 MinerU 云端 API 将本地 PDF/Office 转为 Markdown，并落盘插图。"""
from __future__ import annotations

import io
import re
import shutil
import sys
import time
import zipfile
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from src.image_assets import assets_rel_path, is_valid_image_file

_IMG_LINK_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")


def find_markdown_files(output_dir: Path) -> list[Path]:
    """在输出目录中递归查找 .md 文件。"""
    if not output_dir.exists():
        return []
    return sorted(p for p in output_dir.rglob("*.md") if p.is_file())


def _auth_headers() -> dict[str, str]:
    token = config.require_mineru_token()
    return {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}",
    }


def _apply_upload_urls(file_paths: list[Path], model_version: str) -> tuple[str, list[str]]:
    """申请批量上传链接，返回 (batch_id, upload_urls)。"""
    url = f"{config.MINERU_API_BASE}/file-urls/batch"
    payload = {
        "files": [{"name": p.name, "data_id": p.stem[:120]} for p in file_paths],
        "model_version": model_version,
        "enable_formula": True,
        "enable_table": True,
        "language": "ch",
    }
    resp = requests.post(url, headers=_auth_headers(), json=payload, timeout=60)
    resp.raise_for_status()
    result = resp.json()
    if result.get("code") != 0:
        raise RuntimeError(f"申请上传链接失败: {result}")
    data = result["data"]
    return data["batch_id"], data["file_urls"]


def _upload_files(file_paths: list[Path], upload_urls: list[str]) -> None:
    if len(file_paths) != len(upload_urls):
        raise RuntimeError("文件数与上传 URL 数不一致")
    for path, put_url in zip(file_paths, upload_urls):
        print(f"[MinerU API] 上传: {path.name}")
        with path.open("rb") as f:
            up = requests.put(put_url, data=f, timeout=600)
        if up.status_code != 200:
            raise RuntimeError(
                f"上传失败 {path.name}: status={up.status_code}, body={up.text[:500]}"
            )
        print(f"[MinerU API] 上传成功: {path.name}")


def _poll_batch(batch_id: str) -> list[dict]:
    """轮询批量任务直到全部 done / failed。"""
    url = f"{config.MINERU_API_BASE}/extract-results/batch/{batch_id}"
    deadline = time.time() + config.MINERU_POLL_TIMEOUT
    while True:
        resp = requests.get(url, headers=_auth_headers(), timeout=60)
        resp.raise_for_status()
        result = resp.json()
        if result.get("code") != 0:
            raise RuntimeError(f"查询任务失败: {result}")

        items = result.get("data", {}).get("extract_result") or []
        states = [it.get("state") for it in items]
        print(f"[MinerU API] batch={batch_id} states={states}")

        if items and all(s in ("done", "failed") for s in states):
            failed = [it for it in items if it.get("state") == "failed"]
            if failed:
                msgs = "; ".join(
                    f"{it.get('file_name')}: {it.get('err_msg')}" for it in failed
                )
                raise RuntimeError(f"MinerU 解析失败: {msgs}")
            return items

        if time.time() > deadline:
            raise TimeoutError(
                f"等待 MinerU 解析超时 ({config.MINERU_POLL_TIMEOUT}s), batch_id={batch_id}"
            )
        time.sleep(config.MINERU_POLL_INTERVAL)


def _rewrite_md_image_links(md_text: str, mapping: dict[str, str]) -> str:
    """将 md 中图片链接替换为 assets 相对路径。"""

    def repl(m: re.Match[str]) -> str:
        alt, url = m.group(1), m.group(2).strip()
        key = Path(url.replace("\\", "/")).name
        # 也尝试完整相对路径匹配
        new = mapping.get(url) or mapping.get(key) or mapping.get(url.replace("\\", "/"))
        if not new:
            return m.group(0)
        return f"![{alt}]({new})"

    return _IMG_LINK_RE.sub(repl, md_text)


def _extract_images_from_zip(
    zf: zipfile.ZipFile, doc_stem: str
) -> tuple[dict[str, str], int]:
    """
    从 MinerU zip 解压图片到 data/assets/images/{stem}/。
    返回 (原文件名或相对路径 -> assets 相对路径, 有效图片数)。
    """
    config.ensure_dirs()
    dest_dir = config.ASSETS_IMAGES_DIR / doc_stem
    dest_dir.mkdir(parents=True, exist_ok=True)
    mapping: dict[str, str] = {}
    saved = 0

    for name in zf.namelist():
        norm = name.replace("\\", "/")
        lower = norm.lower()
        if lower.endswith("/"):
            continue
        # images/ 下或常见图片后缀
        fname = Path(norm).name
        ext = Path(fname).suffix.lower()
        if ext not in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}:
            continue
        if "image" not in lower and "/images/" not in f"/{lower}" and not lower.startswith(
            "images/"
        ):
            # 仍接受根目录散落图片
            if "/" in norm.rstrip(fname).strip("/"):
                # 非 images 子目录的其它资源跳过（如字体）
                if not any(p in lower for p in ("/images/", "images/", "/figures/", "figures/")):
                    continue

        target = dest_dir / fname
        try:
            with zf.open(name) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
        except Exception as exc:  # noqa: BLE001
            print(f"[MinerU API] 解压图片失败 {name}: {exc}")
            continue

        if not is_valid_image_file(target):
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            continue

        rel = assets_rel_path(target)
        mapping[fname] = rel
        mapping[norm] = rel
        # MinerU 常用 images/xxx.jpg
        mapping[f"images/{fname}"] = rel
        mapping[f"./images/{fname}"] = rel
        saved += 1

    return mapping, saved


def _download_markdown_from_zip(zip_url: str, output_dir: Path, preferred_name: str) -> Path:
    """下载结果 zip：提取 full.md + images → assets，并改写 md 图片链接。"""
    print(f"[MinerU API] 下载结果包: {zip_url}")
    resp = requests.get(zip_url, timeout=300)
    resp.raise_for_status()

    output_dir.mkdir(parents=True, exist_ok=True)
    doc_stem = Path(preferred_name).stem
    md_text: str | None = None
    mapping: dict[str, str] = {}
    n_img = 0

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        names = zf.namelist()
        candidates = [
            n
            for n in names
            if n.endswith("full.md") or n.endswith("/full.md") or n == "full.md"
        ]
        if not candidates:
            candidates = [n for n in names if n.endswith(".md")]
        if not candidates:
            raise RuntimeError(f"结果包中未找到 Markdown，文件列表: {names[:30]}")
        with zf.open(candidates[0]) as fp:
            md_text = fp.read().decode("utf-8", errors="replace")

        mapping, n_img = _extract_images_from_zip(zf, doc_stem)

    if mapping and md_text:
        md_text = _rewrite_md_image_links(md_text, mapping)

    out_path = output_dir / preferred_name
    out_path.write_text(md_text or "", encoding="utf-8")
    print(f"[MinerU API] 已写出 Markdown: {out_path}（插图 {n_img} 张 → assets/{doc_stem}）")
    return out_path


def parse_document(
    input_path: Path | str,
    output_dir: Path | str | None = None,
    *,
    model_version: str | None = None,
    skip_if_exists: bool = True,
    **_kwargs,
) -> list[Path]:
    """
    调用 MinerU 云端 API 解析本地文档。

    流程：申请上传 URL → PUT 上传 → 轮询结果 → 下载 zip 中的 full.md 与 images
    """
    input_path = Path(input_path).resolve()
    output_dir = Path(output_dir or config.MARKDOWN_DIR).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    model_version = model_version or config.MINERU_MODEL_VERSION

    if not input_path.exists():
        raise FileNotFoundError(f"输入文件不存在: {input_path}")

    stem_out = output_dir / f"{input_path.stem}.md"
    assets_dir = config.ASSETS_IMAGES_DIR / input_path.stem
    has_assets = assets_dir.exists() and any(assets_dir.iterdir())
    if (
        skip_if_exists
        and stem_out.exists()
        and stem_out.stat().st_size > 0
        and has_assets
    ):
        print(f"[MinerU API] 已存在 Markdown+插图，跳过解析: {stem_out.name}")
        return [stem_out]
    if skip_if_exists and stem_out.exists() and stem_out.stat().st_size > 0 and not has_assets:
        print(
            f"[MinerU API] 已有 Markdown 但缺少插图资产，将重新解析以落盘图片: {stem_out.name}"
        )

    print(f"[MinerU API] 开始解析: {input_path.name} (model={model_version})")
    batch_id, upload_urls = _apply_upload_urls([input_path], model_version)
    print(f"[MinerU API] batch_id={batch_id}")
    _upload_files([input_path], upload_urls)
    items = _poll_batch(batch_id)

    md_files: list[Path] = []
    for item in items:
        zip_url = item.get("full_zip_url")
        if not zip_url:
            raise RuntimeError(f"任务完成但无 full_zip_url: {item}")
        name = item.get("file_name") or input_path.name
        preferred = f"{Path(name).stem}.md"
        md_files.append(_download_markdown_from_zip(zip_url, output_dir, preferred))

    if not md_files and stem_out.exists():
        md_files = [stem_out]

    print(f"[MinerU API] 生成 Markdown {len(md_files)} 个")
    return md_files


if __name__ == "__main__":
    config.ensure_dirs()
    parse_document(config.SAMPLE_PDF, skip_if_exists=False)
