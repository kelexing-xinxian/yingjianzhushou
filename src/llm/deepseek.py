"""DeepSeek Chat Completions（OpenAI 兼容）。"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import config


class DeepSeekError(RuntimeError):
    pass


def _api_key() -> str:
    key = (config.DEEPSEEK_API_KEY or "").strip()
    if not key:
        raise DeepSeekError("未配置 DEEPSEEK_API_KEY，请在 .env 中设置")
    return key


def chat(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    temperature: float = 0.2,
    max_tokens: int = 1024,
    timeout: int | None = None,
) -> str:
    """调用 DeepSeek chat/completions，返回 assistant 文本。"""
    api_key = _api_key()
    base = (config.DEEPSEEK_API_BASE or "https://api.deepseek.com").rstrip("/")
    payload = {
        "model": model or config.DEEPSEEK_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout or config.DEEPSEEK_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise DeepSeekError(f"DeepSeek HTTP {exc.code}: {body[:300]}") from exc
    except Exception as exc:  # noqa: BLE001
        raise DeepSeekError(f"DeepSeek 请求失败: {exc}") from exc

    try:
        return (data["choices"][0]["message"]["content"] or "").strip()
    except (KeyError, IndexError, TypeError) as exc:
        raise DeepSeekError(f"DeepSeek 响应格式异常: {data!r}") from exc


def chat_stream(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    temperature: float = 0.2,
    max_tokens: int = 1200,
    timeout: int | None = None,
):
    """流式调用 DeepSeek，yield 文本增量。"""
    api_key = _api_key()
    base = (config.DEEPSEEK_API_BASE or "https://api.deepseek.com").rstrip("/")
    payload = {
        "model": model or config.DEEPSEEK_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": True,
    }
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "Accept": "text/event-stream",
        },
        method="POST",
    )
    try:
        resp = urllib.request.urlopen(req, timeout=timeout or config.DEEPSEEK_TIMEOUT)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise DeepSeekError(f"DeepSeek HTTP {exc.code}: {body[:300]}") from exc
    except Exception as exc:  # noqa: BLE001
        raise DeepSeekError(f"DeepSeek 流式请求失败: {exc}") from exc

    try:
        while True:
            raw = resp.readline()
            if not raw:
                break
            line = raw.decode("utf-8", errors="ignore").strip()
            if not line:
                continue
            if line.startswith(":"):
                continue
            if not line.startswith("data:"):
                continue
            data_s = line[5:].strip()
            if data_s == "[DONE]":
                break
            try:
                obj = json.loads(data_s)
            except json.JSONDecodeError:
                continue
            try:
                delta = obj["choices"][0].get("delta") or {}
                piece = delta.get("content") or ""
            except (KeyError, IndexError, TypeError):
                continue
            if piece:
                yield piece
    finally:
        try:
            resp.close()
        except Exception:  # noqa: BLE001
            pass


def chat_json(
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.1,
    max_tokens: int = 800,
) -> dict[str, Any]:
    """要求模型返回 JSON，并解析为 dict。"""
    text = chat(messages, temperature=temperature, max_tokens=max_tokens)
    s = text.strip()
    if s.startswith("```"):
        s = s.strip("`")
        if s.lower().startswith("json"):
            s = s[4:].strip()
    start = s.find("{")
    end = s.rfind("}")
    if start >= 0 and end > start:
        s = s[start : end + 1]
    try:
        obj = json.loads(s)
    except json.JSONDecodeError as exc:
        raise DeepSeekError(f"无法解析 JSON: {text[:200]}") from exc
    if not isinstance(obj, dict):
        raise DeepSeekError("JSON 不是对象")
    return obj
