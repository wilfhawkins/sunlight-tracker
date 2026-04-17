import pytest

from app import cache as cache_mod


@pytest.mark.asyncio
async def test_memory_cache_set_get():
    c = cache_mod._MemoryCache()
    await c.set("k", {"a": 1}, ttl=60)
    assert await c.get("k") == {"a": 1}


@pytest.mark.asyncio
async def test_memory_cache_miss_returns_none():
    c = cache_mod._MemoryCache()
    assert await c.get("missing") is None


@pytest.mark.asyncio
async def test_memory_cache_clear():
    c = cache_mod._MemoryCache()
    await c.set("k", "v", ttl=60)
    await c.clear()
    assert await c.get("k") is None
