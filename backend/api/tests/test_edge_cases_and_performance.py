"""Phase 7: End-to-end edge-case, missing-data, load-limit, and performance tests."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import httpx
from django.test import Client

from api.services.geo import METERS_PER_MILE
from api.services.risk import RiskLevel, calculate_overall_risk
from api.services.routing_provider import PlaceLocation, RawRoute, RouteFetchResult
from api.services.weather import OpenMeteoClient


def test_gusts_do_not_inflate_sustained_wind_risk() -> None:
    # Sustained wind 20 mph (Low), even if gusts are higher, overall risk stays Low
    res = calculate_overall_risk(wind_mph=20.0, rain_in_hr=0.0, snow_in_hr=0.0, load_weight_lb=45_000)
    assert res.level == RiskLevel.LOW


def test_overall_risk_load_boundaries_30k_and_40k() -> None:
    # 45 mph wind: 30,000 lb -> Severe; 30,001 lb -> No Travel
    at_30k = calculate_overall_risk(wind_mph=45.0, rain_in_hr=0.0, snow_in_hr=0.0, load_weight_lb=30_000)
    over_30k = calculate_overall_risk(wind_mph=45.0, rain_in_hr=0.0, snow_in_hr=0.0, load_weight_lb=30_001)
    assert at_30k.level == RiskLevel.SEVERE
    assert over_30k.level == RiskLevel.NO_TRAVEL

    # 35 mph wind: 40,000 lb -> High; 40,001 lb -> Severe
    at_40k = calculate_overall_risk(wind_mph=35.0, rain_in_hr=0.0, snow_in_hr=0.0, load_weight_lb=40_000)
    over_40k = calculate_overall_risk(wind_mph=35.0, rain_in_hr=0.0, snow_in_hr=0.0, load_weight_lb=40_001)
    assert at_40k.level == RiskLevel.HIGH
    assert over_40k.level == RiskLevel.SEVERE


def test_plan_returns_no_safe_route_when_all_ineligible_and_flags_missing_weather() -> None:
    dep = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)

    # Route 1: encounters 50 mph wind with 35,000 lb load -> No Travel
    r1 = RawRoute(
        route_id="route-1",
        name="Route 1",
        coords=[(41.0, -90.0), (41.0, -89.0)],
        distance_meters=round(52 * METERS_PER_MILE),
        duration_seconds=3600,
        spans=[{"offset": 0, "duration": 3600, "length": 83685}],
    )
    # Route 2: missing weather hour at destination -> incomplete_forecast -> Ineligible
    r2 = RawRoute(
        route_id="route-2",
        name="Route 2",
        coords=[(41.0, -90.0), (42.5, -89.0)],
        distance_meters=round(115 * METERS_PER_MILE),
        duration_seconds=7200,
        spans=[{"offset": 0, "duration": 7200, "length": 185075}],
    )

    def weather_handler(request: httpx.Request) -> httpx.Response:
        lats = request.url.params.get("latitude", "").split(",")
        items = []
        for lat_s in lats:
            if float(lat_s) > 42.0:
                # Empty hourly list -> missing weather data
                items.append({"hourly": {"time": [], "wind_speed_10m": [], "wind_gusts_10m": [], "rain": [], "showers": [], "snowfall": []}})
            else:
                times = [(dep + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00") for h in range(12)]
                items.append(
                    {
                        "hourly": {
                            "time": times,
                            "wind_speed_10m": [50.0] * 12,
                            "wind_gusts_10m": [62.0] * 12,
                            "rain": [0.0] * 12,
                            "showers": [0.0] * 12,
                            "snowfall": [0.0] * 12,
                        }
                    }
                )
        return httpx.Response(200, json=items if len(items) > 1 else items[0])

    weather_client = OpenMeteoClient(http_client=httpx.Client(transport=httpx.MockTransport(weather_handler)))
    client = Client()
    with (
        patch("api.views.get_routing_provider") as mock_routing_factory,
        patch("api.views.get_weather_client", return_value=weather_client),
    ):
        mock_provider = mock_routing_factory.return_value
        mock_provider.geocode.side_effect = [
            PlaceLocation("Origin", 41.0, -90.0),
            PlaceLocation("Dest", 41.0, -89.0),
        ]
        mock_provider.get_truck_routes.return_value = RouteFetchResult(routes=[r1, r2])

        res = client.post(
            "/api/plan",
            data={
                "origin": "Origin",
                "destination": "Dest",
                "departure_time": dep.isoformat(),
                "load_weight_lb": 35_000,
                "sampling_interval_miles": 25,
            },
            content_type="application/json",
        )
        assert res.status_code == 200
        body = res.json()
        assert body["recommendation"]["has_safe_route"] is False
        assert body["recommendation"]["headline"] == "No safe route available"
        assert "delay" in body["recommendation"]["explanation"].lower()
        assert body["routes"][0]["eligible"] is False
        assert body["routes"][1]["incomplete_forecast"] is True
        assert body["routes"][1]["eligible"] is False


def test_plan_rejects_trip_exceeding_forecast_window() -> None:
    dep = (datetime.now(timezone.utc) + timedelta(hours=166)).replace(minute=0, second=0, microsecond=0)
    long_route = RawRoute(
        route_id="route-1",
        name="Route 1",
        coords=[(40.0, -90.0), (40.0, -85.0)],
        distance_meters=round(300 * METERS_PER_MILE),
        duration_seconds=5 * 3600,  # 166 + 5 = 171h > 168h limit
        spans=[],
    )
    client = Client()
    with patch("api.views.get_routing_provider") as mock_routing_factory:
        mock_provider = mock_routing_factory.return_value
        mock_provider.geocode.side_effect = [
            PlaceLocation("A", 40.0, -90.0),
            PlaceLocation("B", 40.0, -85.0),
        ]
        mock_provider.get_truck_routes.return_value = RouteFetchResult(routes=[long_route])

        res = client.post(
            "/api/plan",
            data={
                "origin": "A",
                "destination": "B",
                "departure_time": dep.isoformat(),
                "load_weight_lb": 20_000,
                "sampling_interval_miles": 25,
            },
            content_type="application/json",
        )
        assert res.status_code == 400
        assert "forecast window" in res.json()["error"].lower()


def test_corridor_caps_large_geometry_grid_points() -> None:
    dep = (datetime.now(timezone.utc) + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    # 1000-point long corridor across the US
    dense_geom = [[-120.0 + i * 0.04, 35.0 + (i % 20) * 0.1] for i in range(1000)]

    def weather_handler(request: httpx.Request) -> httpx.Response:
        lats = request.url.params.get("latitude", "").split(",")
        times = [(dep + timedelta(hours=h)).strftime("%Y-%m-%dT%H:00") for h in range(52)]
        items = [
            {
                "hourly": {
                    "time": times,
                    "wind_speed_10m": [10.0] * 52,
                    "wind_gusts_10m": [15.0] * 52,
                    "rain": [0.0] * 52,
                    "showers": [0.0] * 52,
                    "snowfall": [0.0] * 52,
                }
            }
            for _ in lats
        ]
        return httpx.Response(200, json=items if len(items) > 1 else items[0])

    weather_client = OpenMeteoClient(http_client=httpx.Client(transport=httpx.MockTransport(weather_handler)))
    client = Client()
    with patch("api.views.get_weather_client", return_value=weather_client):
        res = client.post(
            "/api/corridor",
            data={
                "routes": [{"route_id": "route-1", "geometry": dense_geom}],
                "departure_time": dep.isoformat(),
                "load_weight_lb": 25_000,
            },
            content_type="application/json",
        )
        assert res.status_code == 200
        body = res.json()
        assert body["points_count"] <= 220
        assert body["hours_count"] == 49
