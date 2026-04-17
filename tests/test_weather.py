from datetime import UTC

import httpx
import pytest
import respx

from app import weather
from app.config import settings


@pytest.mark.asyncio
async def test_disabled_returns_none(monkeypatch):
    monkeypatch.setattr(settings, "enable_weather", False)
    from datetime import datetime

    assert await weather.cloud_cover_pct(47.6, -122.3, datetime.now(UTC)) is None


@pytest.mark.asyncio
@respx.mock
async def test_returns_cloud_cover(monkeypatch):
    monkeypatch.setattr(settings, "enable_weather", True)
    respx.get(settings.open_meteo_url).mock(
        return_value=httpx.Response(200, json={"hourly": {"cloud_cover": [42]}})
    )
    from datetime import datetime

    pct = await weather.cloud_cover_pct(47.6, -122.3, datetime(2026, 6, 21, 19, tzinfo=UTC))
    assert pct == 42.0


@pytest.mark.asyncio
@respx.mock
async def test_failure_returns_none(monkeypatch):
    monkeypatch.setattr(settings, "enable_weather", True)
    respx.get(settings.open_meteo_url).mock(side_effect=httpx.ConnectError("x"))
    from datetime import datetime

    assert await weather.cloud_cover_pct(47.6, -122.3, datetime.now(UTC)) is None


def test_sun_score_geometry_only():
    assert weather.sun_score(False, None) == 0.0
    assert weather.sun_score(False, 0.0) == 0.0


def test_sun_score_no_clouds_data():
    assert weather.sun_score(True, None) == 1.0


def test_sun_score_blends_clouds():
    assert weather.sun_score(True, 0) == 1.0
    assert weather.sun_score(True, 100) == 0.0
    assert weather.sun_score(True, 50) == 0.5


def test_sun_score_clamps():
    assert weather.sun_score(True, 150) == 0.0
    assert weather.sun_score(True, -10) == 1.0
