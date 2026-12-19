"""Routing & geocoding provider interface and HERE Platform v7/v8 implementation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol
import httpx

from .geo import (
    METERS_PER_MILE,
    compute_offset_via_points,
    cumulative_distances_miles,
    has_backtracking,
    haversine_miles,
    is_near_duplicate_route,
)
from .polyline import decode_flexible_polyline

LB_TO_KG = 0.45359237
DEFAULT_AT_CENTER = "39.8283,-98.5795"


class ProviderError(Exception):
    """Base error for external routing/geocoding provider failures."""

    status_code: int = 502


class MissingApiKeyError(ProviderError):
    status_code = 503


class ProviderTimeoutError(ProviderError):
    status_code = 504


class ProviderRateLimitError(ProviderError):
    status_code = 429


class GeocodingNotFoundError(ProviderError):
    status_code = 400


class NoRouteFoundError(ProviderError):
    status_code = 422


@dataclass(frozen=True)
class PlaceSuggestion:
    """Autocomplete suggestion returned to the frontend."""

    id: str
    title: str
    label: str
    lat: float
    lng: float
    place_type: str = "place"
    is_broad_region: bool = False
    confidence: str = "high"


@dataclass(frozen=True)
class PlaceLocation:
    """Resolved coordinate and label for an origin/destination."""

    label: str
    lat: float
    lng: float
    place_type: str = "place"
    is_broad_region: bool = False
    confidence: str = "high"


@dataclass(frozen=True)
class RawRoute:
    """Decoded route geometry and timing from the routing provider."""

    route_id: str
    name: str
    coords: list[tuple[float, float]]
    distance_meters: int
    duration_seconds: int
    spans: list[dict[str, Any]]


@dataclass(frozen=True)
class RouteFetchResult:
    """Collection of up to 3 genuine truck routes plus optional explanation if < 3."""

    routes: list[RawRoute]
    fewer_routes_reason: str | None = None
    routing_mode: str = "here_truck"
    duration_label: str = "truck routing"


class RoutingProvider(Protocol):
    """Provider interface for geocoding, autocomplete, and truck routing."""

    def autocomplete(
        self,
        query: str,
        limit: int = 6,
        bias_lat: float | None = None,
        bias_lng: float | None = None,
    ) -> list[PlaceSuggestion]: ...

    def geocode(
        self,
        query: str,
        bias_lat: float | None = None,
        bias_lng: float | None = None,
    ) -> PlaceLocation: ...

    def get_truck_routes(
        self,
        origin: tuple[float, float],
        destination: tuple[float, float],
        departure_time: datetime,
        gross_weight_lb: float,
    ) -> RouteFetchResult: ...


class HereRoutingProvider:
    """HERE Geocoding/Autosuggest v7 + Routing API v8 (truck mode) client."""

    AUTOSUGGEST_URL = "https://autosuggest.search.hereapi.com/v1/autosuggest"
    GEOCODE_URL = "https://geocode.search.hereapi.com/v1/geocode"
    ROUTES_URL = "https://router.hereapi.com/v8/routes"

    def __init__(
        self,
        api_key: str,
        http_client: httpx.Client | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.api_key = api_key.strip()
        self._external_client = http_client
        self._timeout = timeout_seconds

    def _require_key(self) -> str:
        if not self.api_key:
            raise MissingApiKeyError(
                "HERE_API_KEY is not configured on the server. "
                "Add HERE_API_KEY to backend/.env (see https://platform.here.com/)."
            )
        return self.api_key

    def _get_json(self, url: str, params: dict[str, Any] | list[tuple[str, Any]]) -> dict[str, Any]:
        key = self._require_key()
        if isinstance(params, list):
            req_params = [*params, ("apiKey", key)]
        else:
            req_params = {**params, "apiKey": key}

        try:
            if self._external_client is not None:
                resp = self._external_client.get(url, params=req_params, timeout=self._timeout)
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    resp = client.get(url, params=req_params)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("HERE API request timed out. Please try again.") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"HERE API network error: {exc}") from exc

        if resp.status_code == 429:
            raise ProviderRateLimitError("HERE API rate limit exceeded. Please wait and retry.")
        if resp.status_code in (401, 403):
            raise ProviderError("HERE API key was rejected. Verify HERE_API_KEY.")
        if resp.status_code >= 400:
            raise ProviderError(f"HERE API returned HTTP {resp.status_code}.")

        return resp.json()

    def autocomplete(
        self,
        query: str,
        limit: int = 6,
        bias_lat: float | None = None,
        bias_lng: float | None = None,
    ) -> list[PlaceSuggestion]:
        at_param = f"{bias_lat:.5f},{bias_lng:.5f}" if bias_lat is not None and bias_lng is not None else DEFAULT_AT_CENTER
        data = self._get_json(
            self.AUTOSUGGEST_URL,
            {
                "q": query,
                "at": at_param,
                "limit": limit,
            },
        )
        suggestions: list[PlaceSuggestion] = []
        for item in data.get("items", []):
            pos = item.get("position")
            if not pos or "lat" not in pos or "lng" not in pos:
                continue
            title = item.get("title", "")
            address_label = (item.get("address") or {}).get("label") or title
            result_type = str(item.get("resultType") or "place")
            is_broad = result_type in ("administrativeArea", "country", "state", "county")
            suggestions.append(
                PlaceSuggestion(
                    id=str(item.get("id") or f"{pos['lat']},{pos['lng']}"),
                    title=title,
                    label=address_label,
                    lat=float(pos["lat"]),
                    lng=float(pos["lng"]),
                    place_type=result_type,
                    is_broad_region=is_broad,
                    confidence="low" if is_broad else "high",
                )
            )
        return suggestions

    def geocode(
        self,
        query: str,
        bias_lat: float | None = None,
        bias_lng: float | None = None,
    ) -> PlaceLocation:
        params: dict[str, Any] = {"q": query, "limit": 5}
        if bias_lat is not None and bias_lng is not None:
            params["at"] = f"{bias_lat:.5f},{bias_lng:.5f}"
        data = self._get_json(self.GEOCODE_URL, params)
        items = data.get("items", [])
        if not items:
            raise GeocodingNotFoundError(f"Could not find location for '{query}'.")
        # Prefer specific localities/addresses over broad administrative regions
        preferred = sorted(
            items,
            key=lambda it: (
                1 if str(it.get("resultType") or "") in ("administrativeArea", "country") else 0
            ),
        )
        top = preferred[0]
        pos = top.get("position") or {}
        if "lat" not in pos or "lng" not in pos:
            raise GeocodingNotFoundError(f"Location '{query}' returned no coordinates.")
        label = (top.get("address") or {}).get("label") or top.get("title") or query
        result_type = str(top.get("resultType") or "place")
        query_score = float(((top.get("scoring") or {}).get("queryScore")) or 1.0)
        is_broad = result_type in ("administrativeArea", "country")
        confidence = "low" if (is_broad or query_score < 0.6) else ("medium" if query_score < 0.85 else "high")
        return PlaceLocation(
            label=label,
            lat=float(pos["lat"]),
            lng=float(pos["lng"]),
            place_type=result_type,
            is_broad_region=is_broad,
            confidence=confidence,
        )

    def _request_routes(
        self,
        origin: tuple[float, float],
        destination: tuple[float, float],
        departure_iso: str,
        gross_weight_kg: int,
        alternatives: int = 2,
        via: tuple[float, float] | None = None,
    ) -> list[dict[str, Any]]:
        params: list[tuple[str, Any]] = [
            ("transportMode", "truck"),
            ("origin", f"{origin[0]},{origin[1]}"),
            ("destination", f"{destination[0]},{destination[1]}"),
            ("departureTime", departure_iso),
            ("return", "polyline,summary"),
            ("spans", "duration,length"),
            ("vehicle[grossWeight]", gross_weight_kg),
        ]
        if via is not None:
            params.append(("via", f"{via[0]},{via[1]}!passThrough=true"))
        elif alternatives > 0:
            params.append(("alternatives", alternatives))

        data = self._get_json(self.ROUTES_URL, params)
        return list(data.get("routes", []))

    def _parse_here_route(self, route_obj: dict[str, Any], index: int) -> RawRoute | None:
        sections = route_obj.get("sections") or []
        if not sections:
            return None

        all_coords: list[tuple[float, float]] = []
        combined_spans: list[dict[str, Any]] = []
        total_distance = 0
        total_duration = 0

        for sec in sections:
            poly = sec.get("polyline")
            if not poly:
                continue
            sec_coords = decode_flexible_polyline(poly)
            if not sec_coords:
                continue
            coord_offset = len(all_coords)
            all_coords.extend(sec_coords)

            summary = sec.get("summary") or {}
            total_distance += int(summary.get("length", 0))
            total_duration += int(summary.get("duration", 0))

            for span in sec.get("spans") or []:
                copied = dict(span)
                if isinstance(copied.get("offset"), int):
                    copied["offset"] = copied["offset"] + coord_offset
                combined_spans.append(copied)

        if len(all_coords) < 2:
            return None

        return RawRoute(
            route_id=str(route_obj.get("id") or f"route-{index + 1}"),
            name=f"Route {index + 1}",
            coords=all_coords,
            distance_meters=total_distance,
            duration_seconds=total_duration,
            spans=combined_spans,
        )

    def get_truck_routes(
        self,
        origin: tuple[float, float],
        destination: tuple[float, float],
        departure_time: datetime,
        gross_weight_lb: float,
    ) -> RouteFetchResult:
        dep_utc = (
            departure_time.replace(tzinfo=timezone.utc)
            if departure_time.tzinfo is None
            else departure_time.astimezone(timezone.utc)
        )
        departure_iso = dep_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        gross_weight_kg = max(1000, round(gross_weight_lb * LB_TO_KG))
        direct_miles = haversine_miles(origin[0], origin[1], destination[0], destination[1])

        raw_candidates: list[dict[str, Any]] = self._request_routes(
            origin=origin,
            destination=destination,
            departure_iso=departure_iso,
            gross_weight_kg=gross_weight_kg,
            alternatives=2,
        )

        accepted: list[RawRoute] = []

        def _try_accept(candidate: dict[str, Any]) -> None:
            if len(accepted) >= 3:
                return
            parsed = self._parse_here_route(candidate, len(accepted))
            if parsed is None:
                return
            route_miles = parsed.distance_meters / METERS_PER_MILE
            if has_backtracking(parsed.coords, route_miles, direct_miles):
                return
            if any(is_near_duplicate_route(parsed.coords, existing.coords) for existing in accepted):
                return
            accepted.append(
                RawRoute(
                    route_id=f"route-{len(accepted) + 1}",
                    name=f"Route {len(accepted) + 1}",
                    coords=parsed.coords,
                    distance_meters=parsed.distance_meters,
                    duration_seconds=parsed.duration_seconds,
                    spans=parsed.spans,
                )
            )

        for cand in raw_candidates:
            _try_accept(cand)

        # If HERE returned fewer than 3 genuine routes, request offset via points
        if len(accepted) < 3:
            for via_pt in compute_offset_via_points(origin, destination):
                if len(accepted) >= 3:
                    break
                try:
                    via_candidates = self._request_routes(
                        origin=origin,
                        destination=destination,
                        departure_iso=departure_iso,
                        gross_weight_kg=gross_weight_kg,
                        alternatives=0,
                        via=via_pt,
                    )
                except ProviderError:
                    continue
                for cand in via_candidates:
                    _try_accept(cand)

        if not accepted:
            raise NoRouteFoundError(
                "No valid truck route could be found between the selected origin and destination."
            )

        fewer_reason: str | None = None
        if len(accepted) < 3:
            fewer_reason = (
                f"Only {len(accepted)} distinct non-backtracking truck route(s) exist "
                "between these locations for the specified vehicle weight."
            )

        return RouteFetchResult(routes=accepted, fewer_routes_reason=fewer_reason)


class OsrmPhotonRoutingProvider:
    """Zero-key OpenStreetMap fallback using Komoot Photon / Nominatim + OSRM."""

    PHOTON_URL = "https://photon.komoot.io/api"
    NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
    OSRM_URLS = (
        "https://router.project-osrm.org/route/v1/driving",
        "https://routing.openstreetmap.de/routed-car/route/v1/driving",
    )

    _BROAD_TYPES = frozenset({"state", "region", "country", "county", "province", "administrative"})
    _CITY_TYPES = frozenset({"city", "town", "village", "municipality", "borough", "suburb", "locality"})
    _ADDRESS_TYPES = frozenset({"house", "street", "building", "address"})

    def __init__(
        self,
        http_client: httpx.Client | None = None,
        timeout_seconds: float = 10.0,
        fallback_max_mph: float = 55.0,
    ) -> None:
        self._external_client = http_client
        self._timeout = timeout_seconds
        self._fallback_max_mph = max(10.0, float(fallback_max_mph))

    def _get_json(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        headers = {"User-Agent": "WeatherRoute/1.0 (https://github.com/Ishakarnawat/weather-aware-truck-routing)"}
        try:
            if self._external_client is not None:
                resp = self._external_client.get(url, params=params, headers=headers, timeout=self._timeout)
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    resp = client.get(url, params=params, headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Routing/geocoding request timed out. Please try again.") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Routing/geocoding network error: {exc}") from exc

        if resp.status_code == 429:
            raise ProviderRateLimitError("OpenStreetMap routing rate limit exceeded. Please wait and retry.")
        if resp.status_code >= 400:
            raise ProviderError(f"Routing/geocoding provider returned HTTP {resp.status_code}.")
        return resp.json()

    @staticmethod
    def _format_photon_label(props: dict[str, Any]) -> tuple[str, str]:
        name = str(props.get("name") or props.get("city") or props.get("street") or "").strip()
        parts = [
            str(props.get(k) or "").strip()
            for k in ("name", "city", "state", "country")
            if props.get(k)
        ]
        deduped: list[str] = []
        for p in parts:
            if not deduped or deduped[-1].lower() != p.lower():
                deduped.append(p)
        label = ", ".join(deduped) or name or "Unknown location"
        title = name or deduped[0] if deduped else label
        return title, label

    @classmethod
    def _classify_photon_type(cls, props: dict[str, Any]) -> tuple[str, bool, str, int]:
        raw_type = str(props.get("type") or props.get("osm_value") or "place").lower()
        is_broad = raw_type in cls._BROAD_TYPES
        if raw_type in cls._ADDRESS_TYPES:
            return raw_type, False, "high", 0
        if raw_type in cls._CITY_TYPES:
            return raw_type, False, "high", 1
        if not is_broad:
            return raw_type, False, "medium", 2
        return raw_type, True, "low", 3

    def _nominatim_autocomplete(self, query: str, limit: int = 6) -> list[PlaceSuggestion]:
        headers = {"User-Agent": "WeatherRoute/1.0 (https://github.com/Ishakarnawat/weather-aware-truck-routing)"}
        params = {"q": query, "format": "jsonv2", "addressdetails": 1, "limit": max(limit, 8)}
        try:
            if self._external_client is not None:
                resp = self._external_client.get(self.NOMINATIM_URL, params=params, headers=headers, timeout=self._timeout)
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    resp = client.get(self.NOMINATIM_URL, params=params, headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("Geocoding request timed out. Please try again.") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"Geocoding network error: {exc}") from exc

        if resp.status_code == 429:
            raise ProviderRateLimitError("OpenStreetMap geocoding rate limit exceeded. Please retry.")
        if resp.status_code >= 400:
            raise ProviderError(f"Nominatim returned HTTP {resp.status_code}.")

        ranked: list[tuple[int, int, PlaceSuggestion]] = []
        for idx, item in enumerate(resp.json()):
            lat = float(item["lat"])
            lng = float(item["lon"])
            addresstype = str(item.get("addresstype") or item.get("type") or "place").lower()
            is_broad = addresstype in self._BROAD_TYPES
            priority = 0 if addresstype in self._ADDRESS_TYPES else (1 if addresstype in self._CITY_TYPES else (3 if is_broad else 2))
            display = str(item.get("display_name") or query)
            title = str(item.get("name") or display.split(",")[0]).strip()
            ranked.append(
                (
                    priority,
                    idx,
                    PlaceSuggestion(
                        id=f"nom:{item.get('place_id', idx)}",
                        title=title,
                        label=display,
                        lat=lat,
                        lng=lng,
                        place_type=addresstype,
                        is_broad_region=is_broad,
                        confidence="low" if is_broad else "high",
                    ),
                )
            )
        ranked.sort(key=lambda x: (x[0], x[1]))
        return [x[2] for x in ranked[:limit]]

    def autocomplete(
        self,
        query: str,
        limit: int = 6,
        bias_lat: float | None = None,
        bias_lng: float | None = None,
    ) -> list[PlaceSuggestion]:
        params: dict[str, Any] = {"q": query, "limit": max(limit, 10), "lang": "en"}
        if bias_lat is not None and bias_lng is not None:
            params["lat"] = bias_lat
            params["lon"] = bias_lng

        try:
            data = self._get_json(self.PHOTON_URL, params)
        except ProviderError:
            return self._nominatim_autocomplete(query=query, limit=limit)

        ranked: list[tuple[int, int, PlaceSuggestion]] = []
        for idx, feat in enumerate(data.get("features", [])):
            coords = (feat.get("geometry") or {}).get("coordinates") or []
            if len(coords) < 2:
                continue
            lng, lat = float(coords[0]), float(coords[1])
            props = feat.get("properties") or {}
            title, label = self._format_photon_label(props)
            place_type, is_broad, confidence, priority = self._classify_photon_type(props)
            osm_id = props.get("osm_id") or idx
            ranked.append(
                (
                    priority,
                    idx,
                    PlaceSuggestion(
                        id=f"osm:{osm_id}:{idx}",
                        title=title,
                        label=label,
                        lat=lat,
                        lng=lng,
                        place_type=place_type,
                        is_broad_region=is_broad,
                        confidence=confidence,
                    ),
                )
            )
        ranked.sort(key=lambda item: (item[0], item[1]))
        return [item[2] for item in ranked[:limit]]

    def geocode(
        self,
        query: str,
        bias_lat: float | None = None,
        bias_lng: float | None = None,
    ) -> PlaceLocation:
        suggestions = self.autocomplete(query=query, limit=6, bias_lat=bias_lat, bias_lng=bias_lng)
        if not suggestions:
            raise GeocodingNotFoundError(f"Could not find location for '{query}'.")
        top = suggestions[0]
        return PlaceLocation(
            label=top.label,
            lat=top.lat,
            lng=top.lng,
            place_type=top.place_type,
            is_broad_region=top.is_broad_region,
            confidence=top.confidence,
        )

    def _request_osrm(
        self,
        waypoints: list[tuple[float, float]],
        alternatives: bool = True,
    ) -> list[dict[str, Any]]:
        coord_str = ";".join(f"{lng:.6f},{lat:.6f}" for lat, lng in waypoints)
        params = {
            "alternatives": "true" if alternatives else "false",
            "overview": "full",
            "geometries": "geojson",
            "steps": "true",
        }
        last_exc: ProviderError | None = None
        for base_url in self.OSRM_URLS:
            try:
                data = self._get_json(f"{base_url}/{coord_str}", params)
                if data.get("code") == "Ok":
                    return list(data.get("routes", []))
            except ProviderError as exc:
                last_exc = exc
                continue
        if last_exc is not None:
            raise last_exc
        return []

    def _parse_osrm_route(self, route_obj: dict[str, Any], index: int) -> RawRoute | None:
        raw_coords = (route_obj.get("geometry") or {}).get("coordinates") or []
        if len(raw_coords) < 2:
            return None
        coords = [(float(pt[1]), float(pt[0])) for pt in raw_coords]
        distance_meters = int(round(float(route_obj.get("distance", 0))))
        raw_duration_seconds = int(round(float(route_obj.get("duration", 0))))

        # Compute cumulative distance in meters along the SAME decoded geometry
        geo_cum_miles = cumulative_distances_miles(coords)
        geo_total_meters = geo_cum_miles[-1] * METERS_PER_MILE
        scale = (distance_meters / geo_total_meters) if (distance_meters > 0 and geo_total_meters > 1e-6) else 1.0
        cum_dist_meters = [d * METERS_PER_MILE * scale for d in geo_cum_miles]

        spans: list[dict[str, Any]] = []
        legs = route_obj.get("legs") or []
        steps = [step for leg in legs for step in (leg.get("steps") or [])]
        capped_total_duration = 0.0

        if steps and len(coords) >= 2:
            cum_step_miles = 0.0
            for step in steps:
                step_dist_m = max(0.0, float(step.get("distance", 0)))
                raw_step_dur_s = max(0.0, float(step.get("duration", 0)))
                step_miles = step_dist_m / METERS_PER_MILE
                min_truck_dur_s = (step_miles / self._fallback_max_mph) * 3600.0
                capped_step_dur_s = max(raw_step_dur_s, min_truck_dur_s)

                spans.append(
                    {
                        "start_miles": cum_step_miles,
                        "end_miles": cum_step_miles + step_miles,
                        "duration": capped_step_dur_s,
                        "length": step_dist_m,
                    }
                )
                cum_step_miles += step_miles
                capped_total_duration += capped_step_dur_s

            duration_seconds = max(raw_duration_seconds, round(capped_total_duration))
        else:
            total_miles = distance_meters / METERS_PER_MILE
            min_total_dur = (total_miles / self._fallback_max_mph) * 3600.0
            duration_seconds = max(raw_duration_seconds, round(min_total_dur))

        return RawRoute(
            route_id=f"route-{index + 1}",
            name=f"Route {index + 1}",
            coords=coords,
            distance_meters=distance_meters,
            duration_seconds=duration_seconds,
            spans=spans,
        )

    def get_truck_routes(
        self,
        origin: tuple[float, float],
        destination: tuple[float, float],
        departure_time: datetime,
        gross_weight_lb: float,
    ) -> RouteFetchResult:
        _ = (departure_time, gross_weight_lb)
        direct_miles = haversine_miles(origin[0], origin[1], destination[0], destination[1])
        raw_candidates = self._request_osrm([origin, destination], alternatives=True)

        accepted: list[RawRoute] = []

        def _try_accept(candidate: dict[str, Any]) -> None:
            if len(accepted) >= 3:
                return
            parsed = self._parse_osrm_route(candidate, len(accepted))
            if parsed is None:
                return
            route_miles = parsed.distance_meters / METERS_PER_MILE
            if has_backtracking(parsed.coords, route_miles, direct_miles):
                return
            if any(is_near_duplicate_route(parsed.coords, existing.coords) for existing in accepted):
                return
            accepted.append(
                RawRoute(
                    route_id=f"route-{len(accepted) + 1}",
                    name=f"Route {len(accepted) + 1}",
                    coords=parsed.coords,
                    distance_meters=parsed.distance_meters,
                    duration_seconds=parsed.duration_seconds,
                    spans=parsed.spans,
                )
            )

        for cand in raw_candidates:
            _try_accept(cand)

        if len(accepted) < 3:
            for via_pt in compute_offset_via_points(origin, destination):
                if len(accepted) >= 3:
                    break
                try:
                    via_candidates = self._request_osrm([origin, via_pt, destination], alternatives=False)
                except ProviderError:
                    continue
                for cand in via_candidates:
                    _try_accept(cand)

        if not accepted:
            raise NoRouteFoundError(
                "No valid route could be found between the selected origin and destination."
            )

        fewer_reason = (
            f"Using OpenStreetMap (OSRM + Photon) car routing capped at {self._fallback_max_mph:.0f} mph "
            "because HERE_API_KEY is not configured; truck weight/bridge restrictions are not enforced."
        )
        if len(accepted) < 3:
            fewer_reason += (
                f" Only {len(accepted)} distinct non-backtracking route(s) exist between these locations."
            )

        return RouteFetchResult(
            routes=accepted,
            fewer_routes_reason=fewer_reason,
            routing_mode="osrm_car_fallback",
            duration_label="estimated, car routing",
        )


class OpenRouteServiceProvider:
    """OpenRouteService v2 (driving-hgv truck mode) + Pelias geocoding/autocomplete via HeiGIT API."""

    DIRECTIONS_URL = "https://api.heigit.org/openrouteservice/v2/directions/driving-hgv/geojson"
    AUTOCOMPLETE_URL = "https://api.heigit.org/pelias/v1/autocomplete"
    SEARCH_URL = "https://api.heigit.org/pelias/v1/search"

    def __init__(
        self,
        api_key: str,
        http_client: httpx.Client | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.api_key = api_key.strip()
        self._external_client = http_client
        self._timeout = timeout_seconds

    def _request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self.api_key:
            raise MissingApiKeyError("ORS_API_KEY is not configured.")
        headers = {"Authorization": self.api_key, "Content-Type": "application/json; charset=utf-8"}
        try:
            if self._external_client is not None:
                resp = self._external_client.request(
                    method, url, params=params, json=json_body, headers=headers, timeout=self._timeout
                )
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    resp = client.request(method, url, params=params, json=json_body, headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("OpenRouteService request timed out.") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"OpenRouteService network error: {exc}") from exc

        if resp.status_code == 429:
            raise ProviderRateLimitError("OpenRouteService rate limit exceeded. Please retry.")
        if resp.status_code in (401, 403):
            raise ProviderError("OpenRouteService API key was rejected. Verify ORS_API_KEY.")
        if resp.status_code >= 400:
            raise ProviderError(f"OpenRouteService returned HTTP {resp.status_code}.")
        return resp.json()

    def autocomplete(
        self,
        query: str,
        limit: int = 6,
        bias_lat: float | None = None,
        bias_lng: float | None = None,
    ) -> list[PlaceSuggestion]:
        params: dict[str, Any] = {"api_key": self.api_key, "text": query, "size": limit}
        if bias_lat is not None and bias_lng is not None:
            params["focus.point.lat"] = bias_lat
            params["focus.point.lon"] = bias_lng
        data = self._request("GET", self.AUTOCOMPLETE_URL, params=params)
        suggestions: list[PlaceSuggestion] = []
        for idx, feat in enumerate(data.get("features", [])):
            coords = (feat.get("geometry") or {}).get("coordinates") or []
            if len(coords) < 2:
                continue
            props = feat.get("properties") or {}
            layer = str(props.get("layer") or "place").lower()
            is_broad = layer in ("region", "macroregion", "country", "county", "dependency")
            label = str(props.get("label") or props.get("name") or query)
            title = str(props.get("name") or label)
            suggestions.append(
                PlaceSuggestion(
                    id=str(props.get("id") or f"ors:{idx}"),
                    title=title,
                    label=label,
                    lat=float(coords[1]),
                    lng=float(coords[0]),
                    place_type=layer,
                    is_broad_region=is_broad,
                    confidence="low" if is_broad else "high",
                )
            )
        return suggestions

    def geocode(
        self,
        query: str,
        bias_lat: float | None = None,
        bias_lng: float | None = None,
    ) -> PlaceLocation:
        params: dict[str, Any] = {"api_key": self.api_key, "text": query, "size": 5}
        if bias_lat is not None and bias_lng is not None:
            params["focus.point.lat"] = bias_lat
            params["focus.point.lon"] = bias_lng
        data = self._request("GET", self.SEARCH_URL, params=params)
        features = data.get("features", [])
        if not features:
            raise GeocodingNotFoundError(f"Could not find location for '{query}'.")
        preferred = sorted(
            features,
            key=lambda f: 1 if str((f.get("properties") or {}).get("layer") or "").lower() in ("region", "country") else 0,
        )
        top = preferred[0]
        coords = (top.get("geometry") or {}).get("coordinates") or []
        props = top.get("properties") or {}
        layer = str(props.get("layer") or "place").lower()
        is_broad = layer in ("region", "macroregion", "country", "county")
        return PlaceLocation(
            label=str(props.get("label") or props.get("name") or query),
            lat=float(coords[1]),
            lng=float(coords[0]),
            place_type=layer,
            is_broad_region=is_broad,
            confidence="low" if is_broad else "high",
        )

    @staticmethod
    def _parse_ors_feature(feat: dict[str, Any], index: int) -> RawRoute | None:
        raw_coords = (feat.get("geometry") or {}).get("coordinates") or []
        if len(raw_coords) < 2:
            return None
        coords = [(float(pt[1]), float(pt[0])) for pt in raw_coords]
        props = feat.get("properties") or {}
        summary = props.get("summary") or {}
        distance_meters = int(round(float(summary.get("distance", 0))))
        duration_seconds = int(round(float(summary.get("duration", 0))))
        segments = props.get("segments") or []
        steps = [s for seg in segments for s in (seg.get("steps") or [])]
        spans: list[dict[str, Any]] = []
        cum_miles = 0.0
        for step in steps:
            step_m = max(0.0, float(step.get("distance", 0)))
            step_mi = step_m / METERS_PER_MILE
            spans.append(
                {
                    "start_miles": cum_miles,
                    "end_miles": cum_miles + step_mi,
                    "duration": max(0.0, float(step.get("duration", 0))),
                    "length": step_m,
                }
            )
            cum_miles += step_mi
        return RawRoute(
            route_id=f"route-{index + 1}",
            name=f"Route {index + 1}",
            coords=coords,
            distance_meters=distance_meters,
            duration_seconds=duration_seconds,
            spans=spans,
        )

    def get_truck_routes(
        self,
        origin: tuple[float, float],
        destination: tuple[float, float],
        departure_time: datetime,
        gross_weight_lb: float,
    ) -> RouteFetchResult:
        _ = departure_time
        direct_miles = haversine_miles(origin[0], origin[1], destination[0], destination[1])
        weight_metric_tons = round(max(3.5, (gross_weight_lb * LB_TO_KG) / 1000.0), 2)
        base_body: dict[str, Any] = {
            "coordinates": [[origin[1], origin[0]], [destination[1], destination[0]]],
            "options": {"vehicle_type": "hgv", "weight": weight_metric_tons},
        }
        features: list[dict[str, Any]] = []
        try:
            alt_data = self._request(
                "POST",
                self.DIRECTIONS_URL,
                json_body={
                    **base_body,
                    "alternative_routes": {"target_count": 3, "weight_factor": 1.4, "share_factor": 0.6},
                },
            )
            features = list(alt_data.get("features", []))
        except ProviderError:
            # ORS alternative_routes only supports <=100km; fall back to single + offset via routes
            single_data = self._request("POST", self.DIRECTIONS_URL, json_body=base_body)
            features = list(single_data.get("features", []))

        accepted: list[RawRoute] = []

        def _try_accept(feat: dict[str, Any]) -> None:
            if len(accepted) >= 3:
                return
            parsed = self._parse_ors_feature(feat, len(accepted))
            if parsed is None:
                return
            route_miles = parsed.distance_meters / METERS_PER_MILE
            if has_backtracking(parsed.coords, route_miles, direct_miles):
                return
            if any(is_near_duplicate_route(parsed.coords, existing.coords) for existing in accepted):
                return
            accepted.append(
                RawRoute(
                    route_id=f"route-{len(accepted) + 1}",
                    name=f"Route {len(accepted) + 1}",
                    coords=parsed.coords,
                    distance_meters=parsed.distance_meters,
                    duration_seconds=parsed.duration_seconds,
                    spans=parsed.spans,
                )
            )

        for feat in features:
            _try_accept(feat)

        if len(accepted) < 3:
            for via_pt in compute_offset_via_points(origin, destination):
                if len(accepted) >= 3:
                    break
                try:
                    via_data = self._request(
                        "POST",
                        self.DIRECTIONS_URL,
                        json_body={
                            "coordinates": [
                                [origin[1], origin[0]],
                                [via_pt[1], via_pt[0]],
                                [destination[1], destination[0]],
                            ],
                            "options": {"vehicle_type": "hgv", "weight": weight_metric_tons},
                        },
                    )
                    for feat in via_data.get("features", []):
                        _try_accept(feat)
                except ProviderError:
                    continue

        if not accepted:
            raise NoRouteFoundError("No valid truck route could be found via OpenRouteService.")

        fewer_reason = None
        if len(accepted) < 3:
            fewer_reason = (
                f"Only {len(accepted)} distinct non-backtracking HGV route(s) exist between these locations."
            )
        return RouteFetchResult(
            routes=accepted,
            fewer_routes_reason=fewer_reason,
            routing_mode="here_truck",
            duration_label="truck routing (ORS HGV)",
        )
