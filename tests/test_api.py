from datetime import UTC, datetime
from unittest.mock import patch
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.shadows import BuildingIndex

client = TestClient(app)


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_venues_invalid_when():
    r = client.get("/api/venues?when=not-a-date")
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_venues_endpoint_with_mocked_sources():
    fake_places = [
        {
            "id": "p1",
            "name": "Sunny Patio",
            "address": "1 Sun St",
            "lat": 47.6062,
            "lng": -122.3321,
            "rating": 4.5,
            "rating_count": 100,
            "price_level": "PRICE_LEVEL_MODERATE",
            "maps_url": "https://maps.example/p1",
            "type": "bar",
        }
    ]

    async def fake_places_fn(*a, **kw):
        return fake_places

    async def fake_index(*a, **kw):
        return BuildingIndex.build(47.6062, -122.3321, [])

    async def fake_cloud(*a, **kw):
        return 20.0

    with patch("app.main.fetch_outdoor_venues", new=fake_places_fn), patch(
        "app.main.load_buildings", new=fake_index
    ), patch("app.main.cloud_cover_pct", new=fake_cloud):
        when = datetime(2026, 6, 21, 20, 10, tzinfo=UTC).isoformat()
        r = client.get(f"/api/venues?when={quote(when)}")

    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 1
    v = body["venues"][0]
    assert v["sun"]["is_up"] is True
    assert v["sun"]["in_sun"] is True
    assert v["sun"]["cloud_cover_pct"] == 20.0
    assert v["sun"]["score"] == 0.8


@pytest.mark.asyncio
async def test_timeline_endpoint():
    async def fake_index(*a, **kw):
        return BuildingIndex.build(47.6, -122.3, [])

    async def fake_cloud(*a, **kw):
        return None

    with patch("app.main.load_buildings", new=fake_index), patch(
        "app.main.cloud_cover_pct", new=fake_cloud
    ):
        start = datetime(2026, 6, 21, 20, 0, tzinfo=UTC).isoformat()
        r = client.get(
            f"/api/venues/p1/timeline?lat=47.6&lng=-122.3&hours=2&step_minutes=30&start={quote(start)}"
        )
    assert r.status_code == 200
    body = r.json()
    assert body["venue_id"] == "p1"
    assert len(body["points"]) == 5  # 2*60/30 + 1


def test_distance_endpoint():
    r = client.get("/api/distance?from_lat=47.6062&from_lng=-122.3321&to_lat=47.6097&to_lng=-122.3331")
    assert r.status_code == 200
    body = r.json()
    assert body["meters"] > 300
    assert body["walk_minutes"] > 0


def test_request_id_header_echo():
    r = client.get("/api/health", headers={"x-request-id": "abc-123"})
    assert r.headers.get("x-request-id") == "abc-123"
