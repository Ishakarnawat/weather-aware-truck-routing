import type {
  CorridorResponse,
  PlaceSuggestion,
  PlanRequestPayload,
  PlanResponse,
} from '../types/weatherRoute';

export const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, '') ||
  'http://localhost:8000';

export interface HealthResponse {
  status: string;
  service: string;
  here_configured: boolean;
  timestamp: string;
}

async function parseErrorMessage(res: Response, fallback: string): Promise<string> {
  try {
    const body = (await res.json()) as { error?: string; details?: Record<string, unknown> };
    if (body.error) {
      if (body.details) {
        const firstDetail = Object.values(body.details).flat()[0];
        if (typeof firstDetail === 'string') {
          return `${body.error} ${firstDetail}`;
        }
      }
      return body.error;
    }
  } catch {
    // ignore JSON parse failure
  }
  if (res.status === 429) return 'Provider rate limit reached. Please wait a few seconds and retry.';
  if (res.status === 503) return 'Routing service is not configured on the server.';
  if (res.status === 504) return 'Upstream routing or weather service timed out. Please try again.';
  return `${fallback} (HTTP ${res.status})`;
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const res = await fetch(`${API_BASE_URL}/api/health`, { signal });
  if (!res.ok) {
    throw new Error(`Health check failed (${res.status})`);
  }
  return res.json() as Promise<HealthResponse>;
}

export async function fetchAutocomplete(
  query: string,
  signal?: AbortSignal,
): Promise<PlaceSuggestion[]> {
  const res = await fetch(
    `${API_BASE_URL}/api/autocomplete?q=${encodeURIComponent(query)}`,
    { signal },
  );
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, 'Autocomplete failed'));
  }
  const data = (await res.json()) as { suggestions: PlaceSuggestion[] };
  return data.suggestions;
}

export async function planRoute(
  payload: PlanRequestPayload,
  signal?: AbortSignal,
): Promise<PlanResponse> {
  const res = await fetch(`${API_BASE_URL}/api/plan`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, 'Route planning failed'));
  }
  return res.json() as Promise<PlanResponse>;
}

export async function fetchCorridor(
  routes: { route_id: string; geometry: [number, number][] }[],
  departureTime: string,
  loadWeightLb: number,
  signal?: AbortSignal,
): Promise<CorridorResponse> {
  const res = await fetch(`${API_BASE_URL}/api/corridor`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      routes,
      departure_time: departureTime,
      load_weight_lb: loadWeightLb,
    }),
    signal,
  });
  if (!res.ok) {
    throw new Error(await parseErrorMessage(res, 'Corridor forecast failed'));
  }
  return res.json() as Promise<CorridorResponse>;
}
