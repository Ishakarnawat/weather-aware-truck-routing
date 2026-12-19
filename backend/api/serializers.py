"""DRF serializers for input validation on /api/plan and /api/corridor."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from rest_framework import serializers

FORECAST_WINDOW_HOURS = 168  # 7 days from Open-Meteo forecast_days=7


def _validate_departure_time(value: datetime) -> datetime:
    dt_utc = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    now_utc = datetime.now(timezone.utc)
    if dt_utc < now_utc - timedelta(minutes=5):
        raise serializers.ValidationError("Departure time must not be in the past.")
    if dt_utc > now_utc + timedelta(hours=FORECAST_WINDOW_HOURS):
        raise serializers.ValidationError(
            f"Departure time must be within the {FORECAST_WINDOW_HOURS}-hour (7-day) forecast window."
        )
    return dt_utc


class PlanRequestSerializer(serializers.Serializer):
    """Validate inputs for POST /api/plan."""

    origin = serializers.CharField(max_length=300, trim_whitespace=True)
    destination = serializers.CharField(max_length=300, trim_whitespace=True)
    origin_lat = serializers.FloatField(required=False, allow_null=True, min_value=-90, max_value=90)
    origin_lng = serializers.FloatField(required=False, allow_null=True, min_value=-180, max_value=180)
    destination_lat = serializers.FloatField(required=False, allow_null=True, min_value=-90, max_value=90)
    destination_lng = serializers.FloatField(required=False, allow_null=True, min_value=-180, max_value=180)
    departure_time = serializers.DateTimeField()
    departure_is_origin_local = serializers.BooleanField(required=False, default=False)
    load_weight_lb = serializers.FloatField(min_value=1.0, max_value=200_000.0)
    sampling_interval_miles = serializers.ChoiceField(choices=[10, 25, 50], default=25)

    def validate_origin(self, value: str) -> str:
        if not value:
            raise serializers.ValidationError("Origin is required.")
        return value

    def validate_destination(self, value: str) -> str:
        if not value:
            raise serializers.ValidationError("Destination is required.")
        return value

    def validate_departure_time(self, value: datetime) -> datetime:
        # Full origin-timezone validation runs in the view once origin coords are resolved
        if value.tzinfo is not None:
            return _validate_departure_time(value)
        return value

    def validate(self, attrs: dict) -> dict:
        if (attrs.get("origin_lat") is None) != (attrs.get("origin_lng") is None):
            raise serializers.ValidationError("origin_lat and origin_lng must be provided together.")
        if (attrs.get("destination_lat") is None) != (attrs.get("destination_lng") is None):
            raise serializers.ValidationError("destination_lat and destination_lng must be provided together.")
        return attrs


class CorridorRouteSerializer(serializers.Serializer):
    """A single route geometry passed to /api/corridor."""

    route_id = serializers.CharField(max_length=64)
    geometry = serializers.ListField(
        child=serializers.ListField(
            child=serializers.FloatField(),
            min_length=2,
            max_length=2,
        ),
        min_length=2,
    )


class CorridorRequestSerializer(serializers.Serializer):
    """Validate inputs for POST /api/corridor."""

    routes = serializers.ListField(child=CorridorRouteSerializer(), min_length=1, max_length=5)
    departure_time = serializers.DateTimeField()
    load_weight_lb = serializers.FloatField(min_value=1.0, max_value=200_000.0)

    def validate_departure_time(self, value: datetime) -> datetime:
        # Full origin-timezone validation runs in the view once origin coords are resolved
        if value.tzinfo is not None:
            return _validate_departure_time(value)
        return value
