export type RiskLevel =
  | 'Low'
  | 'Moderate'
  | 'High'
  | 'Severe'
  | 'No Travel'
  | 'Unavailable';

export interface PlaceSuggestion {
  id: string;
  title: string;
  label: string;
  lat: number;
  lng: number;
  place_type?: string;
  is_broad_region?: boolean;
  confidence?: string;
}

export interface ResolvedPlace {
  label: string;
  lat: number;
  lng: number;
  place_type?: string;
  is_broad_region?: boolean;
  confidence?: string;
}

export interface CheckpointWeather {
  wind_mph: number | null;
  wind_gusts_mph: number | null;
  rain_in_hr: number | null;
  snow_in_hr: number | null;
  forecast_hour_utc: string | null;
}

export interface Checkpoint {
  index: number;
  lat: number;
  lng: number;
  mile_marker: number;
  eta_utc: string;
  eta_local_iso?: string;
  timezone_name?: string;
  timezone_abbr?: string;
  elapsed_seconds: number;
  eta_source: 'spans' | 'interpolated';
  implied_speed_mph?: number | null;
  eta_plausible?: boolean;
  eta_warning?: string | null;
  weather: CheckpointWeather;
  risk_level: RiskLevel;
  risk_reason: string;
  load_escalated: boolean;
}

export interface RouteOption {
  route_id: string;
  name: string;
  distance_miles: number;
  duration_seconds: number;
  eta_utc: string;
  eta_local_iso?: string;
  timezone_abbr?: string;
  geometry: [number, number][]; // [lng, lat]
  miles_by_risk: Record<RiskLevel, number>;
  average_risk: number | null;
  incomplete_forecast: boolean;
  eligible: boolean;
  ineligibility_reasons: string[];
  rank: number | null;
  checkpoints: Checkpoint[];
}

export interface RecommendationSummary {
  recommended_route_id: string | null;
  has_safe_route: boolean;
  headline: string;
  explanation: string;
}

export interface PlanResponse {
  origin: ResolvedPlace;
  destination: ResolvedPlace;
  departure_time: string;
  departure_local_iso?: string;
  origin_timezone?: string;
  origin_timezone_abbr?: string;
  load_weight_lb: number;
  empty_truck_weight_lb: number;
  gross_weight_lb: number;
  sampling_interval_miles: number;
  rest_breaks_modeled: boolean;
  routing_mode?: 'here_truck' | 'osrm_car_fallback';
  duration_label?: string;
  fixture_mode?: string | null;
  fewer_routes_reason: string | null;
  recommendation: RecommendationSummary;
  routes: RouteOption[];
}

export interface PlanRequestPayload {
  origin: string;
  destination: string;
  origin_lat?: number;
  origin_lng?: number;
  destination_lat?: number;
  destination_lng?: number;
  departure_time: string;
  departure_is_origin_local?: boolean;
  load_weight_lb: number;
  sampling_interval_miles: 10 | 25 | 50;
}

export interface CorridorPoint {
  lat: number;
  lng: number;
  risks: RiskLevel[];
}

export interface CorridorResponse {
  departure_time: string;
  base_hour_utc: string;
  hours_count: number;
  points_count: number;
  points: CorridorPoint[];
}
