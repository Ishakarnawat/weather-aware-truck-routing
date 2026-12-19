# WeatherRoute — 7-Minute Loom Walkthrough Script

**Target duration:** ~7 minutes  
**Setup before recording:**
- Open the live WeatherRoute app (or local `http://127.0.0.1:5173`) in a clean browser window.
- Have a second terminal/tab ready with `WEATHER_FIXTURE=mixed` (local dev) or a risky-weather route prepared so you can demonstrate Severe / No Travel colors and ranking.

---

## 0:00 – 0:45 | Introduction & Problem Statement
- *"Hi, I'm [Name], and this is **WeatherRoute**, a React + Django application that helps commercial truck drivers choose the safest route based on hourly weather forecasts at each checkpoint's ETA, cargo load weight, and travel time."*
- Point out the clean logistics dashboard (`#102A43` navy, `#087F8C` teal, `#F5F8FC` background), the live **API Online** health indicator (which also handles cold starts on Render with `"Waking the server..."`), and the stateless architecture (no database or login required).

## 0:45 – 1:45 | Trip Inputs & Validation
- Walk through the left-hand **Route & Load Parameters** form:
  - Type an **Origin** (e.g. `Chicago, IL`) and **Destination** (e.g. `Des Moines, IA`) to show debounced **autocomplete** and resolved place coordinates (noting the broad-region warning chip if someone enters a state/region).
  - Show **Departure (Origin Local)**, validated against the 7-day (`168h`) Open-Meteo forecast window and interpreted in the origin's IANA timezone.
  - Highlight **Cargo Weight (lb)**: explain that risk rules evaluate **cargo weight only**, while routing adds an assumed **35,000 lb empty truck** (shown live as `Gross: 63,000 lb`).
  - Select the **Weather Sampling Interval** (`10 / 25 / 50` miles, default `25`).

## 1:45 – 3:00 | Generating 3 Routes & ETA-Based Weather Sampling
- Click **Find Safest Route** and explain what happens on the backend:
  - **Routing:** Calls HERE Routing API v8 in `truck` mode (or the OSRM + Photon fallback capped at `55 mph` when `HERE_API_KEY` is unset). Requests up to 3 genuine alternatives, filtering out near-duplicates and backtracking.
  - **Checkpoints & ETAs:** Samples a checkpoint every *N* miles along the decoded route geometry (always including origin & destination), computing ETAs from per-span/per-step durations and formatting each checkpoint in its **local timezone** (with DST support).
  - **Weather:** Batches and deduplicates coordinates, queries **Open-Meteo** in `mph` / `inch` / `UTC` with a 30-minute TTL cache and `429` backoff, and matches each checkpoint's ETA to the nearest UTC hour.

## 3:00 – 4:15 | Risk Rules, Load Escalation & Strict Ranking
- Walk through the **Recommendation Card** and **Route Comparison Table**:
  - Explain the **5 risk levels** (`Low`, `Moderate`, `High`, `Severe`, `No Travel`) plus `Unavailable` for missing data (missing data is never `Low`).
  - Explain the **load rules**: sustained wind `>= 55 mph` is `No Travel` for any load; `45 to <55 mph` with cargo `> 30,000 lb` escalates to `No Travel`; `35 to <45 mph` with cargo `> 40,000 lb` escalates to `Severe`.
  - Explain **segment scoring** (worse of the two end checkpoints) and the **strict 4-tier ranking**:
    1. Fewest Severe miles
    2. Fewest High miles
    3. Lowest average risk
    4. Shortest travel time (with real-number trade-off or tie-breaker explanation).

## 4:15 – 5:30 | Interactive Map, Checkpoints & 0–48h Corridor Heatmap
- Click between `Route 1`, `Route 2`, and `Route 3` cards (and hover to preview lines on the **MapLibre GL JS + OpenFreeMap** map).
- Click a checkpoint marker on the map to open its popup (ETA, sustained wind + gusts, rain, snow, risk reason) and show it automatically scrolling/highlighting the **Checkpoint Table** below—and vice versa when clicking a table row.
- Demo the **Worst first** sort and **Only elevated risk** filter in the Checkpoint Table.
- Scrub the **0–48h Corridor Forecast Slider** and press **Play**:
  - Point out the real date/time display (`Sat 20 Dec, 02:00`), blurred risk-colored corridor layer beneath the routes, and note that **all 49 hours load once**—scrubbing makes **zero network requests** and never recreates the map or alters ETA-based checkpoint risks.

## 5:30 – 6:30 | Risky Weather Scenario & Testing
- Show a risky scenario (using `WEATHER_FIXTURE=mixed` or `no_travel` in dev mode, pointing out the `FIXTURE DATA` badge) to demonstrate `High` / `Severe` / `No Travel` colors and the `"No safe route available — consider delaying departure"` panel.
- Briefly mention the **64 automated pytest tests** covering every threshold boundary, `30,000/30,001` and `40,000/40,001` load rules, ranking tie-breakers, timezone/DST transitions, and mocked API integration, plus GitHub Actions CI.

## 6:30 – 7:00 | Assumptions, Limitations & Wrap-Up
- Summarize key assumptions & limitations:
  - Rest breaks (DOT HOS) are not modeled in ETAs.
  - Forecast horizon is limited to Open-Meteo's 7-day (`168h`) window.
  - Fallback OSRM routing uses a car network capped at `55 mph` and does not enforce bridge height/weight restrictions without `HERE_API_KEY`.
- *"Thanks for watching!"*
