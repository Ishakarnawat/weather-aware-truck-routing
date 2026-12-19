"""API views for WeatherRoute."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import threading
import time
from django.conf import settings
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from .serializers import (
    FORECAST_WINDOW_HOURS,
    CorridorRequestSerializer,
    PlanRequestSerializer,
)
from .services.checkpoints import sample_route_checkpoints
from .services.corridor import compute_corridor_heatmap
from .services.geo import METERS_PER_MILE
from .services.recommendation import (
    CheckpointRiskInput,
    RouteEvaluationInput,
    recommend_routes,
)
from .services.risk import calculate_overall_risk
from .services.routing_provider import (
    HereRoutingProvider,
    OpenRouteServiceProvider,
    OsrmPhotonRoutingProvider,
    PlaceLocation,
    ProviderError,
    RoutingProvider,
)
from .services.tz import format_local_eta, get_timezone_name, interpret_in_timezone
from .services.weather import OpenMeteoClient, WeatherProviderError
from .services.weather_fixtures import create_fixture_weather_client

_WEATHER_CLIENT = OpenMeteoClient()
_PLAN_LOCK = threading.Lock()
_PLAN_CACHE: dict[str, tuple[float, dict]] = {}
_PLAN_CACHE_TTL_SECONDS = 15.0


def get_routing_provider() -> RoutingProvider:
    """Factory for the configured routing/geocoding provider."""
    if settings.ROUTING_PROVIDER == "here" or (
        settings.ROUTING_PROVIDER == "auto" and settings.HERE_API_KEY
    ):
        return HereRoutingProvider(api_key=settings.HERE_API_KEY)
    if settings.ROUTING_PROVIDER == "ors" or (
        settings.ROUTING_PROVIDER == "auto" and settings.ORS_API_KEY
    ):
        return OpenRouteServiceProvider(api_key=settings.ORS_API_KEY)
    return OsrmPhotonRoutingProvider(fallback_max_mph=settings.FALLBACK_TRUCK_MAX_MPH)


def get_weather_client() -> OpenMeteoClient:
    """Return shared Open-Meteo client, or dev-only fixture client when DEBUG & WEATHER_FIXTURE are set."""
    if settings.DEBUG and settings.WEATHER_FIXTURE:
        return create_fixture_weather_client(settings.WEATHER_FIXTURE)
    return _WEATHER_CLIENT


@api_view(["GET"])
def health(request: Request) -> Response:
    """Return service health and configuration status."""
    return Response(
        {
            "status": "ok",
            "service": "weatherroute-api",
            "here_configured": bool(settings.HERE_API_KEY),
            "routing_mode": "here_truck" if settings.HERE_API_KEY else "osrm_car_fallback",
            "fixture_mode": settings.WEATHER_FIXTURE if (settings.DEBUG and settings.WEATHER_FIXTURE) else None,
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

    bias_lat_raw = request.query_params.get("bias_lat")
    bias_lng_raw = request.query_params.get("bias_lng")
    bias_lat = float(bias_lat_raw) if bias_lat_raw is not None else None
    bias_lng = float(bias_lng_raw) if bias_lng_raw is not None else None

    provider = get_routing_provider()
    try:
        suggestions = provider.autocomplete(
            query=query,
            limit=6,
            bias_lat=bias_lat,
            bias_lng=bias_lng,
        )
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
                    "place_type": getattr(s, "place_type", "place"),
                    "is_broad_region": getattr(s, "is_broad_region", False),
                    "confidence": getattr(s, "confidence", "high"),
                }
                for s in suggestions
            ],
        }
    )


@api_view(["POST"])
def plan_route(request: Request) -> Response:
    """Plan up to 3 truck routes, sample ETA weather checkpoints, and recommend the safest route."""
    t_start = time.perf_counter()
    serializer = PlanRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {"error": "Invalid route plan input.", "details": serializer.errors},
            status=400,
        )

    data = serializer.validated_data
    cache_key = hashlib.sha256(
        json.dumps(
            {
                "origin": data["origin"],
                "destination": data["destination"],
                "origin_lat": data.get("origin_lat"),
                "origin_lng": data.get("origin_lng"),
                "destination_lat": data.get("destination_lat"),
                "destination_lng": data.get("destination_lng"),
                "departure_time": data["departure_time"].isoformat(),
                "departure_is_origin_local": bool(data.get("departure_is_origin_local")),
                "load_weight_lb": float(data["load_weight_lb"]),
                "sampling_interval_miles": int(data["sampling_interval_miles"]),
                "fixture": settings.WEATHER_FIXTURE if settings.DEBUG else "",
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    now_mono = time.monotonic()
    with _PLAN_LOCK:
        cached = _PLAN_CACHE.get(cache_key)
        if cached is not None and now_mono < cached[0]:
            cached_payload = dict(cached[1])
            cached_payload["cached"] = True
            cached_payload["timing_ms"] = round((time.perf_counter() - t_start) * 1000, 1)
            return Response(cached_payload)
    load_weight_lb: float = float(data["load_weight_lb"])
    interval_miles: int = int(data["sampling_interval_miles"])
    empty_truck_lb: int = settings.EMPTY_TRUCK_WEIGHT_LB
    gross_weight_lb: float = load_weight_lb + empty_truck_lb

    routing_provider = get_routing_provider()
    weather_client = get_weather_client()

    try:
        if data.get("origin_lat") is not None and data.get("origin_lng") is not None:
            origin_loc = PlaceLocation(
                label=data["origin"],
                lat=float(data["origin_lat"]),
                lng=float(data["origin_lng"]),
            )
        else:
            origin_loc = routing_provider.geocode(data["origin"])

        if data.get("destination_lat") is not None and data.get("destination_lng") is not None:
            dest_loc = PlaceLocation(
                label=data["destination"],
                lat=float(data["destination_lat"]),
                lng=float(data["destination_lng"]),
            )
        else:
            dest_loc = routing_provider.geocode(
                data["destination"],
                bias_lat=origin_loc.lat,
                bias_lng=origin_loc.lng,
            )

        origin_tz = get_timezone_name(origin_loc.lat, origin_loc.lng)
        departure_time = interpret_in_timezone(
            data["departure_time"],
            origin_tz,
            force_tz=bool(data.get("departure_is_origin_local")),
        )
        now_utc = datetime.now(timezone.utc)
        if departure_time < now_utc - timedelta(minutes=5):
            return Response({"error": "Departure time must not be in the past."}, status=400)
        if departure_time > now_utc + timedelta(hours=FORECAST_WINDOW_HOURS):
            return Response(
                {
                    "error": (
                        f"Departure time must be within the {FORECAST_WINDOW_HOURS}-hour (7-day) forecast window."
                    )
                },
                status=400,
            )

        route_result = routing_provider.get_truck_routes(
            origin=(origin_loc.lat, origin_loc.lng),
            destination=(dest_loc.lat, dest_loc.lng),
            departure_time=departure_time,
            gross_weight_lb=gross_weight_lb,
        )
    except ProviderError as exc:
        return Response({"error": str(exc)}, status=exc.status_code)

    forecast_limit = datetime.now(timezone.utc) + timedelta(hours=FORECAST_WINDOW_HOURS)
    for raw_route in route_result.routes:
        arrival_utc = departure_time + timedelta(seconds=raw_route.duration_seconds)
        if arrival_utc > forecast_limit:
            return Response(
                {
                    "error": (
                        f"Trip arrival ({arrival_utc.strftime('%Y-%m-%d %H:%M UTC')}) exceeds the "
                        f"{FORECAST_WINDOW_HOURS}-hour forecast window. Choose an earlier departure."
                    )
                },
                status=400,
            )

    sampled_by_route = []
    all_coords: list[tuple[float, float]] = []
    for raw_route in route_result.routes:
        cps = sample_route_checkpoints(
            coords=raw_route.coords,
            spans=raw_route.spans,
            total_distance_meters=raw_route.distance_meters,
            total_duration_seconds=raw_route.duration_seconds,
            departure_time=departure_time,
            interval_miles=interval_miles,
            max_plausible_speed_mph=settings.MAX_PLAUSIBLE_SPEED_MPH,
        )
        sampled_by_route.append((raw_route, cps))
        for cp in cps:
            all_coords.append((cp.lat, cp.lng))

    try:
        forecasts = weather_client.fetch_hourly_forecasts(all_coords)
    except WeatherProviderError as exc:
        return Response({"error": str(exc)}, status=exc.status_code)

    eval_inputs: list[RouteEvaluationInput] = []
    route_checkpoints_payload: dict[str, list[dict]] = {}

    for raw_route, cps in sampled_by_route:
        cp_eval_inputs: list[CheckpointRiskInput] = []
        cp_dicts: list[dict] = []

        for cp in cps:
            wp = weather_client.get_weather_for_eta(forecasts, cp.lat, cp.lng, cp.eta_utc)
            if wp is None:
                assessment = calculate_overall_risk(None, None, None, load_weight_lb)
                weather_dict = {
                    "wind_mph": None,
                    "wind_gusts_mph": None,
                    "rain_in_hr": None,
                    "snow_in_hr": None,
                    "forecast_hour_utc": None,
                }
            else:
                assessment = calculate_overall_risk(
                    wind_mph=wp.wind_mph,
                    rain_in_hr=wp.rain_in_hr,
                    snow_in_hr=wp.snow_in_hr,
                    load_weight_lb=load_weight_lb,
                )
                weather_dict = {
                    "wind_mph": round(wp.wind_mph, 1) if wp.wind_mph is not None else None,
                    "wind_gusts_mph": round(wp.wind_gusts_mph, 1) if wp.wind_gusts_mph is not None else None,
                    "rain_in_hr": round(wp.rain_in_hr, 2) if wp.rain_in_hr is not None else None,
                    "snow_in_hr": round(wp.snow_in_hr, 2) if wp.snow_in_hr is not None else None,
                    "forecast_hour_utc": wp.forecast_hour_utc,
                }

            cp_eval_inputs.append(
                CheckpointRiskInput(
                    mile_marker=cp.mile_marker,
                    risk_level=assessment.level,
                    reason=assessment.reason,
                )
            )
            cp_dicts.append(
                {
                    "index": cp.index,
                    "lat": cp.lat,
                    "lng": cp.lng,
                    "mile_marker": cp.mile_marker,
                    "eta_utc": cp.eta_utc.isoformat(),
                    "eta_local_iso": cp.eta_local_iso,
                    "timezone_name": cp.timezone_name,
                    "timezone_abbr": cp.timezone_abbr,
                    "elapsed_seconds": cp.elapsed_seconds,
                    "eta_source": cp.eta_source,
                    "implied_speed_mph": cp.implied_speed_mph,
                    "eta_plausible": cp.eta_plausible,
                    "eta_warning": cp.eta_warning,
                    "weather": weather_dict,
                    "risk_level": assessment.level.value,
                    "risk_reason": assessment.reason,
                    "load_escalated": assessment.load_escalated,
                }
            )

        distance_miles = raw_route.distance_meters / METERS_PER_MILE
        eval_inputs.append(
            RouteEvaluationInput(
                route_id=raw_route.route_id,
                name=raw_route.name,
                distance_miles=distance_miles,
                duration_seconds=raw_route.duration_seconds,
                checkpoints=cp_eval_inputs,
            )
        )
        route_checkpoints_payload[raw_route.route_id] = cp_dicts

    rec = recommend_routes(eval_inputs)
    summary_by_id = {s.route_id: s for s in rec.routes}

    dest_tz = get_timezone_name(dest_loc.lat, dest_loc.lng)
    routes_payload = []
    for raw_route, _ in sampled_by_route:
        summary = summary_by_id[raw_route.route_id]
        eta_dt = departure_time + timedelta(seconds=raw_route.duration_seconds)
        eta_local_iso, eta_tz_abbr = format_local_eta(eta_dt, dest_tz)
        routes_payload.append(
            {
                "route_id": raw_route.route_id,
                "name": raw_route.name,
                "distance_miles": summary.distance_miles,
                "duration_seconds": summary.duration_seconds,
                "eta_utc": eta_dt.isoformat(),
                "eta_local_iso": eta_local_iso,
                "timezone_abbr": eta_tz_abbr,
                "geometry": [[round(lng, 5), round(lat, 5)] for lat, lng in raw_route.coords],
                "miles_by_risk": summary.miles_by_risk,
                "average_risk": summary.average_risk,
                "incomplete_forecast": summary.incomplete_forecast,
                "eligible": summary.eligible,
                "ineligibility_reasons": summary.ineligibility_reasons,
                "rank": summary.rank,
                "checkpoints": route_checkpoints_payload[raw_route.route_id],
            }
        )

    dep_local_iso, dep_tz_abbr = format_local_eta(departure_time, origin_tz)
    fixture_active = settings.WEATHER_FIXTURE if (settings.DEBUG and settings.WEATHER_FIXTURE) else None

    payload = {
        "origin": {
            "label": origin_loc.label,
            "lat": origin_loc.lat,
            "lng": origin_loc.lng,
            "place_type": origin_loc.place_type,
            "is_broad_region": origin_loc.is_broad_region,
            "confidence": origin_loc.confidence,
        },
        "destination": {
            "label": dest_loc.label,
            "lat": dest_loc.lat,
            "lng": dest_loc.lng,
            "place_type": dest_loc.place_type,
            "is_broad_region": dest_loc.is_broad_region,
            "confidence": dest_loc.confidence,
        },
        "departure_time": departure_time.isoformat(),
        "departure_local_iso": dep_local_iso,
        "origin_timezone": origin_tz,
        "origin_timezone_abbr": dep_tz_abbr,
        "load_weight_lb": load_weight_lb,
        "empty_truck_weight_lb": empty_truck_lb,
        "gross_weight_lb": gross_weight_lb,
        "sampling_interval_miles": interval_miles,
        "rest_breaks_modeled": False,
        "routing_mode": route_result.routing_mode,
        "duration_label": route_result.duration_label,
        "fixture_mode": fixture_active,
        "fewer_routes_reason": route_result.fewer_routes_reason,
        "recommendation": {
            "recommended_route_id": rec.recommended_route_id,
            "has_safe_route": rec.has_safe_route,
            "headline": rec.headline,
            "explanation": rec.explanation,
        },
        "routes": routes_payload,
        "cached": False,
        "timing_ms": round((time.perf_counter() - t_start) * 1000, 1),
    }
    with _PLAN_LOCK:
        _PLAN_CACHE[cache_key] = (time.monotonic() + _PLAN_CACHE_TTL_SECONDS, payload)
    return Response(payload)


@api_view(["POST"])
def corridor_heatmap(request: Request) -> Response:
    """Return 0..48h weather risk grid along the routes' corridor."""
    t_start = time.perf_counter()
    serializer = CorridorRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {"error": "Invalid corridor request.", "details": serializer.errors},
            status=400,
        )

    data = serializer.validated_data
    geometries = [r["geometry"] for r in data["routes"]]
    weather_client = get_weather_client()

    try:
        payload = compute_corridor_heatmap(
            route_geometries=geometries,
            departure_time=data["departure_time"],
            load_weight_lb=float(data["load_weight_lb"]),
            weather_client=weather_client,
        )
    except WeatherProviderError as exc:
        return Response({"error": str(exc)}, status=exc.status_code)

    payload["timing_ms"] = round((time.perf_counter() - t_start) * 1000, 1)
    return Response(payload)
