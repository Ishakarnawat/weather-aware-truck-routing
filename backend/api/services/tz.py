"""Timezone lookup and DST-aware local ETA formatting."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from timezonefinder import TimezoneFinder

_TF = TimezoneFinder()


def get_timezone_name(lat: float, lng: float) -> str:
    """Return the IANA timezone name for (lat, lng), falling back to 'UTC'."""
    try:
        tz = _TF.timezone_at(lng=lng, lat=lat)
        return tz or "UTC"
    except Exception:
        return "UTC"


def format_local_eta(eta_utc: datetime, tz_name: str) -> tuple[str, str]:
    """Convert a UTC datetime to `tz_name` and return (local_iso, tz_abbr)."""
    utc_dt = eta_utc.replace(tzinfo=timezone.utc) if eta_utc.tzinfo is None else eta_utc.astimezone(timezone.utc)
    try:
        zone = ZoneInfo(tz_name)
    except Exception:
        zone = timezone.utc
    local_dt = utc_dt.astimezone(zone)
    abbr = local_dt.tzname() or tz_name
    return local_dt.isoformat(), abbr


def interpret_in_timezone(naive_or_aware: datetime, tz_name: str, force_tz: bool = False) -> datetime:
    """Interpret a datetime in `tz_name` (when naive or `force_tz=True`) and return UTC."""
    try:
        zone = ZoneInfo(tz_name)
    except Exception:
        zone = timezone.utc

    if naive_or_aware.tzinfo is None:
        return naive_or_aware.replace(tzinfo=zone).astimezone(timezone.utc)
    if force_tz:
        wall = naive_or_aware.replace(tzinfo=None)
        return wall.replace(tzinfo=zone).astimezone(timezone.utc)
    return naive_or_aware.astimezone(timezone.utc)
