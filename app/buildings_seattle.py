"""Seattle Open Data building footprints.

Pulls the City of Seattle "Building Outlines" feature service, which exposes
LIDAR-derived `MAX_HEIGHT` (feet) and `MIN_HEIGHT` per building. We convert
to meters and return GeoJSON-ish polygons in lat/lng.

Cached aggressively because this dataset only changes a few times per year.
"""
from __future__ import annotations

from typing import Any

import httpx

from .cache import cache
from .config import settings
from .logging_config import get_logger

log = get_logger(__name__)

FEET_TO_M = 0.3048


def _key(lat: float, lng: float, radius_m: int) -> str:
    return f"seattle_buildings:{lat:.4f},{lng:.4f},{radius_m}"


def _envelope(lat: float, lng: float, radius_m: int) -> str:
    """Build a rough lat/lng bounding box around (lat,lng) with given radius."""
    # ~111_320 m per degree latitude; longitude shrinks with cos(lat)
    import math

    dlat = radius_m / 111_320.0
    dlng = radius_m / (111_320.0 * max(math.cos(math.radians(lat)), 1e-6))
    xmin, ymin, xmax, ymax = lng - dlng, lat - dlat, lng + dlng, lat + dlat
    return f"{xmin},{ymin},{xmax},{ymax}"


async def fetch_seattle_buildings(
    lat: float,
    lng: float,
    radius_m: int,
    client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]] | None:
    """Return list of {height_m, polygon: [(lat,lng), ...]} or None on failure.

    Returning None lets callers fall back to OSM/Overpass.
    """
    key = _key(lat, lng, radius_m)
    cached = await cache.get(key)
    if cached is not None:
        return cached

    params = {
        "where": "1=1",
        "outFields": "MAX_HEIGHT,MIN_HEIGHT",
        "geometry": _envelope(lat, lng, radius_m),
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "outSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "f": "geojson",
        "resultRecordCount": "2000",
    }

    own = client is None
    client = client or httpx.AsyncClient(timeout=30.0)
    try:
        resp = await client.get(settings.seattle_buildings_url, params=params)
        resp.raise_for_status()
        data = resp.json()
    except httpx.HTTPError as exc:
        log.warning("seattle_buildings_failed", error=str(exc))
        return None
    finally:
        if own:
            await client.aclose()

    out: list[dict[str, Any]] = []
    for feat in data.get("features", []):
        props = feat.get("properties") or {}
        max_h_ft = props.get("MAX_HEIGHT")
        min_h_ft = props.get("MIN_HEIGHT") or 0
        if max_h_ft is None:
            continue
        height_m = (float(max_h_ft) - float(min_h_ft)) * FEET_TO_M
        if height_m <= 0:
            continue

        geom = feat.get("geometry") or {}
        gtype = geom.get("type")
        rings: list[list[list[float]]] = []
        if gtype == "Polygon":
            rings = geom.get("coordinates") or []
        elif gtype == "MultiPolygon":
            for poly in geom.get("coordinates") or []:
                rings.extend(poly)
        else:
            continue

        if not rings:
            continue
        # outer ring only
        outer = rings[0]
        polygon_latlng = [(pt[1], pt[0]) for pt in outer if len(pt) >= 2]
        if len(polygon_latlng) < 3:
            continue
        out.append({"height_m": height_m, "polygon": polygon_latlng})

    log.info("seattle_buildings_loaded", count=len(out))
    await cache.set(key, out, settings.buildings_cache_ttl)
    return out
