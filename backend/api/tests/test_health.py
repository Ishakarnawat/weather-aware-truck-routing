"""Tests for health and CORS configuration."""

from django.test import Client


def test_health_endpoint_returns_ok() -> None:
    """GET /api/health returns 200 with expected JSON keys."""
    client = Client()
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "weatherroute-api"
    assert "here_configured" in data
    assert "timestamp" in data


def test_cors_allows_configured_origin() -> None:
    """CORS headers are returned for the configured frontend origin."""
    client = Client()
    response = client.get(
        "/api/health",
        HTTP_ORIGIN="http://localhost:5173",
    )
    assert response.status_code == 200
    assert response.headers.get("Access-Control-Allow-Origin") == "http://localhost:5173"
