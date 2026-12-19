"""Geospatial helper functions for distance, deduplication, and offset waypoints."""

from __future__ import annotations

import math
from typing import Sequence

EARTH_RADIUS_MILES = 3958.7613
METERS_PER_MILE = 1609.344


def haversine_miles(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two (lat, lng) points in miles."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_MILES * c


def cumulative_distances_miles(coords: Sequence[tuple[float, float]]) -> list[float]:
    """Return cumulative distance in miles along a polyline."""
    if not coords:
        return []
    distances = [0.0]
    for i in range(1, len(coords)):
        d = haversine_miles(coords[i - 1][0], coords[i - 1][1], coords[i][0], coords[i][1])
        distances.append(distances[-1] + d)
    return distances


def sample_polyline_evenly(
    coords: Sequence[tuple[float, float]],
    num_samples: int = 20,
) -> list[tuple[float, float]]:
    """Sample a small fixed number of points evenly by index for fast similarity checks."""
    if len(coords) <= num_samples:
        return list(coords)
    step = (len(coords) - 1) / (num_samples - 1)
    return [coords[round(i * step)] for i in range(num_samples)]


def is_near_duplicate_route(
    coords_a: Sequence[tuple[float, float]],
    coords_b: Sequence[tuple[float, float]],
    threshold_miles: float = 3.0,
    overlap_ratio: float = 0.85,
) -> bool:
    """Return True if two routes largely follow the same corridor."""
    if not coords_a or not coords_b:
        return False
    samples_a = sample_polyline_evenly(coords_a, 24)
    samples_b = sample_polyline_evenly(coords_b, 48)

    close_count = 0
    for lat_a, lng_a in samples_a:
        min_d = min(haversine_miles(lat_a, lng_a, lat_b, lng_b) for lat_b, lng_b in samples_b)
        if min_d <= threshold_miles:
            close_count += 1

    return (close_count / len(samples_a)) >= overlap_ratio


def has_backtracking(
    coords: Sequence[tuple[float, float]],
    route_distance_miles: float,
    direct_distance_miles: float,
) -> bool:
    """Detect routes that are excessively circuitous or double back on themselves."""
    if direct_distance_miles > 25.0 and route_distance_miles > direct_distance_miles * 2.1:
        return True
    if len(coords) < 10:
        return False

    # Check for sharp 180-degree reversal along sampled macro-legs (~10% of route)
    macro = sample_polyline_evenly(coords, 12)
    for i in range(1, len(macro) - 1):
        v1_lat = macro[i][0] - macro[i - 1][0]
        v1_lng = macro[i][1] - macro[i - 1][1]
        v2_lat = macro[i + 1][0] - macro[i][0]
        v2_lng = macro[i + 1][1] - macro[i][1]
        n1 = math.hypot(v1_lat, v1_lng)
        n2 = math.hypot(v2_lat, v2_lng)
        if n1 > 1e-4 and n2 > 1e-4:
            cos_theta = (v1_lat * v2_lat + v1_lng * v2_lng) / (n1 * n2)
            if cos_theta < -0.85:
                return True
    return False


def compute_offset_via_points(
    origin: tuple[float, float],
    destination: tuple[float, float],
    offset_fraction: float = 0.18,
) -> list[tuple[float, float]]:
    """Compute left and right perpendicular offset waypoints near the midpoint."""
    lat1, lng1 = origin
    lat2, lng2 = destination
    mid_lat = (lat1 + lat2) / 2.0
    mid_lng = (lng1 + lng2) / 2.0

    # Account for longitude scaling at mid_lat
    cos_lat = max(0.2, math.cos(math.radians(mid_lat)))
    dx = (lng2 - lng1) * cos_lat
    dy = lat2 - lat1
    length = math.hypot(dx, dy)
    if length < 1e-5:
        return []

    # Perpendicular unit vector in scaled degrees
    perp_x = -dy / length
    perp_y = dx / length
    offset_mag = length * offset_fraction

    left = (
        round(mid_lat + perp_y * offset_mag, 5),
        round(mid_lng + (perp_x * offset_mag) / cos_lat, 5),
    )
    right = (
        round(mid_lat - perp_y * offset_mag, 5),
        round(mid_lng - (perp_x * offset_mag) / cos_lat, 5),
    )
    return [left, right]
