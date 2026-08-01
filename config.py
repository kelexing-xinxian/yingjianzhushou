"""RAG 知识库构建流水线配置。"""
from __future__ import annotations

import os
from pathlib import Path

# 项目根目录
ROOT = Path(__file__).resolve().parent


def _load_dotenv(env_path: Path | None = None, *, override: bool = False) -> None:
    """简单加载 .env（KEY=VALUE），不覆盖已有环境变量。"""
    path = env_path or (ROOT / ".env")
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and (override or key not in os.environ):
            os.environ[key] = value


_load_dotenv()
_load_dotenv(ROOT / ".env.local", override=True)

# ---------- 样例与数据路径 ----------
SAMPLE_PDF = ROOT / "T2使用说明书.pdf"
SAMPLE_DOCX = ROOT / "全套资料.docx"

MARKDOWN_DIR = ROOT / "data" / "markdown"
CHUNKS_DIR = ROOT / "data" / "chunks"
CHUNKS_JSONL = CHUNKS_DIR / "chunks.jsonl"
IMAGES_JSONL = CHUNKS_DIR / "images.jsonl"
ASSETS_DIR = ROOT / "data" / "assets"
ASSETS_IMAGES_DIR = ASSETS_DIR / "images"
IMAGE_MANIFEST = ASSETS_DIR / "image_manifest.jsonl"
MILVUS_DIR = ROOT / "data" / "milvus"
MILVUS_DB = MILVUS_DIR / "rag.db"
MODELS_DIR = ROOT / "models"

# ---------- MinerU 云端 API ----------
# 优先读环境变量 / .env，勿把 Token 写进公开文档
MINERU_API_TOKEN = os.environ.get("MINERU_API_TOKEN", "")
MINERU_API_BASE = "https://mineru.net/api/v4"
# 云端模型：pipeline | vlm（推荐）
MINERU_MODEL_VERSION = "vlm"
MINERU_POLL_INTERVAL = 5  # 秒
MINERU_POLL_TIMEOUT = 1800  # 秒

# ---------- 智能切块 ----------
CHUNK_SIZE = 500
CHUNK_OVERLAP = 40  # 降低重叠，加快切块与入库
MIN_CHUNK_CHARS = 48  # 过短（多为裸标题）切片丢弃

# ---------- 入库进度 ----------
INGEST_STATUS_JSON = ROOT / "data" / "ingest_status.json"

# ---------- BGE / ModelScope CLI ----------
# 等价于: modelscope download --model BAAI/bge-large-zh-v1.5 --local_dir models/bge-large-zh-v1.5
BGE_MODEL_ID = "BAAI/bge-large-zh-v1.5"
BGE_LOCAL_DIR = MODELS_DIR / "bge-large-zh-v1.5"
BGE_DIM = 1024
BGE_QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："
EMBED_BATCH_SIZE = 32
NORMALIZE_EMBEDDINGS = True


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


# ---------- Milvus ----------
COLLECTION_NAME = "rag_kb"
MILVUS_METRIC = "COSINE"
SEARCH_TOP_K = 5
INSERT_BATCH_SIZE = 64
MILVUS_LOCAL_FALLBACK = _env_bool(
    "MILVUS_LOCAL_FALLBACK",
    os.name == "nt" and not str(MILVUS_DB).isascii(),
)
LOCAL_VECTOR_CACHE = CHUNKS_DIR / "local_vectors.npy"
LOCAL_VECTOR_META = CHUNKS_DIR / "local_vectors.meta.json"

# ---------- 多模态图片（Chinese-CLIP）----------
CLIP_MODEL_ID = os.environ.get(
    "CLIP_MODEL_ID", "OFA-Sys/chinese-clip-vit-base-patch16"
)
CLIP_LOCAL_DIR = MODELS_DIR / "chinese-clip-vit-base-patch16"
CLIP_DIM = int(os.environ.get("CLIP_DIM", "512"))
IMAGE_COLLECTION_NAME = os.environ.get("IMAGE_COLLECTION_NAME", "officebook_images")
IMAGE_SEARCH_TOP_K = int(os.environ.get("IMAGE_SEARCH_TOP_K", "4"))
IMAGE_FUSION_WEIGHT = float(os.environ.get("IMAGE_FUSION_WEIGHT", "0.3"))
ENABLE_IMAGE_OCR = _env_bool("ENABLE_IMAGE_OCR", True)
ENABLE_IMAGE_RETRIEVAL = _env_bool("ENABLE_IMAGE_RETRIEVAL", True)
CLIP_ALLOW_REMOTE_LOAD = _env_bool("CLIP_ALLOW_REMOTE_LOAD", False)
IMAGE_MIN_SIDE = int(os.environ.get("IMAGE_MIN_SIDE", "48"))
IMAGE_MIN_BYTES = int(os.environ.get("IMAGE_MIN_BYTES", "2048"))
IMAGE_CAPTION_MAX_CHARS = int(os.environ.get("IMAGE_CAPTION_MAX_CHARS", "400"))

# ---------- 多模态输入 / 生成产物 ----------
CHAT_UPLOAD_DIR = ASSETS_DIR / "uploads"
GENERATED_ASSETS_DIR = ASSETS_DIR / "generated"
MEDIA_JOBS_DIR = ROOT / "data" / "media" / "jobs"
MAX_CHAT_ATTACHMENTS = int(os.environ.get("MAX_CHAT_ATTACHMENTS", "4"))
MAX_CHAT_IMAGE_BYTES = int(os.environ.get("MAX_CHAT_IMAGE_BYTES", str(12 * 1024 * 1024)))

MODELSCOPE_API_TOKEN = os.environ.get("MODELSCOPE_API_TOKEN", "").strip()
DASHSCOPE_API_KEY = os.environ.get("DASHSCOPE_API_KEY", "").strip()

# 视觉理解：推荐百炼 Qwen-VL 的 OpenAI 兼容接口；未配置时降级 OCR。
VISION_API_KEY = os.environ.get("VISION_API_KEY", DASHSCOPE_API_KEY).strip()
VISION_API_BASE = os.environ.get("VISION_API_BASE", "").strip()
VISION_MODEL = os.environ.get("VISION_MODEL", "qwen-vl-max").strip()

# 图片生成：ModelScope 文生图或百炼原生图生图/图文融合。
IMAGE_GEN_API_BASE = os.environ.get("IMAGE_GEN_API_BASE", "https://api-inference.modelscope.cn/v1").strip()
_IMAGE_GEN_DEFAULT_KEY = MODELSCOPE_API_TOKEN or DASHSCOPE_API_KEY
if "dashscope" in IMAGE_GEN_API_BASE.lower() and DASHSCOPE_API_KEY:
    _IMAGE_GEN_DEFAULT_KEY = DASHSCOPE_API_KEY
if "dashscope" in IMAGE_GEN_API_BASE.lower() and not _env_bool("IMAGE_GEN_FORCE_API_KEY", False):
    IMAGE_GEN_API_KEY = _IMAGE_GEN_DEFAULT_KEY.strip()
else:
    IMAGE_GEN_API_KEY = (os.environ.get("IMAGE_GEN_API_KEY", "").strip() or _IMAGE_GEN_DEFAULT_KEY).strip()
IMAGE_GEN_MODEL = os.environ.get("IMAGE_GEN_MODEL", "Tongyi-MAI/Z-Image-Turbo").strip()
IMAGE_GEN_SIZE = os.environ.get("IMAGE_GEN_SIZE", "1280x720").strip() or "1280x720"
IMAGE_GEN_SEND_REFERENCE_IMAGES = _env_bool("IMAGE_GEN_SEND_REFERENCE_IMAGES", False)
IMAGE_GEN_PROMPT_MAX_CHARS = int(os.environ.get("IMAGE_GEN_PROMPT_MAX_CHARS", "1200"))
IMAGE_GEN_REFERENCE_FIELD = os.environ.get("IMAGE_GEN_REFERENCE_FIELD", "image").strip() or "image"
DASHSCOPE_IMAGE_API_BASE = os.environ.get(
    "DASHSCOPE_IMAGE_API_BASE", "https://dashscope.aliyuncs.com/api/v1"
).strip()

# ModelScope Qwen3-TTS；默认使用 VoiceDesign，失败时 Provider 会降级到可用本地语音。
TTS_API_KEY = os.environ.get("TTS_API_KEY", os.environ.get("MODELSCOPE_API_TOKEN", "")).strip()
TTS_API_ENDPOINT = os.environ.get("TTS_API_ENDPOINT", "https://api-inference.modelscope.cn/v1/audio/speech").strip()
TTS_MODEL = os.environ.get("TTS_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign").strip()
TTS_VOICE_PROMPT = os.environ.get("TTS_VOICE_PROMPT", "中性、自然、清晰的中文培训讲解声音").strip()
TTS_VOICE = os.environ.get("TTS_VOICE", "").strip()
TTS_REFERENCE_AUDIO = os.environ.get("TTS_REFERENCE_AUDIO", "").strip()
TTS_REFERENCE_TEXT = os.environ.get("TTS_REFERENCE_TEXT", "").strip()
TTS_RESPONSE_FORMAT = os.environ.get("TTS_RESPONSE_FORMAT", "wav").strip() or "wav"
TTS_DASHSCOPE_API_BASE = os.environ.get(
    "TTS_DASHSCOPE_API_BASE", "https://dashscope.aliyuncs.com/api/v1"
).strip()
TTS_DASHSCOPE_MODEL = os.environ.get("TTS_DASHSCOPE_MODEL", "qwen3-tts-flash").strip()
TTS_DASHSCOPE_VOICE = os.environ.get("TTS_DASHSCOPE_VOICE", "Cherry").strip()
TTS_CLOUD_TIMEOUT_SEC = int(os.environ.get("TTS_CLOUD_TIMEOUT_SEC", "25"))
TTS_DASHSCOPE_TIMEOUT_SEC = int(os.environ.get("TTS_DASHSCOPE_TIMEOUT_SEC", "25"))
TTS_AUDIO_DOWNLOAD_TIMEOUT_SEC = int(os.environ.get("TTS_AUDIO_DOWNLOAD_TIMEOUT_SEC", "45"))
TTS_LOCAL_TIMEOUT_SEC = int(os.environ.get("TTS_LOCAL_TIMEOUT_SEC", "120"))

# THU-MAIC/OpenMAIC：优先远程服务，也可配置本地固定版本 checkout 的命令。
OPENMAIC_API_BASE = os.environ.get("OPENMAIC_API_BASE", "").strip()
OPENMAIC_API_KEY = os.environ.get("OPENMAIC_API_KEY", "").strip()
_OPENMAIC_DEFAULT_DIR = ROOT / "OpenMAIC-main"
if not _OPENMAIC_DEFAULT_DIR.exists():
    _OPENMAIC_DEFAULT_DIR = ROOT / "vendor" / "OpenMAIC"
OPENMAIC_DIR = Path(os.environ.get("OPENMAIC_DIR", str(_OPENMAIC_DEFAULT_DIR)))
if not OPENMAIC_DIR.is_absolute():
    OPENMAIC_DIR = ROOT / OPENMAIC_DIR
OPENMAIC_COMMAND = os.environ.get("OPENMAIC_COMMAND", "").strip()
OPENMAIC_TIMEOUT_SEC = int(os.environ.get("OPENMAIC_TIMEOUT_SEC", "1800"))
MEDIA_WORKERS = int(os.environ.get("MEDIA_WORKERS", "1"))

# ---------- DeepSeek LLM ----------
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
DEEPSEEK_API_BASE = os.environ.get("DEEPSEEK_API_BASE", "https://api.deepseek.com")
DEEPSEEK_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
DEEPSEEK_TIMEOUT = int(os.environ.get("DEEPSEEK_TIMEOUT", "60"))

# ---------- 高级检索（Rewrite / Multi-Query / HyDE / Rerank）----------
RETRIEVAL_ENABLE_REWRITE = _env_bool("RETRIEVAL_ENABLE_REWRITE", True)
RETRIEVAL_ENABLE_MULTI_QUERY = _env_bool("RETRIEVAL_ENABLE_MULTI_QUERY", True)
RETRIEVAL_ENABLE_HYDE = _env_bool("RETRIEVAL_ENABLE_HYDE", True)
RETRIEVAL_ENABLE_RERANK = _env_bool("RETRIEVAL_ENABLE_RERANK", True)
RETRIEVAL_EXPAND_N = int(os.environ.get("RETRIEVAL_EXPAND_N", "3"))
RETRIEVAL_RECALL_PER_QUERY = int(os.environ.get("RETRIEVAL_RECALL_PER_QUERY", "8"))
RETRIEVAL_CANDIDATE_POOL = int(os.environ.get("RETRIEVAL_CANDIDATE_POOL", "32"))
RETRIEVAL_RRF_K = int(os.environ.get("RETRIEVAL_RRF_K", "60"))

RERANK_MODEL_ID = os.environ.get("RERANK_MODEL_ID", "BAAI/bge-reranker-v2-m3")
RERANK_LOCAL_DIR = MODELS_DIR / "bge-reranker-v2-m3"
RERANK_MAX_LEN = 512
RERANK_SCORE_THRESHOLD = float(os.environ.get("RERANK_SCORE_THRESHOLD", "0.05"))
RETRIEVAL_HYDE_MIN_CHARS = int(os.environ.get("RETRIEVAL_HYDE_MIN_CHARS", "12"))
RETRIEVAL_PARALLEL = _env_bool("RETRIEVAL_PARALLEL", True)

# ---------- Agent 治理 / 缓存 / 会话 ----------
QUERY_CACHE_ENABLED = _env_bool("QUERY_CACHE_ENABLED", True)
QUERY_CACHE_TTL_SEC = int(os.environ.get("QUERY_CACHE_TTL_SEC", str(24 * 3600)))
REDIS_URL = os.environ.get("REDIS_URL", "").strip()  # 空则用进程内 TTL 缓存

AGENT_RATE_LIMIT_QPS = float(os.environ.get("AGENT_RATE_LIMIT_QPS", "3"))
AGENT_RATE_LIMIT_WINDOW_SEC = float(os.environ.get("AGENT_RATE_LIMIT_WINDOW_SEC", "1"))
AGENT_MAX_QUERY_CHARS = int(os.environ.get("AGENT_MAX_QUERY_CHARS", "500"))
AGENT_GLOBAL_TIMEOUT_SEC = float(os.environ.get("AGENT_GLOBAL_TIMEOUT_SEC", "90"))
AGENT_CHAT_WINDOW = int(os.environ.get("AGENT_CHAT_WINDOW", "5"))  # 滑动窗口轮数（一问一答算一轮→约 10 条）
INTENT_CHAT_CONFIDENCE = float(os.environ.get("INTENT_CHAT_CONFIDENCE", "0.55"))
INTENT_FUZZY_CONFIDENCE = float(os.environ.get("INTENT_FUZZY_CONFIDENCE", "0.55"))
HALLUCINATION_CHECK = _env_bool("HALLUCINATION_CHECK", True)

# Reflection 自省 / 精加工 / 离线学习
REFLECTION_ENABLED = _env_bool("REFLECTION_ENABLED", True)
REFLECTION_USE_LLM = _env_bool("REFLECTION_USE_LLM", True)
REFLECTION_SKIP_BLOCKED = _env_bool("REFLECTION_SKIP_BLOCKED", True)
REFLECTION_ASYNC_LEARN = _env_bool("REFLECTION_ASYNC_LEARN", True)
REFLECTION_DEFECT_SCORE_THRESHOLD = float(
    os.environ.get("REFLECTION_DEFECT_SCORE_THRESHOLD", "0.78")
)
REFLECTION_SAMPLES_JSONL = ROOT / "data" / "reflection" / "samples.jsonl"
REFLECTION_INSIGHTS_JSON = ROOT / "data" / "reflection" / "insights.json"
REFLECTION_TUNE_EVERY_N = int(os.environ.get("REFLECTION_TUNE_EVERY_N", "20"))
REFLECTION_TUNE_MIN_SAMPLES = int(os.environ.get("REFLECTION_TUNE_MIN_SAMPLES", "8"))
REFLECTION_FAST_MULTI_AGENT = _env_bool("REFLECTION_FAST_MULTI_AGENT", True)

# JWT 鉴权（空则 stub 软放行）
JWT_SECRET = os.environ.get("JWT_SECRET", "").strip()
JWT_ALGORITHM = os.environ.get("JWT_ALGORITHM", "HS256").strip() or "HS256"
JWT_REQUIRED_PRODUCT = os.environ.get("JWT_REQUIRED_PRODUCT", "").strip()

# 百度千帆 · 百度搜索（外网补证；空则跳过并标注 web_search_skipped）
QIANFAN_API_KEY = os.environ.get(
    "BAIDU_SEARCH_API_KEY",
    os.environ.get("QIANFAN_API_KEY", ""),
).strip()
QIANFAN_SEARCH_ENDPOINT = os.environ.get(
    "QIANFAN_SEARCH_ENDPOINT",
    "https://qianfan.baidubce.com/v2/ai_search/web_search",
).strip()
QIANFAN_AI_SEARCH_GENERATION_ENDPOINT = os.environ.get(
    "QIANFAN_AI_SEARCH_GENERATION_ENDPOINT",
    "https://qianfan.baidubce.com/v2/ai_search/chat/completions",
).strip()
BAIDU_BAIKE_ENDPOINT = os.environ.get(
    "BAIDU_BAIKE_ENDPOINT",
    "https://appbuilder.baidu.com/v2/baike/lemma/get_content",
).strip()
QIANFAN_AI_SEARCH_MODEL = os.environ.get("QIANFAN_AI_SEARCH_MODEL", "ernie-4.5-turbo-32k").strip()
QIANFAN_AI_SEARCH_TIMEOUT_SEC = int(os.environ.get("QIANFAN_AI_SEARCH_TIMEOUT_SEC", "10"))
QIANFAN_SEARCH_QUERY_LIMIT = int(os.environ.get("QIANFAN_SEARCH_QUERY_LIMIT", "1"))
QIANFAN_IMAGE_SEARCH_QUERY_LIMIT = int(os.environ.get("QIANFAN_IMAGE_SEARCH_QUERY_LIMIT", "1"))
QIANFAN_SEARCH_FALLBACK_ROUTES = [
    x.strip()
    for x in os.environ.get("QIANFAN_SEARCH_FALLBACK_ROUTES", "baidu_baike,ai_search_generation").split(",")
    if x.strip()
]
QIANFAN_SEARCH_FALLBACK_ENDPOINTS = [
    x.strip()
    for x in os.environ.get("QIANFAN_SEARCH_FALLBACK_ENDPOINTS", "").split(",")
    if x.strip()
]
QIANFAN_SEARCH_FALLBACK_SOURCES = [
    x.strip()
    for x in os.environ.get("QIANFAN_SEARCH_FALLBACK_SOURCES", "").split(",")
    if x.strip()
]
WEB_SEARCH_MAX_RESULTS = int(os.environ.get("WEB_SEARCH_MAX_RESULTS", "5"))
# 兼容旧环境变量名
BING_API_KEY = os.environ.get("BING_API_KEY", "").strip()  # 已弃用
BING_MAX_RESULTS = WEB_SEARCH_MAX_RESULTS
if not QIANFAN_API_KEY and BING_API_KEY.startswith("bce-v3/"):
    # 误把千帆 Key 写进 BING_API_KEY 时自动迁入
    QIANFAN_API_KEY = BING_API_KEY


# ReAct / Plan-and-Solve
REACT_MAX_ITERS = int(os.environ.get("REACT_MAX_ITERS", "2"))
PLAN_MAX_CLARIFY_ROUNDS = int(os.environ.get("PLAN_MAX_CLARIFY_ROUNDS", "3"))
CLARIFY_STATE_TTL_SEC = int(os.environ.get("CLARIFY_STATE_TTL_SEC", str(30 * 60)))
CHAT_MEMORY_TTL_SEC = int(os.environ.get("CHAT_MEMORY_TTL_SEC", str(7 * 24 * 3600)))

# ---------- MySQL（RAG 源数据持久化）----------
MYSQL_HOST = os.environ.get("MYSQL_HOST", "127.0.0.1")
MYSQL_PORT = int(os.environ.get("MYSQL_PORT", "3306"))
MYSQL_USER = os.environ.get("MYSQL_USER", "system")
MYSQL_PASSWORD = os.environ.get("MYSQL_PASSWORD", "123456")
MYSQL_DATABASE = os.environ.get("MYSQL_DATABASE", "yingjianzhushou")


def ensure_dirs() -> None:
    """确保数据与模型目录存在。"""
    for d in (
        MARKDOWN_DIR,
        CHUNKS_DIR,
        MILVUS_DIR,
        MODELS_DIR,
        ASSETS_DIR,
        ASSETS_IMAGES_DIR,
        CHAT_UPLOAD_DIR,
        GENERATED_ASSETS_DIR,
        MEDIA_JOBS_DIR,
        REFLECTION_SAMPLES_JSONL.parent,
    ):
        d.mkdir(parents=True, exist_ok=True)


def require_mineru_token() -> str:
    token = (MINERU_API_TOKEN or "").strip()
    if not token:
        raise RuntimeError(
            "未配置 MinerU API Token。请在 .env 中设置 MINERU_API_TOKEN=sk-xxx "
            "或导出环境变量 MINERU_API_TOKEN。"
        )
    return token
