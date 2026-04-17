"""Async cache abstraction.

Backed by Upstash Redis (REST) when `UPSTASH_REDIS_REST_URL` and
`UPSTASH_REDIS_REST_TOKEN` are configured; otherwise falls back to an
in-process `cachetools.TTLCache`. Values are JSON-serialized.

This is deliberately tiny — get/set with TTL is all we need.
"""
from __future__ import annotations

import json
from typing import Any

import httpx
from cachetools import TTLCache

from .config import settings
from .logging_config import get_logger

log = get_logger(__name__)


class _MemoryCache:
    def __init__(self, maxsize: int = 256) -> None:
        # We keep one TTLCache per ttl bucket to keep semantics correct.
        self._buckets: dict[int, TTLCache] = {}
        self._maxsize = maxsize

    def _bucket(self, ttl: int) -> TTLCache:
        if ttl not in self._buckets:
            self._buckets[ttl] = TTLCache(maxsize=self._maxsize, ttl=ttl)
        return self._buckets[ttl]

    async def get(self, key: str) -> Any | None:
        for bucket in self._buckets.values():
            if key in bucket:
                return bucket[key]
        return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self._bucket(ttl)[key] = value

    async def clear(self) -> None:
        self._buckets.clear()


class _UpstashCache:
    def __init__(self, url: str, token: str) -> None:
        self._url = url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}

    async def get(self, key: str) -> Any | None:
        async with httpx.AsyncClient(timeout=5.0) as c:
            try:
                r = await c.get(f"{self._url}/get/{key}", headers=self._headers)
                r.raise_for_status()
            except httpx.HTTPError as exc:
                log.warning("upstash_get_failed", key=key, error=str(exc))
                return None
        result = r.json().get("result")
        if result is None:
            return None
        try:
            return json.loads(result)
        except json.JSONDecodeError:
            return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        body = json.dumps(value, separators=(",", ":"))
        async with httpx.AsyncClient(timeout=5.0) as c:
            try:
                r = await c.post(
                    f"{self._url}/set/{key}",
                    headers=self._headers,
                    params={"EX": ttl},
                    content=body,
                )
                r.raise_for_status()
            except httpx.HTTPError as exc:
                log.warning("upstash_set_failed", key=key, error=str(exc))

    async def clear(self) -> None:  # pragma: no cover - admin only
        async with httpx.AsyncClient(timeout=5.0) as c:
            await c.get(f"{self._url}/flushdb", headers=self._headers)


def _build_cache() -> _MemoryCache | _UpstashCache:
    if settings.upstash_redis_rest_url and settings.upstash_redis_rest_token:
        log.info("cache_backend", backend="upstash")
        return _UpstashCache(
            settings.upstash_redis_rest_url, settings.upstash_redis_rest_token
        )
    log.info("cache_backend", backend="memory")
    return _MemoryCache()


cache: _MemoryCache | _UpstashCache = _build_cache()
