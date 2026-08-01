# RAG 知识库构建指南

本讲义说明如何从原始文档构建可检索的 RAG 知识库，并配套可运行流水线。样例语料为目录中的 `T2使用说明书.pdf`。

## 整体流程

```text
PDF/DOCX ──► MinerU 云端 API ──► Markdown ──► 智能切块 ──► BGE 向量化 ──► Milvus 存储 ──► TopK 检索
```

对应代码：

| 步骤 | 模块 | 说明 |
|------|------|------|
| 1 文档转 Markdown | `src/parse_mineru.py` | MinerU 云端 API（Token 鉴权） |
| 2 智能切块 | `src/chunking.py` | 标题感知 + 递归切分 |
| 3 文本向量化 | `src/embedding.py` | `modelscope download` 拉 BGE |
| 4 向量存储 | `src/milvus_store.py` | Milvus Lite 本地入库 |
| 一键构建 | `scripts/build_kb.py` | 串联四步 |
| 检索验证 | `scripts/search_demo.py` | 问句 → TopK 片段 |

参数统一在 `config.py`；API Token 放在 `.env`（已加入 `.gitignore`）。

---

## 0. 环境准备

### 要求

- Python **3.10–3.13**（建议 Conda 新建独立环境）
- 网络可访问：`mineru.net`、ModelScope
- 磁盘：BGE 模型约 **1GB+**，建议预留数 GB
- Windows / Linux / macOS 均可

### 安装依赖

```bash
pip install -r requirements.txt
pip install modelscope
```

### 配置 MinerU API Token

在项目根目录 `.env`：

```bash
MINERU_API_TOKEN=sk-你的Token
```

Token 在 [MinerU API 管理页](https://mineru.net/apiManage/token) 创建。本流水线启动时由 `config.py` 自动加载 `.env`。

---

## 1. 文档转换成 Markdown（MinerU 云端 API）

### 目的

把 PDF、DOCX 等版式文档转为结构清晰的 Markdown，便于切块与检索。

### 调用方式（精准解析）

无需本机安装 `mineru[all]`。流程：

1. `POST /api/v4/file-urls/batch` 申请上传链接（Header: `Authorization: Bearer <token>`）
2. `PUT` 上传本地文件
3. 轮询 `GET /api/v4/extract-results/batch/{batch_id}`
4. 下载 `full_zip_url`，解压取出 `full.md`

对应实现：`src/parse_mineru.py`。

### Python 封装

```python
from src.parse_mineru import parse_document
import config

md_files = parse_document(config.SAMPLE_PDF, config.MARKDOWN_DIR)
```

输出目录：`data/markdown/*.md`。默认云端模型版本 `vlm`（`config.MINERU_MODEL_VERSION`）。

### 常见问题

| 现象 | 处理 |
|------|------|
| `未配置 MinerU API Token` | 检查 `.env` 中 `MINERU_API_TOKEN` |
| `A0202` / Token 无效 | 到官网重新生成 Token 并更新 `.env` |
| 解析超时 | 增大 `MINERU_POLL_TIMEOUT`；确认文件 ≤200MB、≤200 页 |
| 上传失败 | 检查网络；勿手动加 Content-Type |

---

## 2. 智能切块处理

### 目的

把长 Markdown 拆成语义相对完整的小段（chunk）。切块质量直接影响检索命中率。

### 为什么不能只按固定字数切？

- 会从章节标题中间切断，破坏上下文；
- 表格、列表被割裂后，单独一块难以理解；
- 缺失「所属章节」元数据，召回后难追溯来源。

### 本项目算法

1. **按标题建段**：识别 `#` / `##` / `###` …，维护标题栈，得到 `heading_path`。
2. **超长再切**：超过 `CHUNK_SIZE`（默认 500）时，按段落 → 句子 → 硬切，保留 `CHUNK_OVERLAP`（默认 80）。
3. **写出 JSONL**：`data/chunks/chunks.jsonl`。

字段示例：

```json
{
  "chunk_id": "uuid...",
  "text": "## 电源与接口\n请长按电源键...",
  "source": "data/markdown/T2使用说明书.md",
  "heading_path": "第一章 新手入门 > 电源与接口",
  "char_len": 256
}
```

调参见 `config.py` 中 `CHUNK_SIZE` / `CHUNK_OVERLAP`。

```bash
python -m src.chunking
```

---

## 3. 文本转化成向量（BGE + ModelScope CLI）

### 目的

用中文语义向量表示每个 chunk。

### 下载（推荐命令）

```bash
pip install modelscope
modelscope download --model BAAI/bge-large-zh-v1.5 --local_dir models/bge-large-zh-v1.5
```

流水线内等价调用：`src/embedding.py` → `download_bge_model()`。

### 模型要点

- ID：`BAAI/bge-large-zh-v1.5`
- 维度：**1024**
- 文档向量：不加指令前缀
- 查询向量：前缀 `为这个句子生成表示以用于检索相关文章：`
- `normalize_embeddings=True`，Milvus 用 **COSINE**

```python
from src.embedding import download_bge_model, encode_documents, encode_queries

download_bge_model()
doc_vecs = encode_documents(["文档段落..."])
q_vecs = encode_queries(["如何开机"])
```

---

## 4. Milvus 向量存储

### 本培训默认：Milvus Lite

```python
from pymilvus import MilvusClient

client = MilvusClient("data/milvus/rag.db")
```

- Collection：`rag_kb`
- 维度：`1024`，度量：`COSINE`
- 字段：`id`, `vector`, `text`, `source`, `heading_path`, `chunk_id`

生产可改为 Milvus Standalone / Cluster，将 uri 换成服务地址即可。

---

## 5. 一键构建与检索验证

```bash
# 解析 T2使用说明书.pdf → 切块 → modelscope 下 BGE → 写入 Milvus
python scripts/build_kb.py

# 指定文档 / 跳过步骤
python scripts/build_kb.py -i "全套资料.docx"
python scripts/build_kb.py --skip-parse
python scripts/build_kb.py --skip-download

# 检索
python scripts/search_demo.py -q "如何开机"
python scripts/search_demo.py -q "电磁笔怎么用" -k 5
```

---

## 参数速查

| 配置项 | 默认值 | 含义 |
|--------|--------|------|
| `MINERU_API_TOKEN` | `.env` | MinerU 云端 Token |
| `MINERU_MODEL_VERSION` | `vlm` | 云端模型 pipeline/vlm |
| `CHUNK_SIZE` | `500` | 单块最大字符数 |
| `CHUNK_OVERLAP` | `80` | 切块重叠 |
| `BGE_MODEL_ID` | `BAAI/bge-large-zh-v1.5` | ModelScope 模型 ID |
| `BGE_DIM` | `1024` | 向量维度 |
| `COLLECTION_NAME` | `rag_kb` | Milvus 集合名 |
| `SEARCH_TOP_K` | `5` | 默认召回条数 |

---

## 目录结构

```text
rag检索与切片/
├── RAG知识库构建指南.md
├── requirements.txt
├── config.py
├── .env                      # MINERU_API_TOKEN（勿公开）
├── T2使用说明书.pdf
├── src/
│   ├── parse_mineru.py       # MinerU API
│   ├── chunking.py
│   ├── embedding.py          # modelscope download + encode
│   └── milvus_store.py
├── scripts/
│   ├── build_kb.py
│   └── search_demo.py
├── data/
│   ├── markdown/
│   ├── chunks/chunks.jsonl
│   └── milvus/rag.db
└── models/bge-large-zh-v1.5/
```

---

## 故障排查

1. **Token 错误**：更新 `.env` 后重跑；勿把 Token 提交到 Git。
2. **modelscope 命令不存在**：`pip install modelscope`，确认 Scripts 在 PATH。
3. **向量维度不符**：确认使用 `bge-large-zh-v1.5` 且 `BGE_DIM=1024`。
4. **Milvus 无结果**：先成功跑完 `build_kb.py`，确认 `data/milvus/rag.db` 存在。
5. **召回差**：检查 query 是否走 `encode_queries`（带指令前缀）；适当调大切块。
