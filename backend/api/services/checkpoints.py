"""Route checkpoint sampling and ETA calculation along real polyline geometry."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Sequence

from .geo import METERS_PER_MILE, cumulative_distances_miles
from .tz import format_local_eta, get_timezone_name

DEFAULT_MAX_PLAUSIBLE_SPEED_MPH = 75.0


@dataclass(frozen=True)
class SampledCheckpoint:
    """A geographic checkpoint along a route with its mile marker, UTC ETA, and local ETA."""

    index: int
    lat: float
    lng: float
    mile_marker: float
    eta_utc: datetime
    eta_local_iso: str
    timezone_name: str
    timezone_abbr: str
    elapsed_seconds: int
    eta_source: str  # "spans" or "interpolated"
    implied_speed_mph: float | None = None
    eta_plausible: bool = True
    eta_warning: str | None = None


def _build_vertex_durations(
    coords: Sequence[tuple[float, float]],
    cum_dist: Sequence[float],
    spans: Sequence[dict[str, Any]],
    total_duration_seconds: int,
) -> tuple[list[float], str]:
    """Compute strictly non-decreasing cumulative elapsed seconds at each polyline vertex."""
    n = len(coords)
    if n == 0:
        return [], "interpolated"
    if n == 1:
        return [0.0], "spans" if spans else "interpolated"

    # Prefer exact distance-based spans (from OSRM steps) to avoid vertex-snapping error
    dist_spans = [
        s for s in spans
        if isinstance(s.get("start_miles"), (int, float))
        and isinstance(s.get("end_miles"), (int, float))
        and isinstance(s.get("duration"), (int, float))
    ]
    if dist_spans:
        total_span_miles = max(1e-9, float(dist_spans[-1]["end_miles"]))
        total_route_miles = max(1e-9, cum_dist[-1])
        scale = total_route_miles / total_span_miles

        breakpoints_mi: list[float] = [0.0]
        breakpoints_sec: list[float] = [0.0]
        running = 0.0
        for s in dist_spans:
            running += max(0.0, float(s["duration"]))
            breakpoints_mi.append(float(s["end_miles"]) * scale)
            breakpoints_sec.append(running)

        cum_time: list[float] = []
        for d in cum_dist:
            if d <= 0.0:
                cum_time.append(0.0)
            elif d >= breakpoints_mi[-1]:
                cum_time.append(breakpoints_sec[-1])
            else:
                pos = bisect_right(breakpoints_mi, d)
                i = max(0, min(len(breakpoints_mi) - 2, pos - 1))
                seg_m = breakpoints_mi[i + 1] - breakpoints_mi[i]
                frac = ((d - breakpoints_mi[i]) / seg_m) if seg_m > 1e-9 else 0.0
                cum_time.append(breakpoints_sec[i] + frac * (breakpoints_sec[i + 1] - breakpoints_sec[i]))
        return cum_time, "spans"

    valid_spans = [
        s for s in spans
        if isinstance(s.get("offset"), int) and isinstance(s.get("duration"), (int, float))
    ]
    if valid_spans:
        cum_time = [0.0] * n
        valid_spans.sort(key=lambda s: s["offset"])
        running_time = 0.0
        for idx, span in enumerate(valid_spans):
            start_i = max(0, min(n - 1, span["offset"]))
            end_i = (
                max(start_i, min(n - 1, valid_spans[idx + 1]["offset"]))
                if idx + 1 < len(valid_spans)
                else n - 1
            )
            span_dur = max(0.0, float(span["duration"]))
            if cum_time[start_i] < running_time:
                cum_time[start_i] = running_time

            if end_i <= start_i:
                running_time += span_dur
                cum_time[start_i] = running_time
                continue

            base_time = running_time
            span_dist = cum_dist[end_i] - cum_dist[start_i]
            vertex_count = end_i - start_i
            for v in range(start_i + 1, end_i + 1):
                if span_dist > 1e-9:
                    frac = (cum_dist[v] - cum_dist[start_i]) / span_dist
                else:
                    frac = (v - start_i) / vertex_count
                cum_time[v] = base_time + frac * span_dur
            running_time = base_time + span_dur

        # Ensure monotonicity across any skipped vertices
        for v in range(1, n):
            if cum_time[v] < cum_time[v - 1]:
                cum_time[v] = cum_time[v - 1]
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
    max_plausible_speed_mph: float = DEFAULT_MAX_PLAUSIBLE_SPEED_MPH,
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
    if total_miles > 0.01 or len(coords) > 1:
        targets.append(total_miles)

    checkpoints: list[SampledCheckpoint] = []
    prev_mile = 0.0
    prev_elapsed = 0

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
        # Guarantee strictly increasing elapsed seconds for distinct mile markers
        if idx > 0 and target_mi > prev_mile and elapsed_int <= prev_elapsed:
            elapsed_int = prev_elapsed + 1

        mile_rounded = round(target_mi, 2)
        implied_speed: float | None = None
        eta_plausible = True
        eta_warning: str | None = None

        if idx > 0:
            delta_mi = mile_rounded - prev_mile
            delta_sec = elapsed_int - prev_elapsed
            if delta_mi > 0.5 and delta_sec > 0:
                implied_speed = round(delta_mi / (delta_sec / 3600.0), 1)
                if implied_speed > max_plausible_speed_mph:
                    eta_plausible = False
                    eta_warning = (
                        f"Implied segment speed ({implied_speed:.0f} mph) exceeds "
                        f"{max_plausible_speed_mph:.0f} mph plausibility ceiling."
                    )

        eta_utc = dep_utc + timedelta(seconds=elapsed_int)
        tz_name = get_timezone_name(lat, lng)
        eta_local_iso, tz_abbr = format_local_eta(eta_utc, tz_name)

        checkpoints.append(
            SampledCheckpoint(
                index=idx,
                lat=round(lat, 6),
                lng=round(lng, 6),
                mile_marker=mile_rounded,
                eta_utc=eta_utc,
                eta_local_iso=eta_local_iso,
                timezone_name=tz_name,
                timezone_abbr=tz_abbr,
                elapsed_seconds=elapsed_int,
                eta_source=eta_source,
                implied_speed_mph=implied_speed,
                eta_plausible=eta_plausible,
                eta_warning=eta_warning,
            )
        )
        prev_mile = mile_rounded
        prev_elapsed = elapsed_int

    return checkpoints
