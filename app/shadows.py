"""Building-shadow modeling with shapely.

Two data sources are supported:

* `app.buildings_seattle.fetch_seattle_buildings` (LIDAR heights, accurate)
* OSM/Overpass (fallback; height tags are sparse)

The active source is chosen by `settings.use_seattle_buildings` and whether
the Seattle fetch returns data.

Shadow test
-----------
A building of height H casts a shadow of length `H / tan(altitude)` along
the direction *away from* the sun. So from a venue, we cast a ray *toward*
the sun (azimuth direction) and check whether it intersects any building
within `H / tan(altitude)` meters of the venue.

We project everything to a local equirectangular meters frame anchored at
the search center, then use a `shapely.STRtree` for fast spatial queries.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx
from shapely.geometry import LineString, Point, Polygon
from shapely.strtree import STRtree

from .buildings_seattle import fetch_seattle_buildings
from .cache import cache
from .config import settings
from .logging_config import get_logger

log = get_logger(__name__)

EARTH_R = 6_378_137.0  # meters
DEFAULT_LEVEL_HEIGHT_M = 3.0
DEFAULT_BUILDING_HEIGHT_M = 9.0


@dataclass(frozen=True)
class Building:
    height_m: float
    polygon_xy: tuple[tuple[float, float], ...]


@dataclass
class BuildingIndex:
    """STRtree-backed spatial index over Buildings, anchored at an origin."""

    origin_lat: float
    origin_lng: float
    polygons: list[Polygon] = field(default_factory=list)
    heights: list[float] = field(default_factory=list)
    tree: STRtree | None = None

    @classmethod
    def build(
        cls, origin_lat: float, origin_lng: float, buildings: list[Building]
    ) -> BuildingIndex:
        polygons: list[Polygon] = []
        heights: list[float] = []
        for b in buildings:
            if len(b.polygon_xy) < 3:
                continue
            try:
                poly = Polygon(b.polygon_xy)
            except (ValueError, TypeError):
                continue
            if not poly.is_valid or poly.is_empty:
                continue
            polygons.append(poly)
            heights.append(b.height_m)
        tree = STRtree(polygons) if polygons else None
        return cls(
            origin_lat=origin_lat,
            origin_lng=origin_lng,
            polygons=polygons,
            heights=heights,
            tree=tree,
        )

    @property
    def max_height(self) -> float:
        return max(self.heights, default=0.0)


def _parse_height(tags: dict[str, Any]) -> float:
    raw = tags.get("height")
    if raw:
        try:
            return float(str(raw).split()[0])
        except ValueError:
            pass
    levels = tags.get("building:levels")
    if levels:
        try:
            return float(levels) * DEFAULT_LEVEL_HEIGHT_M
        except ValueError:
            pass
    return DEFAULT_BUILDING_HEIGHT_M


def latlng_to_xy(lat: float, lng: float, lat0: float, lng0: float) -> tuple[float, float]:
    """Project lat/lng to local meters using equirectangular approximation."""
    x = math.radians(lng - lng0) * EARTH_R * math.cos(math.radians(lat0))
    y = math.radians(lat - lat0) * EARTH_R
    return x, y


def _polygon_latlng_to_xy(
    polygon: Sequence[tuple[float, float]], lat0: float, lng0: float
) -> tuple[tuple[float, float], ...]:
    return tuple(latlng_to_xy(la, ln, lat0, lng0) for la, ln in polygon)


async def _fetch_overpass_buildings(
    lat: float, lng: float, radius_m: int, client: httpx.AsyncClient | None = None
) -> list[dict[str, Any]]:
    key = f"overpass_buildings:{lat:.4f},{lng:.4f},{radius_m}"
    cached = await cache.get(key)
    if cached is not None:
        return cached

    query = f"""
    [out:json][timeout:25];
    (
      way["building"](around:{radius_m},{lat},{lng});
      relation["building"](around:{radius_m},{lat},{lng});
    );
    out body geom;
    """
    own = client is None
    client = client or httpx.AsyncClient(timeout=30.0)
    try:
        resp = await client.post(settings.overpass_url, data={"data": query})
        resp.raise_for_status()
        data = resp.json()
    except httpx.HTTPError as exc:
        log.warning("overpass_failed", error=str(exc))
        return []
    finally:
        if own:
            await client.aclose()

    out: list[dict[str, Any]] = []
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        height = _parse_height(tags)
        coords: list[tuple[float, float]] = []
        if el.get("type") == "way":
            for node in el.get("geometry") or []:
                coords.append((node["lat"], node["lon"]))
        elif el.get("type") == "relation":
            for member in el.get("members") or []:
                if member.get("role") != "outer":
                    continue
                for node in member.get("geometry") or []:
                    coords.append((node["lat"], node["lon"]))
        if len(coords) < 3:
            continue
        out.append({"height_m": height, "polygon": coords})

    await cache.set(key, out, settings.buildings_cache_ttl)
    return out


async def load_buildings(
    lat: float,
    lng: float,
    radius_m: int,
    client: httpx.AsyncClient | None = None,
) -> BuildingIndex:
    """Load buildings from the best available source and build a spatial index."""
    if not settings.enable_shadows:
        log.info("buildings_skipped", reason="shadows_disabled")
        return BuildingIndex.build(lat, lng, [])
    raw: list[dict[str, Any]] | None = None
    source = "overpass"
    if settings.use_seattle_buildings:
        raw = await fetch_seattle_buildings(lat, lng, radius_m, client=client)
        if raw:
            source = "seattle_open_data"
    if not raw:
        raw = await _fetch_overpass_buildings(lat, lng, radius_m, client=client)

    buildings: list[Building] = []
    for item in raw:
        polygon_xy = _polygon_latlng_to_xy(item["polygon"], lat, lng)
        if len(polygon_xy) < 3:
            continue
        buildings.append(
            Building(height_m=float(item["height_m"]), polygon_xy=polygon_xy)
        )

    log.info("buildings_loaded", source=source, count=len(buildings))
    return BuildingIndex.build(lat, lng, buildings)


def is_in_sun(
    venue_lat: float,
    venue_lng: float,
    altitude_deg: float,
    azimuth_deg: float,
    index: BuildingIndex,
) -> bool:
    """Return True if the venue is unshaded for the given sun position."""
    if altitude_deg <= 0:
        return False
    tan_alt = math.tan(math.radians(altitude_deg))
    if tan_alt <= 1e-6:
        return False
    if not index.polygons or index.tree is None:
        return True

    vx, vy = latlng_to_xy(venue_lat, venue_lng, index.origin_lat, index.origin_lng)
    az = math.radians(azimuth_deg)
    dir_x = math.sin(az)
    dir_y = math.cos(az)

    max_len = index.max_height / tan_alt
    if max_len <= 0:
        return True

    end = (vx + dir_x * max_len, vy + dir_y * max_len)
    ray = LineString([(vx, vy), end])
    venue_pt = Point(vx, vy)

    candidates = index.tree.query(ray)
    for i in candidates:
        idx = int(i)
        height = index.heights[idx]
        max_block_dist = height / tan_alt
        poly = index.polygons[idx]
        if poly.distance(venue_pt) > max_block_dist:
            continue
        if poly.intersects(ray):
            return False
    return True
