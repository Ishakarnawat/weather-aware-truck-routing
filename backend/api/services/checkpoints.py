"""Route checkpoint sampling and ETA calculation along real polyline geometry."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Sequence

from .geo import METERS_PER_MILE, cumulative_distances_miles


@dataclass(frozen=True)
class SampledCheckpoint:
    """A geographic checkpoint along a route with its mile marker and ETA."""

    index: int
    lat: float
    lng: float
    mile_marker: float
    eta_utc: datetime
    elapsed_seconds: int
    eta_source: str  # "spans" or "interpolated"


def _build_vertex_durations(
    coords: Sequence[tuple[float, float]],
    cum_dist: Sequence[float],
    spans: Sequence[dict[str, Any]],
    total_duration_seconds: int,
) -> tuple[list[float], str]:
    """Compute cumulative elapsed seconds at each polyline vertex."""
    n = len(coords)
    if n == 0:
        return [], "interpolated"
    if n == 1:
        return [0.0], "spans" if spans else "interpolated"

    valid_spans = [
        s for s in spans
        if isinstance(s.get("offset"), int) and isinstance(s.get("duration"), (int, float))
    ]
    if valid_spans:
        cum_time = [0.0] * n
        valid_spans.sort(key=lambda s: s["offset"])
        for idx, span in enumerate(valid_spans):
            start_i = max(0, min(n - 1, span["offset"]))
            end_i = (
                max(start_i, min(n - 1, valid_spans[idx + 1]["offset"]))
                if idx + 1 < len(valid_spans)
                else n - 1
            )
            span_dur = float(span["duration"])
            base_time = cum_time[start_i]
            if end_i <= start_i:
                cum_time[start_i] = base_time + span_dur
                continue

            span_dist = cum_dist[end_i] - cum_dist[start_i]
            vertex_count = end_i - start_i
            for v in range(start_i + 1, end_i + 1):
                if span_dist > 1e-9:
                    frac = (cum_dist[v] - cum_dist[start_i]) / span_dist
                else:
                    frac = (v - start_i) / vertex_count
                cum_time[v] = base_time + frac * span_dur
        return cum_time, "spans"

    # Fallback: interpolate by distance
    total_miles = cum_dist[-1]
    if total_miles > 1e-9:
        cum_time = [(d / total_miles) * total_duration_seconds for d in cum_dist]
    else:
        cum_time = [0.0] * n
    return cum_time, "interpolated"


def sample_route_checkpoints(
    coords: Sequence[tuple[float, float]],
    spans: Sequence[dict[str, Any]],
    total_distance_meters: int,
    total_duration_seconds: int,
    departure_time: datetime,
    interval_miles: int = 25,
) -> list[SampledCheckpoint]:
    """Sample checkpoints every N miles along real geometry, always including origin & destination."""
    if not coords:
        return []

    dep_utc = (
        departure_time.replace(tzinfo=timezone.utc)
        if departure_time.tzinfo is None
        else departure_time.astimezone(timezone.utc)
    )

    geo_cum_dist = cumulative_distances_miles(coords)
    geo_total_miles = geo_cum_dist[-1]
    api_total_miles = total_distance_meters / METERS_PER_MILE if total_distance_meters > 0 else geo_total_miles

    # Scale geometric distances slightly so final mile marker matches official route length
    scale = (api_total_miles / geo_total_miles) if geo_total_miles > 1e-6 else 1.0
    cum_dist = [d * scale for d in geo_cum_dist]
    total_miles = cum_dist[-1]

    cum_time, eta_source = _build_vertex_durations(
        coords=coords,
        cum_dist=cum_dist,
        spans=spans,
        total_duration_seconds=total_duration_seconds,
    )

    targets: list[float] = [0.0]
    if interval_miles > 0 and total_miles > 0:
        current = float(interval_miles)
        while current < total_miles - 0.5:
            targets.append(current)
            current += float(interval_miles)
    if total_miles > 0.01:
        targets.append(total_miles)
    elif len(coords) > 1:
        targets.append(total_miles)

    checkpoints: list[SampledCheckpoint] = []
    for idx, target_mi in enumerate(targets):
        if target_mi <= 0.0 or len(coords) == 1:
            lat, lng = coords[0]
            elapsed = 0.0
        elif target_mi >= total_miles:
            lat, lng = coords[-1]
            elapsed = cum_time[-1] if cum_time else float(total_duration_seconds)
        else:
            pos = bisect_right(cum_dist, target_mi)
            i = max(0, min(len(coords) - 2, pos - 1))
            seg_len = cum_dist[i + 1] - cum_dist[i]
            t = ((target_mi - cum_dist[i]) / seg_len) if seg_len > 1e-9 else 0.0
            lat = coords[i][0] + t * (coords[i + 1][0] - coords[i][0])
            lng = coords[i][1] + t * (coords[i + 1][1] - coords[i][1])
            elapsed = cum_time[i] + t * (cum_time[i + 1] - cum_time[i])

        elapsed_int = max(0, round(elapsed))
        checkpoints.append(
            SampledCheckpoint(
                index=idx,
                lat=round(lat, 6),
                lng=round(lng, 6),
                mile_marker=round(target_mi, 2),
                eta_utc=dep_utc + timedelta(seconds=elapsed_int),
                elapsed_seconds=elapsed_int,
                eta_source=eta_source,
            )
        )

    return checkpoints
