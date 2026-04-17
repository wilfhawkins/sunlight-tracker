"""Application configuration loaded from environment variables."""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    google_places_api_key: str = ""

    # Seattle downtown default
    search_lat: float = 47.6062
    search_lng: float = -122.3321
    search_radius_m: int = 4000

    # Building data
    overpass_url: str = "https://overpass-api.de/api/interpreter"
    seattle_buildings_url: str = (
        "https://services.arcgis.com/ZOyb2t4B0UYuYNYH/arcgis/rest/services/"
        "Building_Outlines/FeatureServer/0/query"
    )
    use_seattle_buildings: bool = True
    # Disable shadow modeling on memory/CPU-constrained hosts (e.g. Render free tier).
    # When false, sun is considered visible whenever the sun is above the horizon.
    enable_shadows: bool = True

    # Weather
    open_meteo_url: str = "https://api.open-meteo.com/v1/forecast"
    enable_weather: bool = True

    # Cache
    places_cache_ttl: int = 86400
    buildings_cache_ttl: int = 604800
    weather_cache_ttl: int = 600
    upstash_redis_rest_url: str = ""
    upstash_redis_rest_token: str = ""

    # Security
    cors_allow_origins: str = "*"
    rate_limit: str = "60/minute"

    # Logging
    log_level: str = "INFO"
    log_json: bool = False


settings = Settings()

