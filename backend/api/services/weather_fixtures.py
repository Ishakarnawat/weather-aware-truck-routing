"""Dev-only recorded Open-Meteo weather fixtures for testing risky scenarios."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import httpx

from .weather import OpenMeteoClient

AVAILABLE_FIXTURES = ("high_wind", "heavy_snow", "no_travel", "mixed")


def _build_hourly_series(
    base_utc: datetime,
    hours: int,
    wind: float,
    gusts: float,
    rain: float,
    showers: float,
    snow: float,
) -> dict[str, Any]:
    times = [(base_utc + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00") for h in range(hours)]
    return {
        "hourly": {
            "time": times,
            "wind_speed_10m": [wind] * hours,
            "wind_gusts_10m": [gusts] * hours,
            "rain": [rain] * hours,
            "showers": [showers] * hours,
            "snowfall": [snow] * hours,
        }
    }


def create_fixture_weather_client(fixture_name: str) -> OpenMeteoClient:
    """Return an OpenMeteoClient backed by deterministic recorded weather fixtures."""
    name = fixture_name.strip().lower()
    if name not in AVAILABLE_FIXTURES:
        raise ValueError(
            f"Unknown WEATHER_FIXTURE '{fixture_name}'. Valid options: {', '.join(AVAILABLE_FIXTURES)}"
        )

    def handler(request: httpx.Request) -> httpx.Response:
        lats = [float(x) for x in request.url.params.get("latitude", "0").split(",") if x]
        lngs = [float(x) for x in request.url.params.get("longitude", "0").split(",") if x]
        base = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
        hours = 170

        items: list[dict[str, Any]] = []
        for idx, (lat, lng) in enumerate(zip(lats, lngs)):
            # Deterministic spatial variation along route coordinates
            bucket = (abs(round(lat * 10)) + abs(round(lng * 10)) + idx) % 5

            if name == "high_wind":
                # Mid-corridor sustained winds 37-43 mph (High for <=40k lb, Severe for >40k lb)
                if bucket in (1, 2):
                    items.append(_build_hourly_series(base, hours, wind=41.0, gusts=54.0, rain=0.05, showers=0.0, snow=0.0))
                else:
                    items.append(_build_hourly_series(base, hours, wind=26.0, gusts=35.0, rain=0.0, showers=0.0, snow=0.0))

            elif name == "heavy_snow":
                if bucket in (1, 2):
                    items.append(_build_hourly_series(base, hours, wind=22.0, gusts=30.0, rain=0.0, showers=0.0, snow=2.3))
                elif bucket == 3:
                    items.append(_build_hourly_series(base, hours, wind=18.0, gusts=25.0, rain=0.0, showers=0.0, snow=1.2))
                else:
                    items.append(_build_hourly_series(base, hours, wind=12.0, gusts=18.0, rain=0.0, showers=0.0, snow=0.3))

            elif name == "no_travel":
                # Widespread 58 mph winds -> No Travel for all routes
                items.append(_build_hourly_series(base, hours, wind=58.0, gusts=74.0, rain=0.40, showers=0.20, snow=0.0))

            elif name == "mixed":
                # Deterministic mix of Low, Moderate, High, Severe across corridor
                if bucket == 0:
                    items.append(_build_hourly_series(base, hours, wind=47.0, gusts=60.0, rain=0.55, showers=0.05, snow=0.0))
                elif bucket == 1:
                    items.append(_build_hourly_series(base, hours, wind=36.0, gusts=48.0, rain=0.28, showers=0.0, snow=0.0))
                elif bucket == 2:
                    items.append(_build_hourly_series(base, hours, wind=27.0, gusts=35.0, rain=0.12, showers=0.0, snow=0.0))
                else:
                    items.append(_build_hourly_series(base, hours, wind=12.0, gusts=18.0, rain=0.0, showers=0.0, snow=0.0))

        return httpx.Response(200, json=items if len(items) > 1 else items[0])

    return OpenMeteoClient(http_client=httpx.Client(transport=httpx.MockTransport(handler)))
