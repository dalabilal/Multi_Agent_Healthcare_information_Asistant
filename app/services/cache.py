"""Answer cache: Redis when ``REDIS_URL`` is set and reachable, otherwise an in-process LRU.

Used to avoid repeating identical (slow, paid) LLM and source-lookup calls.
Keys are SHA-256 hashes of the *inputs* of a call (question, retrieved facts or
sources, style, model), so a cached value can never be served for different
patient data: when a patient's records change, the facts change and the key
changes with them. A cache failure never breaks the chat — it just computes.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections import OrderedDict
from typing import Any, Callable

from app.config import settings

logger = logging.getLogger(__name__)

_PREFIX = "healthsync:v1:"
_MEMORY_MAX = 512


class MemoryCache:
    name = "memory"

    def __init__(self, max_items: int = _MEMORY_MAX) -> None:
        self._data: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._max = max_items

    def get(self, key: str) -> str | None:
        item = self._data.get(key)
        if item is None:
            return None
        expires, value = item
        if expires < time.monotonic():
            self._data.pop(key, None)
            return None
        self._data.move_to_end(key)
        return value

    def set(self, key: str, value: str, ttl: int) -> None:
        self._data[key] = (time.monotonic() + ttl, value)
        self._data.move_to_end(key)
        while len(self._data) > self._max:
            self._data.popitem(last=False)

    def clear(self) -> None:
        self._data.clear()


class RedisCache:
    name = "redis"

    def __init__(self, client: Any) -> None:
        self._client = client

    def get(self, key: str) -> str | None:
        return self._client.get(key)

    def set(self, key: str, value: str, ttl: int) -> None:
        self._client.setex(key, ttl, value)

    def clear(self) -> None:
        for key in self._client.scan_iter(f"{_PREFIX}*"):
            self._client.delete(key)


_backend: Any = None
_backend_url: str | None = None


def _build_backend() -> Any:
    url = (settings.redis_url or "").strip()
    if url:
        try:
            import redis

            client = redis.Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1, decode_responses=True)
            client.ping()
            logger.info("Answer cache: Redis")
            return RedisCache(client)
        except Exception as exc:
            logger.warning("Redis unavailable (%s); using the in-memory cache instead", exc)
    return MemoryCache()


def get_backend() -> Any:
    global _backend, _backend_url
    if _backend is None or _backend_url != settings.redis_url:
        _backend, _backend_url = _build_backend(), settings.redis_url
    return _backend


def make_key(namespace: str, *parts: Any) -> str:
    raw = json.dumps([settings.openrouter_model, parts], sort_keys=True, ensure_ascii=False, default=str)
    return f"{_PREFIX}{namespace}:{hashlib.sha256(raw.encode()).hexdigest()}"


def cached(namespace: str, parts: tuple, compute: Callable[[], Any], ttl: int | None = None) -> Any:
    """Return the cached JSON value for ``parts`` or compute, store and return it.

    Exceptions from ``compute`` propagate and are never cached.
    """
    ttl = ttl or settings.cache_ttl_seconds
    key = make_key(namespace, *parts)
    backend = get_backend()
    try:
        hit = backend.get(key)
        if hit is not None:
            return json.loads(hit)
    except Exception as exc:
        logger.warning("Cache read failed: %s", exc)
    value = compute()
    try:
        backend.set(key, json.dumps(value, ensure_ascii=False, default=str), ttl)
    except Exception as exc:
        logger.warning("Cache write failed: %s", exc)
    return value


def reset_for_tests() -> None:
    global _backend, _backend_url
    _backend, _backend_url = None, None
