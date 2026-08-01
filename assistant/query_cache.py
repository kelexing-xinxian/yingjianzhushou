"""阶段 1 / 7：Query 结果缓存（Redis 优先，否则进程内 TTL）。"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from typing import Any

import config


def cache_key(user_id: str, normalized_query: str) -> str:
    raw = f"{user_id or 'web_user'}|{normalized_query}"
    return "qa:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


class _MemoryTTLCache:
    def __init__(self) -> None:
        self._store: dict[str, tuple[float, str]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            item = self._store.get(key)
            if not item:
                return None
            exp, payload = item
            if time.time() > exp:
                self._store.pop(key, None)
                return None
            try:
                return json.loads(payload)
            except json.JSONDecodeError:
                return None

    def set(self, key: str, value: dict[str, Any], ttl: int) -> None:
        with self._lock:
            self._store[key] = (time.time() + max(1, ttl), json.dumps(value, ensure_ascii=False))


class QueryCache:
    def __init__(self) -> None:
        self.enabled = config.QUERY_CACHE_ENABLED
        self.ttl = config.QUERY_CACHE_TTL_SEC
        self._memory = _MemoryTTLCache()
        self._redis = None
        self.backend = "memory"
        url = config.REDIS_URL
        if url:
            try:
                import redis  # type: ignore

                client = redis.from_url(url, decode_responses=True, socket_timeout=1.5)
                client.ping()
                self._redis = client
                self.backend = "redis"
            except Exception as exc:  # noqa: BLE001
                print(f"[QueryCache] Redis 不可用，降级内存缓存: {exc}")

    def get(self, user_id: str, normalized_query: str) -> dict[str, Any] | None:
        if not self.enabled or not normalized_query:
            return None
        key = cache_key(user_id, normalized_query)
        if self._redis is not None:
            try:
                raw = self._redis.get(key)
                if raw:
                    data = json.loads(raw)
                    data["_cache_hit"] = True
                    data["_cache_backend"] = "redis"
                    return data
            except Exception as exc:  # noqa: BLE001
                print(f"[QueryCache] Redis get 失败: {exc}")
        data = self._memory.get(key)
        if data:
            data["_cache_hit"] = True
            data["_cache_backend"] = "memory"
        return data

    def set(self, user_id: str, normalized_query: str, payload: dict[str, Any]) -> None:
        if not self.enabled or not normalized_query:
            return
        key = cache_key(user_id, normalized_query)
        # 不缓存失败/空答
        if not payload.get("ok", True):
            return
        answer = (payload.get("answer") or "").strip()
        if not answer:
            return
        store = {
            "ok": True,
            "answer": payload.get("answer"),
            "hits": payload.get("hits") or [],
            "sources": payload.get("sources") or [],
            "retrieval": payload.get("retrieval") or {},
            "thinking": payload.get("thinking") or {},
            "evidence_markdown": payload.get("evidence_markdown"),
            "query": payload.get("query"),
            "pipeline_mode": payload.get("pipeline_mode") or "react",
            "intent": payload.get("intent") or {},
            "debug": payload.get("debug") or {},
            "debug_log": payload.get("debug_log") or {},
            "hallucination": payload.get("hallucination") or {},
        }
        if self._redis is not None:
            try:
                self._redis.setex(key, self.ttl, json.dumps(store, ensure_ascii=False))
                return
            except Exception as exc:  # noqa: BLE001
                print(f"[QueryCache] Redis set 失败: {exc}")
        self._memory.set(key, store, self.ttl)


_CACHE: QueryCache | None = None


def get_query_cache() -> QueryCache:
    global _CACHE
    if _CACHE is None:
        _CACHE = QueryCache()
    return _CACHE
