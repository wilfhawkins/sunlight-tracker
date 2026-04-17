import httpx
import pytest
import respx

from app import places
from app.config import settings


@pytest.mark.asyncio
async def test_no_api_key_returns_empty(monkeypatch):
    monkeypatch.setattr(settings, "google_places_api_key", "")
    result = await places.fetch_outdoor_venues(47.6, -122.3, 1000)
    assert result == []


@pytest.mark.asyncio
@respx.mock
async def test_filters_outdoor_seating(monkeypatch):
    monkeypatch.setattr(settings, "google_places_api_key", "fake-key")
    respx.post("https://places.googleapis.com/v1/places:searchNearby").mock(
        return_value=httpx.Response(
            200,
            json={
                "places": [
                    {
                        "id": "a",
                        "displayName": {"text": "Patio Bar"},
                        "formattedAddress": "1 A St",
                        "location": {"latitude": 47.6, "longitude": -122.3},
                        "outdoorSeating": True,
                        "rating": 4.2,
                        "userRatingCount": 10,
                    },
                    {
                        "id": "b",
                        "displayName": {"text": "Indoor"},
                        "location": {"latitude": 47.6, "longitude": -122.3},
                        "outdoorSeating": False,
                    },
                    {
                        "id": "c",
                        "displayName": {"text": "No Location"},
                        "outdoorSeating": True,
                    },
                ]
            },
        )
    )
    result = await places.fetch_outdoor_venues(47.6, -122.3, 1000)
    assert len(result) == 1
    assert result[0]["name"] == "Patio Bar"


@pytest.mark.asyncio
@respx.mock
async def test_http_failure_returns_empty(monkeypatch):
    monkeypatch.setattr(settings, "google_places_api_key", "fake-key")
    respx.post("https://places.googleapis.com/v1/places:searchNearby").mock(
        side_effect=httpx.ConnectError("nope")
    )
    assert await places.fetch_outdoor_venues(47.6, -122.3, 1000) == []


@pytest.mark.asyncio
async def test_cache_hit_skips_http(monkeypatch):
    monkeypatch.setattr(settings, "google_places_api_key", "fake-key")
    from app.cache import cache

    cached = [{"id": "x", "name": "Cached"}]
    await cache.set(places._cache_key(47.6, -122.3, 1000), cached, 60)
    # No respx mock installed, so any HTTP would fail
    result = await places.fetch_outdoor_venues(47.6, -122.3, 1000)
    assert result == cached
