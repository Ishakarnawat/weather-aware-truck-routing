"""API views for WeatherRoute."""

from datetime import datetime, timezone
from django.conf import settings
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from .services.routing_provider import HereRoutingProvider, ProviderError


def get_routing_provider() -> HereRoutingProvider:
    """Factory for the configured routing/geocoding provider."""
    return HereRoutingProvider(api_key=settings.HERE_API_KEY)


@api_view(["GET"])
def health(request: Request) -> Response:
    """Return service health and configuration status."""
    return Response(
        {
            "status": "ok",
            "service": "weatherroute-api",
            "here_configured": bool(settings.HERE_API_KEY),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )


@api_view(["GET"])
def autocomplete(request: Request) -> Response:
    """Return place autocomplete suggestions for a partial query `q`."""
    query = (request.query_params.get("q") or "").strip()
    if len(query) < 2:
        return Response(
            {"error": "Query parameter 'q' must be at least 2 characters."},
            status=400,
        )

    provider = get_routing_provider()
    try:
        suggestions = provider.autocomplete(query=query, limit=6)
    except ProviderError as exc:
        return Response({"error": str(exc)}, status=exc.status_code)

    return Response(
        {
            "query": query,
            "suggestions": [
                {
                    "id": s.id,
                    "title": s.title,
                    "label": s.label,
                    "lat": s.lat,
                    "lng": s.lng,
                }
                for s in suggestions
            ],
        }
    )
