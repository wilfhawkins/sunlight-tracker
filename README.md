# Seattle Sunny Patios

A small web app that finds Seattle bars, restaurants, and cafés with
**outdoor seating** and tells you which ones are **actually in the sun** —
right now or at any time you pick — accounting for both **building shadows**
and **cloud cover**.

## Features

- 🗺️ Map + list view (Leaflet, OpenStreetMap tiles).
- 🌞 Sun position via [`astral`](https://astral.readthedocs.io/).
- 🏙️ Building shadows from **Seattle Open Data** building outlines (LIDAR
  `MAX_HEIGHT`), with OSM/Overpass as fallback. Spatial queries via
  `shapely.STRtree`.
- ☁️ Cloud cover from [Open-Meteo](https://open-meteo.com/) (no API key).
- 📈 Per-venue 3-hour sun timeline (`/api/venues/{id}/timeline`).
- 📍 Geolocation, walking-distance estimates, shareable URL state, pan-to-
  re-search.
- ⚡ Cache abstraction: in-memory by default, Upstash Redis (REST) when env
  vars are set — works seamlessly on Vercel.
- 🛡️ Per-IP rate limiting (`slowapi`), env-driven CORS, structured logs
  (`structlog`), per-request `x-request-id`.
- ✅ CI: `ruff` + `mypy` + `pytest` with **80% coverage gate**
  (currently 91%).

## Architecture

```
┌─────────────┐    /api/venues               ┌──────────────────────────┐
│ static UI   │ ──/api/venues/{id}/timeline  │ FastAPI (Python)         │
│ (Leaflet)   │    /api/distance             │                          │
└─────────────┘ ────────────────────────────►│  • places.py  → Google   │
                                             │  • weather.py → OpenMeteo│
                                             │  • shadows.py → STRtree  │
                                             │       ├ Seattle Open Data│
                                             │       └ OSM Overpass     │
                                             │  • sun.py     → astral   │
                                             │  • cache.py   → Upstash  │
                                             │                  / memory│
                                             └──────────────────────────┘
```

The sun-on-patio test casts a ray from each venue toward the sun azimuth
and intersects it against nearby building footprints (only those tall enough
to cast a shadow that reaches the venue, given the current sun altitude).
The final `score` per venue is `geometric_sun × (1 − cloud_cover)`.

## Quickstart

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # then set GOOGLE_PLACES_API_KEY

uvicorn app.main:app --reload --port 8000
python -m http.server --directory static 5173
```

Open http://localhost:5173. Configure CORS for cross-origin dev or run both
through a single port via Vercel CLI.

## Tests / lint / types

```powershell
ruff check .
mypy app
pytest --cov=app --cov-fail-under=80
```

CI runs the same three commands on every PR
([.github/workflows/ci.yml](.github/workflows/ci.yml)).

## Deploy to Vercel

1. `npm i -g vercel && vercel link`
2. In the Vercel dashboard, set:
   - `GOOGLE_PLACES_API_KEY` (required)
   - `UPSTASH_REDIS_REST_URL` + `UPSTASH_REDIS_REST_TOKEN` (recommended —
     keeps cached Places/buildings/weather data warm across cold starts)
   - `CORS_ALLOW_ORIGINS=https://your-domain.vercel.app`
   - `RATE_LIMIT=60/minute`
   - `LOG_JSON=true`
3. `vercel --prod`

`vercel.json` routes `/api/*` to the Python function and everything else to
`static/`.

## Configuration

All settings live in `.env` (see [.env.example](.env.example)).

| Variable | Purpose | Default |
| --- | --- | --- |
| `GOOGLE_PLACES_API_KEY` | Required for venue data | — |
| `SEARCH_LAT` / `SEARCH_LNG` | Default map / search center | Seattle downtown |
| `SEARCH_RADIUS_M` | Search + building-fetch radius | 4000 |
| `USE_SEATTLE_BUILDINGS` | Prefer Seattle Open Data over OSM | `true` |
| `SEATTLE_BUILDINGS_URL` | ArcGIS feature service | City of Seattle |
| `OVERPASS_URL` | OSM fallback endpoint | public instance |
| `ENABLE_WEATHER` | Mix cloud cover into score | `true` |
| `OPEN_METEO_URL` | Weather endpoint | open-meteo.com |
| `PLACES_CACHE_TTL` / `BUILDINGS_CACHE_TTL` / `WEATHER_CACHE_TTL` | seconds | 1d / 1w / 10m |
| `UPSTASH_REDIS_REST_URL` / `_TOKEN` | Persistent cache | optional |
| `CORS_ALLOW_ORIGINS` | comma-separated origins | `*` |
| `RATE_LIMIT` | slowapi limit string | `60/minute` |
| `LOG_LEVEL` / `LOG_JSON` | logging | `INFO` / `false` |

## Security

- `GOOGLE_PLACES_API_KEY` is server-side only. Restrict the key to the
  Places API and to your Vercel project's domain in the Google Cloud
  console.
- Set `CORS_ALLOW_ORIGINS` explicitly in production.
- Inbound rate limit defaults to 60 requests/minute/IP — adjust via
  `RATE_LIMIT`.
- All inbound query params are typed/validated by FastAPI; `when` is parsed
  as ISO 8601.

## Known limitations

- Overpass fallback only matters outside Seattle city limits; OSM heights
  are sparse so expect optimistic shadow results when it's used.
- No terrain modeling. A patio at the foot of a hill won't have the hill
  treated as an occluder.
- Cloud-cover blending is uniform across venues in a search — fine inside a
  4 km circle, but coarse for very large bounds.
- `walk_minutes` is straight-line distance ÷ 1.3 m/s; not a true routing
  result.

## Roadmap

- Hour-by-hour shadow accuracy improvements (LIDAR DSM, not just outline +
  height).
- Authenticated users, favorites, "notify me when this patio gets sun".
- Other cities — swap `buildings_seattle.py` for an equivalent loader.
