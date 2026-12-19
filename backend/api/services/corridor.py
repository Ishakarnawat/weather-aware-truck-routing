"""Corridor spatial grid generation and 0..48h weather risk matrix."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Sequence

from .risk import calculate_overall_risk
from .weather import OpenMeteoClient, format_open_meteo_hour, round_to_nearest_hour_utc

MAX_CORRIDOR_POINTS = 220
CORRIDOR_HOURS = 49  # hours 0..48 inclusive


def build_corridor_grid(
    route_geometries: Sequence[Sequence[Sequence[float]]],
    max_points: int = MAX_CORRIDOR_POINTS,
) -> list[tuple[float, float]]:
    """Build a deduplicated spatial grid of (lat, lng) points along and around all routes.

    Input `route_geometries` are GeoJSON-ordered `[lng, lat]` pairs.
    """
    raw_samples: list[tuple[float, float]] = []
    for geom in route_geometries:
        if not geom:
            continue
        step = max(1, len(geom) // 40)
        for pt in geom[::step]:
            lng, lat = float(pt[0]), float(pt[1])
            raw_samples.append((lat, lng))
        # Always include final point
        lng_last, lat_last = float(geom[-1][0]), float(geom[-1][1])
        raw_samples.append((lat_last, lng_last))

    if not raw_samples:
        return []

    # Expand slightly around the corridor (center + +/- 0.15 deg lat/lng) and deduplicate
    # iteratively adjusting grid cell precision so total points stay <= max_points.
    for decimals in (1, 0):
        grid_points: dict[tuple[float, float], tuple[float, float]] = {}
        offsets = ((0.0, 0.0), (0.18, 0.0), (-0.18, 0.0), (0.0, 0.18), (0.0, -0.18))
        for lat, lng in raw_samples:
            for d_lat, d_lng in offsets:
                c_lat = max(-89.9, min(89.9, round(lat + d_lat, decimals)))
                c_lng = max(-179.9, min(179.9, round(lng + d_lng, decimals)))
                key = (c_lat, c_lng)
                if key not in grid_points:
                    grid_points[key] = key

        if len(grid_points) <= max_points:
            return list(grid_points.values())

    # If still above max_points even at coarse rounding, evenly subsample
    pts = list(grid_points.values())
    stride = max(1, len(pts) // max_points)
    return pts[:max_points] if stride == 1 else pts[::stride][:max_points]


def compute_corridor_heatmap(
    route_geometries: Sequence[Sequence[Sequence[float]]],
    departure_time: datetime,
    load_weight_lb: float,
    weather_client: OpenMeteoClient,
) -> dict:
    """Compute 0..48h risk levels for every grid point around the routes."""
    grid_points = build_corridor_grid(route_geometries)
    forecasts = weather_client.fetch_hourly_forecasts(grid_points)

    dep_utc = (
        departure_time.replace(tzinfo=timezone.utc)
        if departure_time.tzinfo is None
        else departure_time.astimezone(timezone.utc)
    )
    base_hour = round_to_nearest_hour_utc(dep_utc)
    hour_keys = [
        format_open_meteo_hour(base_hour + timedelta(hours=h))
        for h in range(CORRIDOR_HOURS)
    ]

    points_payload: list[dict] = []
    for lat, lng in grid_points:
        # Look up using weather client's coordinate key
        hourly_map = forecasts.get((round(lat, 2), round(lng, 2))) or {}
        risks: list[str] = []
        for h_key in hour_keys:
            wp = hourly_map.get(h_key)
            if wp is None:
                risk = calculate_overall_risk(None, None, None, load_weight_lb)
            else:
                risk = calculate_overall_risk(
                    wind_mph=wp.wind_mph,
                    rain_in_hr=wp.rain_in_hr,
                    snow_in_hr=wp.snow_in_hr,
                    load_weight_lb=load_weight_lb,
                )
            risks.append(risk.level.value)

        points_payload.append(
            {
                "lat": lat,
                "lng": lng,
                "risks": risks,
            }
        )

    return {
        "departure_time": dep_utc.isoformat(),
        "base_hour_utc": base_hour.isoformat(),
        "hours_count": CORRIDOR_HOURS,
        "points_count": len(points_payload),
        "points": points_payload,
    }
