"""Tests for Open-Meteo weather client, caching, backoff, /api/plan, and /api/corridor."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import httpx
from django.test import Client

from api.services.geo import METERS_PER_MILE
from api.services.routing_provider import PlaceLocation, RawRoute, RouteFetchResult
from api.services.weather import OpenMeteoClient, round_to_nearest_hour_utc


def _make_open_meteo_hourly(base_utc: datetime, hours: int = 72, wind: float = 12.0, rain: float = 0.0) -> dict:
    times = [(base_utc + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00") for h in range(hours)]
    return {
        "hourly": {
            "time": times,
            "wind_speed_10m": [wind] * hours,
            "wind_gusts_10m": [wind + 8.0] * hours,
            "rain": [rain] * hours,
            "showers": [0.0] * hours,
            "snowfall": [0.0] * hours,
        }
    }


def test_round_to_nearest_hour_utc() -> None:
    t1 = datetime(2026, 12, 20, 12, 29, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 20, 12, 30, tzinfo=timezone.utc)
    assert round_to_nearest_hour_utc(t1) == datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    assert round_to_nearest_hour_utc(t2) == datetime(2026, 12, 20, 13, 0, tzinfo=timezone.utc)


def test_open_meteo_batching_dedup_cache_and_429_backoff() -> None:
    base = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        assert request.url.params.get("wind_speed_unit") == "mph"
        assert request.url.params.get("precipitation_unit") == "inch"
        assert request.url.params.get("timezone") == "UTC"
        if call_count == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        lats = request.url.params.get("latitude", "").split(",")
        return httpx.Response(200, json=[_make_open_meteo_hourly(base) for _ in lats])

    sleep_calls: list[float] = []
    client = httpx.Client(transport=httpx.MockTransport(handler))
    weather = OpenMeteoClient(http_client=client, sleep_fn=sleep_calls.append)

    # Two very close points deduplicate to 1 key + 1 distinct point = 2 coords in 1 batch
    forecasts = weather.fetch_hourly_forecasts(
        [(41.8781, -87.6298), (41.8782, -87.6299), (41.5236, -90.5776)]
    )
    assert len(forecasts) == 2
    assert call_count == 2  # 1st was 429, 2nd succeeded
    assert len(sleep_calls) == 1

    # Second fetch hits 30-min cache -> 0 additional HTTP calls
    weather.fetch_hourly_forecasts([(41.8781, -87.6298), (41.5236, -90.5776)])
    assert call_count == 2


def test_plan_endpoint_validation_rejects_bad_inputs() -> None:
    client = Client()
    past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    res_past = client.post(
        "/api/plan",
        data={
            "origin": "Chicago, IL",
            "destination": "Des Moines, IA",
            "departure_time": past,
            "load_weight_lb": 25000,
            "sampling_interval_miles": 25,
        },
        content_type="application/json",
    )
    assert res_past.status_code == 400

    future = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    res_bad_interval = client.post(
        "/api/plan",
        data={
            "origin": "Chicago, IL",
            "destination": "Des Moines, IA",
            "departure_time": future,
            "load_weight_lb": -100,
            "sampling_interval_miles": 15,
        },
        content_type="application/json",
    )
    assert res_bad_interval.status_code == 400


def test_plan_and_corridor_endpoints_mocked_integration() -> None:
    dep = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
    base_hour = dep

    route1 = RawRoute(
        route_id="route-1",
        name="Route 1",
        coords=[(41.88, -87.63), (41.70, -89.00), (41.59, -93.62)],
        distance_meters=round(330 * METERS_PER_MILE),
        duration_seconds=18000,
        spans=[{"offset": 0, "duration": 9000, "length": 265000}, {"offset": 1, "duration": 9000, "length": 265000}],
    )
    route2 = RawRoute(
        route_id="route-2",
        name="Route 2",
        coords=[(41.88, -87.63), (42.20, -89.00), (41.59, -93.62)],
        distance_meters=round(350 * METERS_PER_MILE),
        duration_seconds=19800,
        spans=[{"offset": 0, "duration": 19800, "length": 563000}],
    )

    def weather_handler(request: httpx.Request) -> httpx.Response:
        lats = request.url.params.get("latitude", "").split(",")
        # Give route 2 midpoint (lat ~42.2) high wind (40 mph) while route 1 stays low (12 mph)
        items = []
        for lat_s in lats:
            wind = 40.0 if float(lat_s) > 42.0 else 12.0
            items.append(_make_open_meteo_hourly(base_hour, hours=72, wind=wind))
        return httpx.Response(200, json=items if len(items) > 1 else items[0])

    weather_client = OpenMeteoClient(http_client=httpx.Client(transport=httpx.MockTransport(weather_handler)))

    client = Client()
    with (
        patch("api.views.get_routing_provider") as mock_routing_factory,
        patch("api.views.get_weather_client", return_value=weather_client),
    ):
        mock_provider = mock_routing_factory.return_value
        mock_provider.geocode.side_effect = [
            PlaceLocation("Chicago, IL", 41.88, -87.63),
            PlaceLocation("Des Moines, IA", 41.59, -93.62),
        ]
        mock_provider.get_truck_routes.return_value = RouteFetchResult(
            routes=[route1, route2],
            fewer_routes_reason="Only 2 distinct non-backtracking truck route(s) exist.",
        )

        plan_res = client.post(
            "/api/plan",
            data={
                "origin": "Chicago, IL",
                "destination": "Des Moines, IA",
                "departure_time": dep.isoformat(),
                "load_weight_lb": 28000,
                "sampling_interval_miles": 50,
            },
            content_type="application/json",
        )
        assert plan_res.status_code == 200
        plan_data = plan_res.json()
        assert plan_data["gross_weight_lb"] == 63000.0
        assert plan_data["rest_breaks_modeled"] is False
        assert plan_data["recommendation"]["recommended_route_id"] == "route-1"
        assert len(plan_data["routes"]) == 2
        assert plan_data["routes"][0]["checkpoints"][0]["mile_marker"] == 0.0

        # Now call /api/corridor using geometries from /api/plan
        corridor_res = client.post(
            "/api/corridor",
            data={
                "routes": [
                    {"route_id": r["route_id"], "geometry": r["geometry"]}
                    for r in plan_data["routes"]
                ],
                "departure_time": dep.isoformat(),
                "load_weight_lb": 28000,
            },
            content_type="application/json",
        )
        assert corridor_res.status_code == 200
        corridor_data = corridor_res.json()
        assert corridor_data["hours_count"] == 49
        assert 1 <= corridor_data["points_count"] <= 220
        assert len(corridor_data["points"][0]["risks"]) == 49
