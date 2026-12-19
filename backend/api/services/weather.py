"""Open-Meteo hourly weather client with coordinate deduplication, batching, caching, and 429 backoff."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import threading
import time
from typing import Any, Callable, Iterable, Optional
import httpx


OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY_VARS = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall"
DEFAULT_CACHE_TTL_SECONDS = 1800  # 30 minutes
MAX_BATCH_SIZE = 50
MAX_CONCURRENCY = 3


class WeatherProviderError(Exception):
    """Base error for weather provider failures."""

    status_code: int = 502


class WeatherTimeoutError(WeatherProviderError):
    status_code = 504


class WeatherRateLimitError(WeatherProviderError):
    status_code = 429


@dataclass(frozen=True)
class HourlyWeatherPoint:
    """Hourly forecast values for a single UTC hour."""

    wind_mph: Optional[float]
    wind_gusts_mph: Optional[float]
    rain_in_hr: Optional[float]
    snow_in_hr: Optional[float]
    forecast_hour_utc: str


def round_to_nearest_hour_utc(dt: datetime) -> datetime:
    """Round a datetime to the nearest UTC hour."""
    dt_utc = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    floored = dt_utc.replace(minute=0, second=0, microsecond=0)
    if dt_utc.minute >= 30:
        return floored + timedelta(hours=1)
    return floored


def format_open_meteo_hour(dt: datetime) -> str:
    """Format a UTC datetime as Open-Meteo's hourly timestamp key (YYYY-MM-DDTHH:00)."""
    dt_utc = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return dt_utc.strftime("%Y-%m-%dT%H:00")


def _coord_cache_key(lat: float, lng: float) -> tuple[float, float]:
    """Deduplicate nearby coordinates (~0.7 mile grid at mid-latitudes)."""
    return (round(lat, 2), round(lng, 2))


def _safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _parse_location_hourly(payload: dict[str, Any]) -> dict[str, HourlyWeatherPoint]:
    """Parse one Open-Meteo location payload into {hour_iso: HourlyWeatherPoint}."""
    hourly = payload.get("hourly") or {}
    times = hourly.get("time") or []
    winds = hourly.get("wind_speed_10m") or []
    gusts = hourly.get("wind_gusts_10m") or []
    rains = hourly.get("rain") or []
    showers = hourly.get("showers") or []
    snows = hourly.get("snowfall") or []

    by_hour: dict[str, HourlyWeatherPoint] = {}
    for idx, t_str in enumerate(times):
        wind = _safe_float(winds[idx]) if idx < len(winds) else None
        gust = _safe_float(gusts[idx]) if idx < len(gusts) else None
        rain_val = _safe_float(rains[idx]) if idx < len(rains) else None
        shower_val = _safe_float(showers[idx]) if idx < len(showers) else None
        snow = _safe_float(snows[idx]) if idx < len(snows) else None

        if rain_val is None or shower_val is None:
            total_rain: Optional[float] = None
        else:
            total_rain = rain_val + shower_val

        by_hour[str(t_str)] = HourlyWeatherPoint(
            wind_mph=wind,
            wind_gusts_mph=gust,
            rain_in_hr=total_rain,
            snow_in_hr=snow,
            forecast_hour_utc=str(t_str),
        )
    return by_hour


class OpenMeteoClient:
    """Thread-safe Open-Meteo client with 30-min TTL cache, batching, concurrency limit, and 429 backoff."""

    def __init__(
        self,
        http_client: httpx.Client | None = None,
        cache_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
        timeout_seconds: float = 15.0,
        sleep_fn: Callable[[float], None] = time.sleep,
        max_retries: int = 3,
    ) -> None:
        self._external_client = http_client
        self._cache_ttl = cache_ttl_seconds
        self._timeout = timeout_seconds
        self._sleep = sleep_fn
        self._max_retries = max_retries
        self._cache: dict[tuple[float, float], tuple[float, dict[str, HourlyWeatherPoint]]] = {}
        self._lock = threading.Lock()
        self._semaphore = threading.Semaphore(MAX_CONCURRENCY)

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def _get_cached(self, key: tuple[float, float]) -> Optional[dict[str, HourlyWeatherPoint]]:
        now = time.monotonic()
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            expires_at, data = entry
            if now >= expires_at:
                del self._cache[key]
                return None
            return data

    def _set_cached(self, key: tuple[float, float], data: dict[str, HourlyWeatherPoint]) -> None:
        expires_at = time.monotonic() + self._cache_ttl
        with self._lock:
            self._cache[key] = (expires_at, data)

    def _fetch_batch(self, keys: list[tuple[float, float]]) -> list[dict[str, HourlyWeatherPoint]]:
        params = {
            "latitude": ",".join(f"{k[0]:.4f}" for k in keys),
            "longitude": ",".join(f"{k[1]:.4f}" for k in keys),
            "hourly": HOURLY_VARS,
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "UTC",
            "forecast_days": 7,
        }

        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            with self._semaphore:
                try:
                    if self._external_client is not None:
                        resp = self._external_client.get(
                            OPEN_METEO_URL, params=params, timeout=self._timeout
                        )
                    else:
                        with httpx.Client(timeout=self._timeout) as client:
                            resp = client.get(OPEN_METEO_URL, params=params)
                except httpx.TimeoutException as exc:
                    raise WeatherTimeoutError("Open-Meteo weather request timed out.") from exc
                except httpx.HTTPError as exc:
                    raise WeatherProviderError(f"Open-Meteo network error: {exc}") from exc

            if resp.status_code == 429:
                if attempt < self._max_retries:
                    retry_after = resp.headers.get("Retry-After")
                    delay = float(retry_after) if retry_after and retry_after.isdigit() else (0.5 * (2**attempt))
                    self._sleep(delay)
                    continue
                raise WeatherRateLimitError("Open-Meteo rate limit exceeded. Please retry shortly.")

            if resp.status_code >= 400:
                raise WeatherProviderError(f"Open-Meteo returned HTTP {resp.status_code}.")

            payload = resp.json()
            if isinstance(payload, list):
                return [_parse_location_hourly(item) for item in payload]
            if isinstance(payload, dict):
                return [_parse_location_hourly(payload)]
            raise WeatherProviderError("Unexpected Open-Meteo response format.")

        raise WeatherProviderError(f"Open-Meteo request failed: {last_exc}")

    def fetch_hourly_forecasts(
        self,
        coordinates: Iterable[tuple[float, float]],
    ) -> dict[tuple[float, float], dict[str, HourlyWeatherPoint]]:
        """Fetch hourly forecasts for all coordinates, deduplicating & caching for 30 minutes."""
        unique_keys: list[tuple[float, float]] = []
        seen: set[tuple[float, float]] = set()
        results: dict[tuple[float, float], dict[str, HourlyWeatherPoint]] = {}

        for lat, lng in coordinates:
            key = _coord_cache_key(lat, lng)
            if key in seen:
                continue
            seen.add(key)
            cached = self._get_cached(key)
            if cached is not None:
                results[key] = cached
            else:
                unique_keys.append(key)

        if not unique_keys:
            return results

        batches = [
            unique_keys[i : i + MAX_BATCH_SIZE]
            for i in range(0, len(unique_keys), MAX_BATCH_SIZE)
        ]

        if len(batches) == 1:
            batch_results = [self._fetch_batch(batches[0])]
        else:
            with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
                batch_results = list(pool.map(self._fetch_batch, batches))

        for batch_keys, parsed_list in zip(batches, batch_results):
            for key, hourly_map in zip(batch_keys, parsed_list):
                self._set_cached(key, hourly_map)
                results[key] = hourly_map

        return results

    def get_weather_for_eta(
        self,
        forecasts: dict[tuple[float, float], dict[str, HourlyWeatherPoint]],
        lat: float,
        lng: float,
        eta_utc: datetime,
    ) -> Optional[HourlyWeatherPoint]:
        """Look up the forecast hour nearest to `eta_utc` for `(lat, lng)`."""
        key = _coord_cache_key(lat, lng)
        hourly_map = forecasts.get(key)
        if not hourly_map:
            return None
        nearest_hour = round_to_nearest_hour_utc(eta_utc)
        hour_key = format_open_meteo_hour(nearest_hour)
        return hourly_map.get(hour_key)
