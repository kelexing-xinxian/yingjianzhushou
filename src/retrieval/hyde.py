"""HyDE：用 DeepSeek 生成假设性文档，再走文档向量检索。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from src.llm.deepseek import DeepSeekError, chat

_HYDE_PROMPT = """你是讯飞智能办公本产品说明书作者。
请针对检索问题，写一段 80～150 字的中文「假设说明书段落」（可含参数/步骤口吻）。
注意：这是假想文档，仅用于向量检索，不要求事实绝对正确；不要写“根据假设”等元话术；不要列大纲。
问题：{query}
直接输出段落正文："""


def generate_hyde_document(query: str) -> str | None:
    """生成假设文档；失败返回 None（由上层跳过 HyDE）。"""
    q = (query or "").strip()
    if not q or not config.RETRIEVAL_ENABLE_HYDE:
        return None
    try:
        text = chat(
            [
                {"role": "system", "content": "你擅长撰写简洁的产品说明书段落。"},
                {"role": "user", "content": _HYDE_PROMPT.format(query=q)},
            ],
            temperature=0.4,
            max_tokens=280,
        )
        text = (text or "").strip()
        return text[:400] if text else None
    except DeepSeekError as exc:
        print(f"[Retrieval] HyDE 跳过：{exc}")
        return None
