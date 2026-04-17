import httpx
import pytest
import respx

from app import shadows
from app.config import settings


@pytest.mark.asyncio
@respx.mock
async def test_overpass_parses_ways_and_relations(monkeypatch):
    monkeypatch.setattr(settings, "use_seattle_buildings", False)
    respx.post(settings.overpass_url).mock(
        return_value=httpx.Response(
            200,
            json={
                "elements": [
                    {
                        "type": "way",
                        "tags": {"building": "yes", "height": "20"},
                        "geometry": [
                            {"lat": 47.6001, "lon": -122.3001},
                            {"lat": 47.6001, "lon": -122.2999},
                            {"lat": 47.5999, "lon": -122.2999},
                            {"lat": 47.5999, "lon": -122.3001},
                        ],
                    },
                    {
                        "type": "relation",
                        "tags": {"building": "yes", "building:levels": "10"},
                        "members": [
                            {
                                "role": "outer",
                                "geometry": [
                                    {"lat": 47.6010, "lon": -122.3010},
                                    {"lat": 47.6010, "lon": -122.3008},
                                    {"lat": 47.6008, "lon": -122.3008},
                                    {"lat": 47.6008, "lon": -122.3010},
                                ],
                            }
                        ],
                    },
                    {"type": "way", "tags": {}, "geometry": [{"lat": 0, "lon": 0}]},
                ]
            },
        )
    )

    idx = await shadows.load_buildings(47.6, -122.3, 500)
    assert len(idx.polygons) == 2
    assert sorted(idx.heights) == [20.0, 30.0]


@pytest.mark.asyncio
@respx.mock
async def test_overpass_failure_returns_empty(monkeypatch):
    monkeypatch.setattr(settings, "use_seattle_buildings", False)
    respx.post(settings.overpass_url).mock(side_effect=httpx.ConnectError("boom"))
    idx = await shadows.load_buildings(47.6, -122.3, 500)
    assert idx.polygons == []


@pytest.mark.asyncio
@respx.mock
async def test_seattle_source_used_when_enabled(monkeypatch):
    monkeypatch.setattr(settings, "use_seattle_buildings", True)
    respx.get(settings.seattle_buildings_url).mock(
        return_value=httpx.Response(
            200,
            json={
                "features": [
                    {
                        "properties": {"MAX_HEIGHT": 100, "MIN_HEIGHT": 0},
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [-122.3001, 47.6001],
                                    [-122.2999, 47.6001],
                                    [-122.2999, 47.5999],
                                    [-122.3001, 47.5999],
                                    [-122.3001, 47.6001],
                                ]
                            ],
                        },
                    },
                    {
                        "properties": {"MAX_HEIGHT": 50, "MIN_HEIGHT": 0},
                        "geometry": {
                            "type": "MultiPolygon",
                            "coordinates": [
                                [
                                    [
                                        [-122.3010, 47.6010],
                                        [-122.3008, 47.6010],
                                        [-122.3008, 47.6008],
                                        [-122.3010, 47.6008],
                                        [-122.3010, 47.6010],
                                    ]
                                ]
                            ],
                        },
                    },
                ]
            },
        )
    )
    idx = await shadows.load_buildings(47.6, -122.3, 500)
    assert len(idx.polygons) == 2
    # both have non-zero converted heights
    assert all(h > 0 for h in idx.heights)


@pytest.mark.asyncio
@respx.mock
async def test_seattle_failure_falls_back_to_overpass(monkeypatch):
    monkeypatch.setattr(settings, "use_seattle_buildings", True)
    respx.get(settings.seattle_buildings_url).mock(side_effect=httpx.ConnectError("x"))
    respx.post(settings.overpass_url).mock(return_value=httpx.Response(200, json={"elements": []}))
    idx = await shadows.load_buildings(47.6, -122.3, 500)
    assert idx.polygons == []
