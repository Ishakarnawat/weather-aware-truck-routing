# WeatherRoute: Master Build Plan

You are a senior full-stack engineer. Build **WeatherRoute**, a React + Django app that helps a truck driver choose the safest route based on weather, load weight and travel time. It is a hiring assessment limited to 16 working hours. Actually create, run and test the code, not just a plan.

Grading: 40% routing, weather, risk and recommendation; 40% UI, map and heatmap smoothness and performance; 15% code quality; 5% documentation and walkthrough. **Correctness and clarity beat extra features.**

## Working rules
1. Inspect the workspace first and do not overwrite unrelated files. Save this brief as `PLAN.md`.
2. Work one phase at a time. After each, run tests and build, commit, report what was built, tested, assumed and blocked, then wait for me to say "continue".
3. Check current official API docs before writing each client. Do not guess parameter names.
4. Keys live only in backend environment variables. Never commit `.env`; provide `.env.example`.
5. Never invent routes or weather. Missing data is never Low risk.
6. Never claim something works or is deployed unless you verified it.
7. If a key is missing, continue with tests using recorded or mocked responses and tell me where to get it.

## Stack
- React, Vite, TypeScript, Tailwind CSS, Lucide icons, MapLibre GL JS with OpenFreeMap tiles (with attribution).
- Django, Django REST Framework, httpx, gunicorn. No database, login or user accounts.
- HERE Routing API v8 (truck mode, alternatives, departure time) and HERE Geocoding/Autosuggest, behind a provider interface.
- Open-Meteo hourly forecast: `wind_speed_10m`, `wind_gusts_10m`, `rain`, `showers`, `snowfall`; mph and inch; UTC.

## Inputs
Origin and destination with autocomplete, departure date and time, load weight (lb, positive), sampling interval 10 / 25 / 50 miles (default 25). Validate on both sides. Departure must not be in the past and the trip must fit the forecast window.

## Routes
- Show 3 genuine route options. If HERE returns fewer, request more through offset via points, dropping near-duplicates and backtracking. If 3 are still impossible, show what exists and explain why.
- Routing gross weight = load + assumed 35,000 lb empty truck (configurable). Risk rules use load weight only.

## Checkpoints
- One every N miles along the real geometry, always including origin and destination.
- ETA from the routing API's section or span durations; interpolate by distance only if unavailable. State that rest breaks are not modeled.
- Weather for the hour nearest the ETA.
- Batch coordinates, deduplicate nearby points, cache about 30 minutes, limit concurrency, back off on HTTP 429.

## Risk rules (backend only)
| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind mph | <25 | 25 to <35 | 35 to <45 | 45 to <55 | >=55 |
| Rain in/hr (rain + showers) | <0.10 | 0.10 to <0.25 | 0.25 to <0.50 | 0.50 to 1.00 | >1.00 |
| Snow in/hr | <0.5 | 0.5 to <1.0 | 1.0 to <2.0 | 2.0 to 3.0 | >3.0 |

Load rules: wind >=55 is No Travel for any load. Wind 45 to <55 with load >30,000 lb is No Travel. Wind 35 to <45 with load >40,000 lb is Severe.

Checkpoint risk = the worst of the three. Return the reason. Use sustained wind; show gusts separately. Write pure functions `classify_wind_risk`, `classify_rain_risk`, `classify_snow_risk`, `apply_load_rules`, `calculate_overall_risk`.

## Recommendation
- Each segment takes the **worse** risk of its two end checkpoints.
- Scores: Low 0, Moderate 1, High 2, Severe 3, No Travel 4. Average risk = sum(segment miles x score) / total miles.
- A route with any No Travel segment or incomplete forecast is **ineligible**.
- Rank eligible routes strictly by: fewest Severe miles, fewest High miles, lowest average risk, shortest travel time. No weighted formula.
- If none is eligible, show "No safe route available", give the reasons and suggest delaying. 
- Generate the explanation from real numbers, including the time trade-off.

## API
`GET /api/health`, `GET /api/autocomplete?q=`, `POST /api/plan` (routes, checkpoints, miles per level, average risk, eligibility, rank, explanation), `POST /api/corridor` (grid points around all routes, capped at a few hundred, with risk for hours 0 to 48). Validate with serializers. Return clear errors for bad input, timeouts, rate limits, missing keys and provider failures.

## UI
- Professional logistics dashboard: navy #102A43, teal #087F8C, background #F5F8FC, white cards, subtle shadows.
- Side panel with form and route cards, large map, comparison table (distance, duration, ETA, miles per level, average risk, eligibility), checkpoint table (mile, ETA, wind, rain, snow, risk).
- All routes on the map, recommended one highlighted. Selecting a card or line highlights it, shows its checkpoints and fits the map.
- Risk colors: green, yellow, orange, red, dark red, gray for unavailable, always with a text label. Popups with ETA, weather and reason. Legend.
- Loading, empty and error states. Works on desktop and mobile.

## Heatmap
- Blurred circle layers along the corridor, colored by risk level rather than point density.
- Hourly slider 0 to 48 after departure, with date/time, play/pause and on/off.
- All hours load at once. Moving the slider makes no network requests and never recreates the map or layers.
- Label it as the forecast at that hour. It never changes the ETA-based checkpoint risks.

## Phases (16h)
1. Setup, CORS, health check (1h)
2. Risk and recommendation engine with tests (2h)
3. Geocoding, routing, checkpoints, ETAs (3h)
4. Weather, caching, API endpoints (2h)
5. Dashboard UI (3h)
6. Map polish and heatmap (2h)
7. Testing and performance (1h): every threshold boundary, load limits 30,000/30,001 and 40,000/40,001, ranking order, No Travel, missing data, ETAs, mocked API integration
8. Deployment and docs (2h)

If time runs short, cut visual extras, never correctness or tests.

## Deployment and docs
- Backend on Render (gunicorn, DEBUG off, ALLOWED_HOSTS, CORS, `render.yaml`); frontend on Vercel (`VITE_API_BASE_URL`). Show "Waking the server..." when the health check is slow.
- Give me click-by-click steps and verify the live URL with me.
- README: setup, architecture, API choices, risk and ranking logic, assumptions, limitations, test commands, screenshots.
- Write a 7-minute Loom script.

## Done means
All inputs work; real routes and ETA-based weather; rules and ranking tested; map, slider and mobile layout checked by hand; tests and production build pass; no secrets in git; live app verified. Finish with a list of completed and uncompleted items.
