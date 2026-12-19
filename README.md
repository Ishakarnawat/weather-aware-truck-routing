# WeatherRoute — Weather- & Load-Aware Truck Route Planner

WeatherRoute is a stateless **React + Django** web application that helps commercial truck drivers and dispatchers choose the safest route based on **hourly weather forecasts at each checkpoint's ETA**, **cargo load weight**, and **travel time**.

---

## Architecture

```mermaid
flowchart LR
    UI["React + Vite + Tailwind + MapLibre GL JS"] -->|"GET /api/health, /api/autocomplete"| API["Django + DRF (Stateless API)"]
    UI -->|"POST /api/plan, /api/corridor"| API
    API -->|"Primary: Truck Mode + Gross Weight"| HERE["HERE Routing v8 & Geocoding v7"]
    API -->|"Fallback (when HERE_API_KEY unset)"| OSRM["OSRM + Komoot Photon (55 mph cap)"]
    API -->|"Batched Hourly Forecast (UTC, mph, inch)"| METEO["Open-Meteo Forecast API"]
    UI -->|"Vector Tiles & Attribution"| OFM["OpenFreeMap Liberty Tiles"]
```

### API Providers & Limits
- **Routing & Geocoding (`RoutingProvider` interface):**
  - **Primary:** HERE Routing API v8 (`transportMode=truck`, `alternatives=2`, `departureTime`, `spans=duration,length`, `vehicle[grossWeight]`) + HERE Autosuggest/Geocoding v7.
  - **Fallback (`ROUTING_PROVIDER=auto` without `HERE_API_KEY`):** OpenStreetMap **OSRM** (`router.project-osrm.org`, car profile capped at `55 mph`, labeled `"estimated, car routing"`) + **Komoot Photon** (`photon.komoot.io`) prioritizing cities/addresses over broad administrative regions.
- **Weather:** **Open-Meteo** (`/v1/forecast`) fetching `wind_speed_10m`, `wind_gusts_10m`, `rain`, `showers`, and `snowfall` in `mph`, `inch`, and `UTC` (`forecast_days=7` = 168h window). Coordinates are deduplicated (`~0.7 mi` grid), batched (up to 50/request), cached for 30 minutes, concurrency-limited (3), with exponential backoff on HTTP `429`.
- **Map:** **MapLibre GL JS** with **OpenFreeMap** (`https://tiles.openfreemap.org/styles/liberty`, with OpenFreeMap/OSM attribution).

---

## Risk Rules & Recommendation Logic

### Weather Thresholds (Backend Only)
| Condition | Low (0) | Moderate (1) | High (2) | Severe (3) | No Travel (4) |
|---|---|---|---|---|---|
| **Sustained Wind (mph)** | `< 25` | `25 to < 35` | `35 to < 45` | `45 to < 55` | `>= 55` |
| **Rain + Showers (in/hr)** | `< 0.10` | `0.10 to < 0.25` | `0.25 to < 0.50` | `0.50 to 1.00` | `> 1.00` |
| **Snowfall (in/hr)** | `< 0.5` | `0.5 to < 1.0` | `1.0 to < 2.0` | `2.0 to 3.0` | `> 3.0` |

- **Missing Data:** Never treated as `Low`. Any checkpoint with missing weather data is marked `Unavailable`, making the route `incomplete_forecast=True` and **ineligible**.
- **Load Weight Rules (Cargo Weight Only):**
  - Wind `>= 55 mph` → **No Travel** for any load.
  - Wind `45 to < 55 mph` with cargo `> 30,000 lb` → **No Travel**.
  - Wind `35 to < 45 mph` with cargo `> 40,000 lb` → **Severe**.
  - Sustained wind drives risk; gusts are displayed separately.

### Segment Aggregation & Strict Ranking
1. **Segment Risk:** Each segment between consecutive checkpoints takes the **worse** risk of its two end checkpoints.
2. **Average Risk:** `sum(segment_miles * score) / total_miles` (`Low=0`, `Moderate=1`, `High=2`, `Severe=3`, `No Travel=4`).
3. **Eligibility:** Any route with `No Travel` miles or an incomplete forecast is **ineligible**. If no route is eligible, WeatherRoute returns `"No safe route available"` and suggests delaying departure.
4. **Strict 4-Tier Ranking (No Weighted Formula):**
   1. Fewest **Severe** miles
   2. Fewest **High** miles
   3. Lowest **average risk**
   4. Shortest **travel time**

---

## Assumptions & Known Limitations
- **Empty Truck Weight:** Routing gross weight adds an assumed `35,000 lb` empty truck (`EMPTY_TRUCK_WEIGHT_LB`) to cargo weight; risk rules evaluate cargo weight only.
- **No Rest Breaks:** Checkpoint ETAs do not model DOT Hours of Service (HOS) rest breaks.
- **Forecast Window:** Departure and final arrival must fall within Open-Meteo's 7-day (`168h`) forecast window.
- **Fallback Routing:** Without `HERE_API_KEY`, OSRM uses a car road network capped at `55 mph` (`FALLBACK_TRUCK_MAX_MPH`) and does not enforce truck bridge height or weight restrictions.
- **Dev-Only Fixtures:** `WEATHER_FIXTURE` (`high_wind`, `heavy_snow`, `no_travel`, `mixed`) only runs when `DJANGO_DEBUG=True` and displays a `FIXTURE DATA` badge in the UI.

---

## Quick Local Setup

### 1. Backend (Django)
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example .env            # Optional: add HERE_API_KEY or WEATHER_FIXTURE=mixed
python manage.py runserver 8000
```

### 2. Frontend (React + Vite)
```bash
cd frontend
npm install
npm run dev
```
Open **http://localhost:5173** (API runs at **http://localhost:8000**).

---

## Test & Verification Commands
```bash
# Backend unit & integration tests (64 tests)
cd backend && pytest -v

# Frontend lint & production build
cd frontend && npm run lint && npm run build
```

---

## Live Deployment
- **Live App (Vercel):** https://weather-aware-truck-routing-self-one.vercel.app
- **Backend API (Render):** https://weather-aware-truck-routing-a6jw.onrender.com/api/health
- **Walkthrough Video:** https://drive.google.com/file/d/1O8JdcijE-jtpmZZEuGoUPDzVf_TFJlA1/view?usp=drive_link

- **Backend (Render):** Configured via [`render.yaml`](render.yaml) using `gunicorn config.wsgi:application --chdir backend`, `DJANGO_DEBUG=False`, `DJANGO_ALLOWED_HOSTS`, and `CORS_ALLOWED_ORIGINS`.
- **Frontend (Vercel):** Configured via [`frontend/vercel.json`](frontend/vercel.json) with `VITE_API_BASE_URL` pointing to the Render backend URL. The header displays `"Waking the server..."` when the free-tier backend is cold-starting.
