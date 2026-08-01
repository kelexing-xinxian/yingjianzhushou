"""Chinese-CLIP：图像 / 文本编码到同一向量空间（默认 512 维）。"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config

_model = None
_processor = None
_device = None


def _resolve_device():
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:  # noqa: BLE001
        return "cpu"


def _model_ready(local_dir: Path) -> bool:
    if not local_dir.exists():
        return False
    return (local_dir / "config.json").exists() and (
        any(local_dir.glob("*.safetensors"))
        or (local_dir / "pytorch_model.bin").exists()
        or (local_dir / "model.safetensors").exists()
    )


def download_clip_model(
    model_id: str | None = None,
    local_dir: Path | str | None = None,
) -> Path:
    """优先本地；否则尝试 modelscope / huggingface 下载。"""
    model_id = model_id or config.CLIP_MODEL_ID
    local_dir = Path(local_dir or config.CLIP_LOCAL_DIR)
    local_dir.parent.mkdir(parents=True, exist_ok=True)
    if _model_ready(local_dir):
        print(f"[CLIP] 本地模型已存在: {local_dir}")
        return local_dir

    # ModelScope
    try:
        from modelscope import snapshot_download

        print(f"[CLIP] ModelScope 下载: {model_id} → {local_dir}")
        snapshot_download(model_id, local_dir=str(local_dir))
        if _model_ready(local_dir):
            return local_dir
    except Exception as exc:  # noqa: BLE001
        print(f"[CLIP] ModelScope 下载失败: {exc}")

    # HuggingFace transformers
    try:
        from transformers import ChineseCLIPModel, ChineseCLIPProcessor

        print(f"[CLIP] HuggingFace 拉取并缓存到: {local_dir}")
        processor = ChineseCLIPProcessor.from_pretrained(model_id)
        model = ChineseCLIPModel.from_pretrained(model_id)
        processor.save_pretrained(str(local_dir))
        model.save_pretrained(str(local_dir))
        return local_dir
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            f"无法下载 Chinese-CLIP（{model_id}）。请手动放到 {local_dir}: {exc}"
        ) from exc


def get_clip_model():
    global _model, _processor, _device
    if _model is not None and _processor is not None:
        return _model, _processor, _device

    import torch
    from transformers import ChineseCLIPModel, ChineseCLIPProcessor

    local_dir = Path(config.CLIP_LOCAL_DIR)
    if not _model_ready(local_dir) and not getattr(config, "CLIP_ALLOW_REMOTE_LOAD", False):
        raise RuntimeError(
            f"Chinese-CLIP 本地模型不存在: {local_dir}。"
            "请先运行知识库构建下载模型，或显式设置 CLIP_ALLOW_REMOTE_LOAD=true。"
        )
    src = str(local_dir) if _model_ready(local_dir) else config.CLIP_MODEL_ID
    print(f"[CLIP] 加载模型: {src}")
    _processor = ChineseCLIPProcessor.from_pretrained(src)
    _model = ChineseCLIPModel.from_pretrained(src)
    _device = _resolve_device()
    _model.to(_device)
    _model.eval()
    return _model, _processor, _device


def _l2_normalize(vecs: list[list[float]]) -> list[list[float]]:
    out: list[list[float]] = []
    for v in vecs:
        s = sum(x * x for x in v) ** 0.5
        if s <= 1e-12:
            out.append(list(v))
        else:
            out.append([x / s for x in v])
    return out


def encode_images(
    paths: Sequence[Path | str],
    *,
    batch_size: int = 8,
    normalize: bool = True,
) -> list[list[float]]:
    """对图片路径列表编码为 CLIP 向量。"""
    if not paths:
        return []
    import torch
    from PIL import Image

    model, processor, device = get_clip_model()
    vectors: list[list[float]] = []
    path_list = [Path(p) for p in paths]

    for i in range(0, len(path_list), batch_size):
        batch_paths = path_list[i : i + batch_size]
        images = []
        valid_idx: list[int] = []
        for j, p in enumerate(batch_paths):
            try:
                images.append(Image.open(p).convert("RGB"))
                valid_idx.append(j)
            except Exception as exc:  # noqa: BLE001
                print(f"[CLIP] 打开图片失败 {p}: {exc}")
                images.append(None)

        # 占位：失败图用零向量
        batch_vecs: list[list[float] | None] = [None] * len(batch_paths)
        ok_images = [im for im in images if im is not None]
        if ok_images:
            inputs = processor(images=ok_images, return_tensors="pt", padding=True)
            inputs = {k: v.to(device) for k, v in inputs.items()}
            with torch.no_grad():
                feats = model.get_image_features(**inputs)
                feats = feats.detach().cpu().float().numpy()
            k = 0
            for j, im in enumerate(images):
                if im is None:
                    batch_vecs[j] = [0.0] * config.CLIP_DIM
                else:
                    vec = feats[k].tolist()
                    k += 1
                    if len(vec) != config.CLIP_DIM:
                        # 某些权重投影维不同，截断/填充
                        if len(vec) > config.CLIP_DIM:
                            vec = vec[: config.CLIP_DIM]
                        else:
                            vec = vec + [0.0] * (config.CLIP_DIM - len(vec))
                    batch_vecs[j] = vec
        else:
            batch_vecs = [[0.0] * config.CLIP_DIM for _ in batch_paths]

        for v in batch_vecs:
            vectors.append(v or [0.0] * config.CLIP_DIM)

    if normalize:
        vectors = _l2_normalize(vectors)
    return vectors


def encode_text_clip(
    texts: Sequence[str],
    *,
    batch_size: int = 16,
    normalize: bool = True,
) -> list[list[float]]:
    """文本塔编码，与图像向量同空间，供文搜图。"""
    if not texts:
        return []
    import torch

    model, processor, device = get_clip_model()
    vectors: list[list[float]] = []
    for i in range(0, len(texts), batch_size):
        batch = [str(t or "")[:200] for t in texts[i : i + batch_size]]
        inputs = processor(
            text=batch, return_tensors="pt", padding=True, truncation=True, max_length=52
        )
        inputs = {k: v.to(device) for k, v in inputs.items()}
        with torch.no_grad():
            feats = model.get_text_features(**inputs)
            feats = feats.detach().cpu().float().numpy()
        for row in feats:
            vec = row.tolist()
            if len(vec) != config.CLIP_DIM:
                if len(vec) > config.CLIP_DIM:
                    vec = vec[: config.CLIP_DIM]
                else:
                    vec = vec + [0.0] * (config.CLIP_DIM - len(vec))
            vectors.append(vec)
    if normalize:
        vectors = _l2_normalize(vectors)
    return vectors
