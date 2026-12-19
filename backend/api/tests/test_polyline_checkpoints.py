"""Tests for HERE Flexible Polyline decoding and checkpoint/ETA sampling."""

from datetime import datetime, timezone

from api.services.checkpoints import sample_route_checkpoints
from api.services.geo import METERS_PER_MILE
from api.services.polyline import decode_flexible_polyline


def _encode_unsigned_varint(value: int) -> str:
    encoding = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    out = []
    while value > 0x1F:
        out.append(encoding[(value & 0x1F) | 0x20])
        value >>= 5
    out.append(encoding[value])
    return "".join(out)


def _encode_signed(value: int) -> str:
    v = (~(value << 1)) if value < 0 else (value << 1)
    return _encode_unsigned_varint(v)


def _encode_flex_polyline(coords: list[tuple[float, float]], precision: int = 5) -> str:
    factor = 10**precision
    out = [_encode_unsigned_varint(1), _encode_unsigned_varint(precision)]
    last_lat = 0
    last_lng = 0
    for lat, lng in coords:
        i_lat = round(lat * factor)
        i_lng = round(lng * factor)
        out.append(_encode_signed(i_lat - last_lat))
        out.append(_encode_signed(i_lng - last_lng))
        last_lat = i_lat
        last_lng = i_lng
    return "".join(out)


def test_decode_flexible_polyline_roundtrip() -> None:
    pts = [(41.8781, -87.6298), (41.6005, -87.3365), (41.5236, -90.5776)]
    encoded = _encode_flex_polyline(pts, precision=5)
    decoded = decode_flexible_polyline(encoded)
    assert len(decoded) == len(pts)
    for (d_lat, d_lng), (e_lat, e_lng) in zip(decoded, pts):
        assert abs(d_lat - e_lat) < 1e-4
        assert abs(d_lng - e_lng) < 1e-4


def test_sample_checkpoints_uses_span_durations_when_available() -> None:
    # Straight north-south line ~69 miles (1.0 degree lat ~ 69 miles)
    coords = [(40.0, -89.0), (40.5, -89.0), (41.0, -89.0)]
    total_miles = 69.0
    total_meters = round(total_miles * METERS_PER_MILE)
    # First half takes 1000s (fast highway), second half takes 3000s (slow traffic)
    spans = [
        {"offset": 0, "duration": 1000, "length": total_meters // 2},
        {"offset": 1, "duration": 3000, "length": total_meters // 2},
    ]
    dep = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
    cps = sample_route_checkpoints(
        coords=coords,
        spans=spans,
        total_distance_meters=total_meters,
        total_duration_seconds=4000,
        departure_time=dep,
        interval_miles=25,
    )

    # Expect 0, 25, 50, and 69 (destination)
    assert [cp.mile_marker for cp in cps] == [0.0, 25.0, 50.0, 69.0]
    assert cps[0].eta_source == "spans"
    assert cps[0].elapsed_seconds == 0
    assert cps[-1].elapsed_seconds == 4000
    # At mile 25 (in first half, 25/34.5 * 1000 ≈ 725s)
    assert 650 <= cps[1].elapsed_seconds <= 800
    # At mile 50 (1000s + (15.5/34.5) * 3000 ≈ 2348s)
    assert 2200 <= cps[2].elapsed_seconds <= 2500


def test_sample_checkpoints_falls_back_to_distance_interpolation() -> None:
    coords = [(40.0, -89.0), (41.0, -89.0)]
    total_meters = round(69.0 * METERS_PER_MILE)
    dep = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
    cps = sample_route_checkpoints(
        coords=coords,
        spans=[],
        total_distance_meters=total_meters,
        total_duration_seconds=3600,
        departure_time=dep,
        interval_miles=50,
    )
    assert [cp.mile_marker for cp in cps] == [0.0, 50.0, 69.0]
    assert cps[0].eta_source == "interpolated"
    assert cps[1].elapsed_seconds == round((50.0 / 69.0) * 3600)
    assert cps[-1].elapsed_seconds == 3600
