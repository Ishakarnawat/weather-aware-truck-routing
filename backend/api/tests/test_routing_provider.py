"""Tests for HERE routing/geocoding provider and /api/autocomplete endpoint."""

from datetime import datetime, timezone
from unittest.mock import patch
import httpx
from django.test import Client

from api.services.routing_provider import (
    HereRoutingProvider,
    MissingApiKeyError,
    ProviderRateLimitError,
)
from api.tests.test_polyline_checkpoints import _encode_flex_polyline


def test_autocomplete_endpoint_validation_and_mocked_response() -> None:
    client = Client()
    bad = client.get("/api/autocomplete?q=a")
    assert bad.status_code == 400

    mock_suggestions = [
        type(
            "S",
            (),
            {
                "id": "here:1",
                "title": "Chicago, IL",
                "label": "Chicago, IL, United States",
                "lat": 41.8781,
                "lng": -87.6298,
            },
        )()
    ]
    with patch("api.views.get_routing_provider") as mock_factory:
        mock_factory.return_value.autocomplete.return_value = mock_suggestions
        ok = client.get("/api/autocomplete?q=Chicago")
        assert ok.status_code == 200
        data = ok.json()
        assert len(data["suggestions"]) == 1
        assert data["suggestions"][0]["label"] == "Chicago, IL, United States"


def test_here_provider_requires_api_key() -> None:
    provider = HereRoutingProvider(api_key="")
    try:
        provider.autocomplete("Chicago")
        assert False, "Expected MissingApiKeyError"
    except MissingApiKeyError as exc:
        assert exc.status_code == 503


def test_here_provider_handles_429_rate_limit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "Too Many Requests"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = HereRoutingProvider(api_key="test-key", http_client=client)
    try:
        provider.geocode("Chicago, IL")
        assert False, "Expected ProviderRateLimitError"
    except ProviderRateLimitError as exc:
        assert exc.status_code == 429


def test_here_provider_fetches_offset_via_routes_and_deduplicates() -> None:
    # Primary route + near-duplicate, then two offset via routes (north & south)
    route_main = _encode_flex_polyline([(40.0, -90.0), (40.0, -88.0), (40.0, -86.0)])
    route_dup = _encode_flex_polyline([(40.0, -90.0), (40.01, -88.0), (40.0, -86.0)])
    route_north = _encode_flex_polyline([(40.0, -90.0), (40.6, -88.0), (40.0, -86.0)])
    route_south = _encode_flex_polyline([(40.0, -90.0), (39.4, -88.0), (40.0, -86.0)])

    calls: list[httpx.URL] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url)
        via = request.url.params.get("via")
        if via is None:
            # Verify truck parameters
            assert request.url.params.get("transportMode") == "truck"
            assert request.url.params.get("alternatives") == "2"
            assert request.url.params.get("spans") == "duration,length"
            assert int(request.url.params.get("vehicle[grossWeight]", "0")) > 25000
            return httpx.Response(
                200,
                json={
                    "routes": [
                        {
                            "id": "r-main",
                            "sections": [
                                {
                                    "polyline": route_main,
                                    "summary": {"length": 340000, "duration": 14400},
                                    "spans": [{"offset": 0, "duration": 14400, "length": 340000}],
                                }
                            ],
                        },
                        {
                            "id": "r-dup",
                            "sections": [
                                {
                                    "polyline": route_dup,
                                    "summary": {"length": 341000, "duration": 14500},
                                    "spans": [{"offset": 0, "duration": 14500, "length": 341000}],
                                }
                            ],
                        },
                    ]
                },
            )
        # Alternate via routes
        lat_str = via.split(",")[0]
        poly = route_north if float(lat_str) > 40.0 else route_south
        return httpx.Response(
            200,
            json={
                "routes": [
                    {
                        "id": f"r-via-{lat_str}",
                        "sections": [
                            {
                                "polyline": poly,
                                "summary": {"length": 380000, "duration": 16200},
                                "spans": [{"offset": 0, "duration": 16200, "length": 380000}],
                            }
                        ],
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = HereRoutingProvider(api_key="test-key", http_client=client)
    result = provider.get_truck_routes(
        origin=(40.0, -90.0),
        destination=(40.0, -86.0),
        departure_time=datetime(2026, 12, 20, 14, 0, tzinfo=timezone.utc),
        gross_weight_lb=65_000,
    )

    assert len(result.routes) == 3
    assert result.fewer_routes_reason is None
    assert len(calls) == 3  # 1 initial + 2 offset via calls
