"""Pytest fixtures: reset the in-memory cache between tests for isolation."""
from __future__ import annotations

import pytest

from app import cache as cache_mod


@pytest.fixture(autouse=True)
def _reset_memory_cache():
    if isinstance(cache_mod.cache, cache_mod._MemoryCache):
        cache_mod.cache._buckets.clear()
    yield
    if isinstance(cache_mod.cache, cache_mod._MemoryCache):
        cache_mod.cache._buckets.clear()
