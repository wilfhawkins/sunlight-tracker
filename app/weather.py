"""Open-Meteo weather client.

Returns current cloud cover (%) for a coordinate. Free, no API key required.
Cached briefly to avoid hammering the upstream.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from .cache import cache
from .config import settings
from .logging_config import get_logger

log = get_logger(__name__)


def _key(lat: float, lng: float, when_iso: str) -> str:
    # round time to nearest hour for cache hit rate
    return f"weather:{lat:.3f},{lng:.3f}:{when_iso[:13]}"


async def cloud_cover_pct(
    lat: float,
    lng: float,
    when: datetime,
    client: httpx.AsyncClient | None = None,
) -> float | None:
    """Return cloud cover percentage (0-100) at `when`, or None on failure.

    `when` must be timezone-aware.
    """
    if not settings.enable_weather:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    when_utc = when.astimezone(UTC)
    iso = when_utc.isoformat()
    key = _key(lat, lng, iso)

    cached = await cache.get(key)
    if cached is not None:
        return float(cached)

    params: dict[str, Any] = {
        "latitude": lat,
        "longitude": lng,
        "hourly": "cloud_cover",
        "start_hour": when_utc.strftime("%Y-%m-%dT%H:00"),
        "end_hour": when_utc.strftime("%Y-%m-%dT%H:00"),
        "timezone": "UTC",
    }

    own = client is None
    client = client or httpx.AsyncClient(timeout=10.0)
    try:
        resp = await client.get(settings.open_meteo_url, params=params)
        resp.raise_for_status()
        data = resp.json()
    except httpx.HTTPError as exc:
        log.warning("open_meteo_failed", error=str(exc))
        return None
    finally:
        if own:
            await client.aclose()

    hourly = data.get("hourly") or {}
    values = hourly.get("cloud_cover") or []
    if not values:
        return None
    pct = float(values[0])
    await cache.set(key, pct, settings.weather_cache_ttl)
    return pct


def sun_score(in_sun: bool, cloud_pct: float | None) -> float:
    """Combine geometric sun-exposure with cloud cover into a 0-1 score.

    * If geometrically shaded: 0.
    * If sunny and cloud data unavailable: 1.
    * Otherwise: (1 - cloud_pct/100), clamped.
    """
    if not in_sun:
        return 0.0
    if cloud_pct is None:
        return 1.0
    return max(0.0, min(1.0, 1.0 - cloud_pct / 100.0))
