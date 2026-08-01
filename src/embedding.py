"""通过 ModelScope CLI 下载 BGE，并用 SentenceTransformers 向量化。"""
from __future__ import annotations

import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config

_model = None
_model_lock = threading.Lock()


def _has_model_files(local_dir: Path) -> bool:
    """必须存在完整权重文件，避免仅有 config 时误判为已下载。"""
    if not local_dir.exists():
        return False
    weight_ok = (local_dir / "pytorch_model.bin").exists() or any(
        local_dir.glob("*.safetensors")
    )
    # 排除未下完的临时文件
    if (local_dir / "pytorch_model.bin.incomplete").exists() and not (
        local_dir / "pytorch_model.bin"
    ).exists():
        return False
    return weight_ok and (local_dir / "config.json").exists()

def _resolve_modelscope_cmd() -> list[str]:
    """定位 modelscope CLI（兼容 Windows Scripts 未进 PATH / pip --user）。"""
    import site
    import sysconfig

    found = shutil.which("modelscope")
    if found:
        return [found]

    candidates: list[Path] = []
    scripts = Path(sysconfig.get_path("scripts"))
    candidates.append(scripts / "modelscope.exe")
    candidates.append(scripts / "modelscope")

    user_base = getattr(site, "USER_BASE", None)
    if user_base:
        # Windows pip --user: %APPDATA%\Python\Python3x\Scripts
        ver = f"Python{sys.version_info.major}{sys.version_info.minor}"
        user_scripts = Path(user_base) / ver / "Scripts"
        candidates.append(user_scripts / "modelscope.exe")
        candidates.append(user_scripts / "modelscope")

    for candidate in candidates:
        if candidate.exists():
            return [str(candidate)]

    # 回退：python -m modelscope
    return [sys.executable, "-m", "modelscope"]


def download_bge_model(
    model_id: str = config.BGE_MODEL_ID,
    local_dir: Path | str = config.BGE_LOCAL_DIR,
) -> Path:
    """
    使用 ModelScope CLI 下载 BGE：

        pip install modelscope
        modelscope download --model BAAI/bge-large-zh-v1.5 --local_dir <dir>
    """
    local_dir = Path(local_dir)
    local_dir.parent.mkdir(parents=True, exist_ok=True)

    if _has_model_files(local_dir):
        print(f"[BGE] 本地模型已存在，跳过下载: {local_dir}")
        return local_dir

    cmd = [
        *_resolve_modelscope_cmd(),
        "download",
        "--model",
        model_id,
        "--local_dir",
        str(local_dir),
    ]
    print(f"[BGE] 执行: {' '.join(cmd)}")
    result = subprocess.run(cmd, check=False)
    if result.returncode != 0:
        raise RuntimeError(
            f"modelscope download 失败 (code={result.returncode})。"
            f"请先 pip install modelscope，然后手动执行:\n"
            f"  modelscope download --model {model_id} --local_dir {local_dir}"
        )

    if not _has_model_files(local_dir):
        raise RuntimeError(f"下载结束但未在 {local_dir} 找到模型文件，请检查网络与 ModelScope 登录状态。")

    print(f"[BGE] 下载完成: {local_dir}")
    return local_dir


def load_bge_model(local_dir: Path | str | None = None):
    """加载 SentenceTransformer 模型（单例缓存）。"""
    global _model
    if _model is not None:
        return _model

    with _model_lock:
        if _model is not None:
            return _model
        local_dir = Path(local_dir or config.BGE_LOCAL_DIR)
        if not _has_model_files(local_dir):
            download_bge_model(local_dir=local_dir)

        from sentence_transformers import SentenceTransformer

        print(f"[BGE] 加载模型: {local_dir}")
        _model = SentenceTransformer(str(local_dir))
        return _model


def encode_documents(
    texts: Sequence[str],
    *,
    batch_size: int = config.EMBED_BATCH_SIZE,
    normalize: bool = config.NORMALIZE_EMBEDDINGS,
) -> list[list[float]]:
    """文档向量：不加指令前缀。"""
    model = load_bge_model()
    if not texts:
        return []
    vectors = model.encode(
        list(texts),
        batch_size=batch_size,
        normalize_embeddings=normalize,
        show_progress_bar=True,
    )
    return [v.tolist() for v in vectors]


def encode_queries(
    queries: Sequence[str],
    *,
    instruction: str = config.BGE_QUERY_INSTRUCTION,
    batch_size: int = config.EMBED_BATCH_SIZE,
    normalize: bool = config.NORMALIZE_EMBEDDINGS,
) -> list[list[float]]:
    """查询向量：加 BGE 检索指令前缀。"""
    model = load_bge_model()
    prefixed = [f"{instruction}{q}" for q in queries]
    vectors = model.encode(
        prefixed,
        batch_size=batch_size,
        normalize_embeddings=normalize,
        show_progress_bar=False,
    )
    return [v.tolist() for v in vectors]


if __name__ == "__main__":
    config.ensure_dirs()
    download_bge_model()
    demo = encode_documents(["智能办公本如何开机？"])
    print(f"[BGE] dim={len(demo[0])}")
