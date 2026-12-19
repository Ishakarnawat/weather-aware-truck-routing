"""Phase A tests: ETA plausibility, OSRM speed cap, geocoding quality, timezones/DST, and weather fixtures."""

from datetime import datetime, timedelta, timezone
import httpx

from api.services.checkpoints import sample_route_checkpoints
from api.services.geo import METERS_PER_MILE
from api.services.recommendation import CheckpointRiskInput, RouteEvaluationInput, recommend_routes
from api.services.risk import RiskLevel, calculate_overall_risk
from api.services.routing_provider import OsrmPhotonRoutingProvider
from api.services.tz import format_local_eta, get_timezone_name, interpret_in_timezone
from api.services.weather_fixtures import AVAILABLE_FIXTURES, create_fixture_weather_client


def test_osrm_non_uniform_vertex_density_produces_plausible_etas() -> None:
    # Build a 100-mile north-south route with 50 dense vertices in the first 5 miles (city)
    # and only 5 sparse vertices in the remaining 95 miles (highway).
    coords_lng_lat: list[list[float]] = []
    # First 5 miles (~0.0725 deg lat) -> 50 vertices
    for i in range(50):
        lat = 40.0 + (i / 50.0) * 0.0725
        coords_lng_lat.append([-89.0, lat])
    # Remaining 95 miles (~1.3775 deg lat) -> 6 vertices
    for j in range(6):
        lat = 40.0725 + ((j + 1) / 6.0) * 1.3775
        coords_lng_lat.append([-89.0, lat])

    city_meters = round(5 * METERS_PER_MILE)
    hwy_meters = round(95 * METERS_PER_MILE)
    osrm_route = {
        "geometry": {"coordinates": coords_lng_lat},
        "distance": city_meters + hwy_meters,
        "duration": 600 + 4800,  # 10 min city + 80 min highway (car ~71 mph, capped to 55 mph)
        "legs": [
            {
                "steps": [
                    {"distance": city_meters, "duration": 600},
                    {"distance": hwy_meters, "duration": 4800},
                ]
            }
        ],
    }

    provider = OsrmPhotonRoutingProvider(fallback_max_mph=55.0)
    parsed = provider._parse_osrm_route(osrm_route, 0)
    assert parsed is not None

    dep = datetime(2026, 12, 20, 14, 0, tzinfo=timezone.utc)
    cps = sample_route_checkpoints(
        coords=parsed.coords,
        spans=parsed.spans,
        total_distance_meters=parsed.distance_meters,
        total_duration_seconds=parsed.duration_seconds,
        departure_time=dep,
        interval_miles=25,
        max_plausible_speed_mph=75.0,
    )

    # Checkpoints at 0, 25, 50, 75, ~100 mi
    assert len(cps) == 5
    assert cps[0].mile_marker == 0.0
    assert abs(cps[-1].mile_marker - (parsed.distance_meters / METERS_PER_MILE)) < 0.05
    assert cps[-1].eta_utc == dep + timedelta(seconds=parsed.duration_seconds)

    # Strictly increasing ETAs & no implied speed > 75 mph (and capped <= 55.5 mph)
    for i in range(1, len(cps)):
        assert cps[i].eta_utc > cps[i - 1].eta_utc
        assert cps[i].eta_plausible is True
        assert cps[i].implied_speed_mph is not None
        assert cps[i].implied_speed_mph <= 56.0


def test_runtime_eta_plausibility_flag_triggers_above_ceiling() -> None:
    coords = [(40.0, -89.0), (41.0, -89.0)]
    total_meters = round(69.0 * METERS_PER_MILE)
    # Impossible 1800s (30 min) for 69 miles -> 138 mph
    dep = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    cps = sample_route_checkpoints(
        coords=coords,
        spans=[],
        total_distance_meters=total_meters,
        total_duration_seconds=1800,
        departure_time=dep,
        interval_miles=25,
        max_plausible_speed_mph=75.0,
    )
    assert any(not cp.eta_plausible and cp.eta_warning is not None for cp in cps[1:])


def test_photon_prefers_city_over_broad_region_and_flags_region() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "features": [
                    {
                        "geometry": {"coordinates": [76.5, 33.7]},
                        "properties": {"name": "Jammu and Kashmir", "country": "India", "type": "state", "osm_id": 1},
                    },
                    {
                        "geometry": {"coordinates": [74.857, 32.726]},
                        "properties": {"name": "Jammu", "state": "Jammu and Kashmir", "country": "India", "type": "city", "osm_id": 2},
                    },
                ]
            },
        )

    provider = OsrmPhotonRoutingProvider(http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    loc = provider.geocode("Jammu")
    assert loc.place_type == "city"
    assert loc.is_broad_region is False
    assert "Jammu" in loc.label


def test_timezone_crossing_and_dst_transition() -> None:
    # New York (EST/EDT) vs Chicago (CST/CDT)
    ny_tz = get_timezone_name(40.7128, -74.0060)
    chi_tz = get_timezone_name(41.8781, -87.6298)
    assert ny_tz == "America/New_York"
    assert chi_tz == "America/Chicago"

    # Cross US Spring Forward DST: 2026-03-08 01:30 America/Chicago (CST, UTC-6) = 07:30 UTC
    dep_local = datetime(2026, 3, 8, 1, 30)
    dep_utc = interpret_in_timezone(dep_local, chi_tz)
    assert dep_utc == datetime(2026, 3, 8, 7, 30, tzinfo=timezone.utc)

    # 2 hours later (09:30 UTC) in Chicago is 04:30 CDT (skipped 02:00-03:00!)
    later_utc = dep_utc + timedelta(hours=2)
    local_iso, abbr = format_local_eta(later_utc, chi_tz)
    assert "T04:30:00-05:00" in local_iso
    assert abbr == "CDT"


def test_weather_fixtures_produce_risky_levels_and_no_travel() -> None:
    now_hour = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    for name in AVAILABLE_FIXTURES:
        client = create_fixture_weather_client(name)
        coords = [(41.0 + i * 0.11, -89.0 - i * 0.13) for i in range(6)]
        forecasts = client.fetch_hourly_forecasts(coords)
        levels = []
        for lat, lng in coords:
            wp = client.get_weather_for_eta(forecasts, lat, lng, now_hour)
            assert wp is not None
            risk = calculate_overall_risk(wp.wind_mph, wp.rain_in_hr, wp.snow_in_hr, load_weight_lb=35_000)
            levels.append(risk.level)

        if name == "no_travel":
            assert all(lvl == RiskLevel.NO_TRAVEL for lvl in levels)
            rec = recommend_routes(
                [
                    RouteEvaluationInput(
                        "r1",
                        "Route 1",
                        100.0,
                        7200,
                        [CheckpointRiskInput(0.0, levels[0]), CheckpointRiskInput(100.0, levels[1])],
                    )
                ]
            )
            assert rec.has_safe_route is False
            assert rec.headline == "No safe route available"
        elif name == "high_wind":
            assert any(lvl in (RiskLevel.HIGH, RiskLevel.SEVERE) for lvl in levels)
        elif name == "heavy_snow":
            assert any(lvl in (RiskLevel.HIGH, RiskLevel.SEVERE) for lvl in levels)
        elif name == "mixed":
            assert len(set(levels)) >= 2
