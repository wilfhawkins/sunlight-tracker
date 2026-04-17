"""Google Places API (New) client."""
from __future__ import annotations

from typing import Any

import httpx

from .cache import cache
from .config import settings
from .logging_config import get_logger

log = get_logger(__name__)

_FIELDS = ",".join(
    [
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.location",
        "places.outdoorSeating",
        "places.rating",
        "places.userRatingCount",
        "places.priceLevel",
        "places.googleMapsUri",
        "places.primaryType",
    ]
)

_PLACES_URL = "https://places.googleapis.com/v1/places:searchNearby"


def _cache_key(lat: float, lng: float, radius: int) -> str:
    return f"places:{lat:.4f},{lng:.4f},{radius}"


def _normalize(place: dict[str, Any]) -> dict[str, Any] | None:
    loc = place.get("location") or {}
    if loc.get("latitude") is None or loc.get("longitude") is None:
        return None
    return {
        "id": place.get("id"),
        "name": (place.get("displayName") or {}).get("text"),
        "address": place.get("formattedAddress"),
        "lat": loc.get("latitude"),
        "lng": loc.get("longitude"),
        "rating": place.get("rating"),
        "rating_count": place.get("userRatingCount"),
        "price_level": place.get("priceLevel"),
        "maps_url": place.get("googleMapsUri"),
        "type": place.get("primaryType"),
    }


async def fetch_outdoor_venues(
    lat: float | None = None,
    lng: float | None = None,
    radius_m: int | None = None,
    client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    """Return restaurants/bars with `outdoorSeating == True` near a center."""
    lat = lat if lat is not None else settings.search_lat
    lng = lng if lng is not None else settings.search_lng
    radius_m = radius_m if radius_m is not None else settings.search_radius_m

    key = _cache_key(lat, lng, radius_m)
    cached = await cache.get(key)
    if cached is not None:
        return cached

    if not settings.google_places_api_key:
        log.warning("places_no_api_key")
        return []

    payload = {
        "includedTypes": ["restaurant", "bar", "cafe"],
        "maxResultCount": 20,
        "locationRestriction": {
            "circle": {
                "center": {"latitude": lat, "longitude": lng},
                "radius": float(radius_m),
            }
        },
    }
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": settings.google_places_api_key,
        "X-Goog-FieldMask": _FIELDS,
    }

    own_client = client is None
    client = client or httpx.AsyncClient(timeout=15.0)
    try:
        resp = await client.post(_PLACES_URL, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()
    except httpx.HTTPError as exc:
        log.warning("places_failed", error=str(exc))
        return []
    finally:
        if own_client:
            await client.aclose()

    venues: list[dict[str, Any]] = []
    for place in data.get("places", []):
        if not place.get("outdoorSeating"):
            continue
        norm = _normalize(place)
        if norm is not None:
            venues.append(norm)

    await cache.set(key, venues, settings.places_cache_ttl)
    log.info("places_fetched", count=len(venues), lat=lat, lng=lng, radius_m=radius_m)
    return venues
