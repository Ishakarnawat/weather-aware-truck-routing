"""API views for WeatherRoute."""

from datetime import datetime, timezone
from django.conf import settings
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response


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
