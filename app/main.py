"""FastAPI app exposing venue + sun + timeline endpoints."""
from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import structlog
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address
from starlette.responses import JSONResponse

from .config import settings
from .demo_data import DEMO_VENUES
from .logging_config import configure_logging, get_logger
from .places import fetch_outdoor_venues
from .shadows import BuildingIndex, is_in_sun, load_buildings
from .sun import sun_position
from .weather import cloud_cover_pct, sun_score

configure_logging()
log = get_logger(__name__)

limiter = Limiter(key_func=get_remote_address, default_limits=[settings.rate_limit])

app = FastAPI(title="Seattle Sunny Patios")
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)


@app.exception_handler(RateLimitExceeded)
async def _rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    return JSONResponse(status_code=429, content={"detail": "rate limit exceeded"})


_origins = [o.strip() for o in settings.cors_allow_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins or ["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _request_context(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex
    structlog.contextvars.bind_contextvars(request_id=rid, path=request.url.path)
    try:
        response = await call_next(request)
    finally:
        structlog.contextvars.clear_contextvars()
    response.headers["x-request-id"] = rid
    return response


def _parse_when(when: str | None) -> datetime:
    if not when:
        return datetime.now(UTC)
    try:
        dt = datetime.fromisoformat(when.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid `when`; use ISO 8601") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def _haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


async def _evaluate_venue(
    v: dict[str, Any],
    when_dt: datetime,
    index: BuildingIndex,
    cloud_pct: float | None,
) -> dict[str, Any]:
    sp = sun_position(v["lat"], v["lng"], when_dt)
    sunny = sp.is_up and is_in_sun(
        venue_lat=v["lat"],
        venue_lng=v["lng"],
        altitude_deg=sp.altitude_deg,
        azimuth_deg=sp.azimuth_deg,
        index=index,
    )
    score = sun_score(sunny, cloud_pct)
    return {
        **v,
        "sun": {
            "altitude_deg": round(sp.altitude_deg, 2),
            "azimuth_deg": round(sp.azimuth_deg, 2),
            "is_up": sp.is_up,
            "in_sun": sunny,
            "cloud_cover_pct": cloud_pct,
            "score": round(score, 3),
        },
    }


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/venues")
async def venues(
    request: Request,
    when: str | None = Query(default=None, description="ISO 8601 timestamp; defaults to now"),
    lat: float | None = None,
    lng: float | None = None,
    radius_m: int | None = None,
) -> dict[str, Any]:
    when_dt = _parse_when(when)
    center_lat = lat if lat is not None else settings.search_lat
    center_lng = lng if lng is not None else settings.search_lng
    center_radius = radius_m if radius_m is not None else settings.search_radius_m

    log.info(
        "venues_request",
        when=when_dt.isoformat(),
        lat=center_lat,
        lng=center_lng,
        radius_m=center_radius,
    )

    places = await fetch_outdoor_venues(center_lat, center_lng, center_radius)
    demo_mode = False
    if not places:
        places = list(DEMO_VENUES)
        demo_mode = True
    index = await load_buildings(center_lat, center_lng, center_radius)
    cloud_pct = await cloud_cover_pct(center_lat, center_lng, when_dt)

    results = [await _evaluate_venue(v, when_dt, index, cloud_pct) for v in places]
    results.sort(key=lambda r: (-r["sun"]["score"], -(r.get("rating") or 0)))

    return {
        "when": when_dt.isoformat(),
        "center": {"lat": center_lat, "lng": center_lng, "radius_m": center_radius},
        "cloud_cover_pct": cloud_pct,
        "demo_mode": demo_mode,
        "count": len(results),
        "venues": results,
    }


@app.get("/api/venues/{venue_id}/timeline")
async def venue_timeline(
    venue_id: str,
    lat: float = Query(..., description="venue latitude"),
    lng: float = Query(..., description="venue longitude"),
    hours: int = Query(default=3, ge=1, le=12),
    step_minutes: int = Query(default=15, ge=5, le=60),
    start: str | None = None,
) -> dict[str, Any]:
    """Return a future timeline of sun exposure for a single venue."""
    start_dt = _parse_when(start)
    index = await load_buildings(lat, lng, settings.search_radius_m)

    points: list[dict[str, Any]] = []
    steps = (hours * 60) // step_minutes
    for i in range(steps + 1):
        t = start_dt + timedelta(minutes=i * step_minutes)
        sp = sun_position(lat, lng, t)
        sunny = sp.is_up and is_in_sun(lat, lng, sp.altitude_deg, sp.azimuth_deg, index)
        cloud = await cloud_cover_pct(lat, lng, t)
        points.append(
            {
                "t": t.isoformat(),
                "altitude_deg": round(sp.altitude_deg, 2),
                "in_sun": sunny,
                "cloud_cover_pct": cloud,
                "score": round(sun_score(sunny, cloud), 3),
            }
        )
    return {"venue_id": venue_id, "lat": lat, "lng": lng, "points": points}


@app.get("/api/distance")
async def distance(
    from_lat: float, from_lng: float, to_lat: float, to_lng: float
) -> dict[str, float]:
    """Straight-line distance in meters (rough proxy for walking time)."""
    d = _haversine_m(from_lat, from_lng, to_lat, to_lng)
    # ~1.3 m/s casual walking pace
    return {"meters": round(d, 1), "walk_minutes": round(d / 1.3 / 60, 1)}


# Mount the static frontend last so /api/* routes still take precedence.
_static_dir = Path(__file__).resolve().parent.parent / "static"
if _static_dir.is_dir():
    app.mount("/", StaticFiles(directory=str(_static_dir), html=True), name="static")
