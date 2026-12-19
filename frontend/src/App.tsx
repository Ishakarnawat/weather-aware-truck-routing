import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Compass,
  FlaskConical,
  Info,
  ShieldAlert,
  Truck,
  X,
} from 'lucide-react';
import { CheckpointTable } from './components/CheckpointTable';
import { ComparisonTable } from './components/ComparisonTable';
import { CorridorHeatmapControls } from './components/CorridorHeatmapControls';
import { RouteCard } from './components/RouteCard';
import { RouteForm } from './components/RouteForm';
import { RouteMap } from './components/RouteMap';
import { fetchCorridor, fetchHealth, planRoute, type HealthResponse } from './lib/api';
import { formatDuration, formatLocalWallIso, getRouteLineColor } from './lib/riskColors';
import type { CorridorResponse, PlanRequestPayload, PlanResponse } from './types/weatherRoute';

type HealthState =
  | { status: 'loading'; slow: boolean }
  | { status: 'ready'; data: HealthResponse }
  | { status: 'error'; message: string };

export function App() {
  const [health, setHealth] = useState<HealthState>({ status: 'loading', slow: false });
  const [loadingPlan, setLoadingPlan] = useState(false);
  const [planError, setPlanError] = useState<string | null>(null);
  const [planData, setPlanData] = useState<PlanResponse | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string | null>(null);
  const [hoveredRouteId, setHoveredRouteId] = useState<string | null>(null);
  const [focusedCheckpointIndex, setFocusedCheckpointIndex] = useState<number | null>(null);

  const [corridorData, setCorridorData] = useState<CorridorResponse | null>(null);
  const [loadingCorridor, setLoadingCorridor] = useState(false);
  const [corridorError, setCorridorError] = useState<string | null>(null);
  const [heatmapEnabled, setHeatmapEnabled] = useState(true);
  const [heatmapHour, setHeatmapHour] = useState(0);
  const [heatmapPlaying, setHeatmapPlaying] = useState(false);
  const [bannerDismissed, setBannerDismissed] = useState(false);
  const [mobileSheetExpanded, setMobileSheetExpanded] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    const slowTimer = window.setTimeout(() => {
      setHealth((prev) => (prev.status === 'loading' ? { status: 'loading', slow: true } : prev));
    }, 1500);

    fetchHealth(controller.signal)
      .then((data) => {
        window.clearTimeout(slowTimer);
        setHealth({ status: 'ready', data });
      })
      .catch((err: unknown) => {
        window.clearTimeout(slowTimer);
        if (controller.signal.aborted) return;
        const message = err instanceof Error ? err.message : 'Unable to reach API';
        setHealth({ status: 'error', message });
      });

    return () => {
      window.clearTimeout(slowTimer);
      controller.abort();
    };
  }, []);

  useEffect(() => {
    if (!heatmapPlaying) return;
    const timer = window.setInterval(() => {
      setHeatmapHour((prev) => (prev >= 48 ? 0 : prev + 1));
    }, 650);
    return () => window.clearInterval(timer);
  }, [heatmapPlaying]);

  const handleSelectRoute = useCallback((routeId: string) => {
    setSelectedRouteId(routeId);
    setFocusedCheckpointIndex(null);
  }, []);

  const handleSelectCheckpoint = useCallback((idx: number) => {
    setFocusedCheckpointIndex(idx);
  }, []);

  const handlePlanSubmit = useCallback(async (payload: PlanRequestPayload) => {
    if (loadingPlan) return;
    setLoadingPlan(true);
    setPlanError(null);
    setHeatmapPlaying(false);
    setHeatmapHour(0);
    setCorridorData(null);
    setCorridorError(null);
    setFocusedCheckpointIndex(null);

    try {
      const result = await planRoute(payload);
      setPlanData(result);
      setSelectedRouteId(
        result.recommendation.recommended_route_id ?? result.routes[0]?.route_id ?? null,
      );

      setLoadingCorridor(true);
      fetchCorridor(
        result.routes.map((r) => ({ route_id: r.route_id, geometry: r.geometry })),
        result.departure_time,
        result.load_weight_lb,
      )
        .then((corridor) => setCorridorData(corridor))
        .catch((err: unknown) => {
          const msg = err instanceof Error ? err.message : 'Corridor forecast unavailable.';
          setCorridorError(msg);
        })
        .finally(() => setLoadingCorridor(false));
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Failed to plan route.';
      setPlanError(message);
    } finally {
      setLoadingPlan(false);
    }
  }, [loadingPlan]);

  const selectedRoute =
    planData?.routes.find((r) => r.route_id === selectedRouteId) ?? planData?.routes[0] ?? null;
  const recommendedRoute =
    planData?.routes.find((r) => r.route_id === planData.recommendation.recommended_route_id) ??
    null;

  return (
    <div className="min-h-screen bg-[#F5F8FC] text-[#102A43] flex flex-col">
      <header className="bg-[#102A43] text-white px-4 sm:px-6 py-3 shadow-sm flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="bg-[#087F8C] p-1.5 rounded-lg">
            <Truck className="w-5 h-5 text-white" />
          </div>
          <div>
            <h1 className="text-base sm:text-lg font-semibold tracking-tight leading-tight">
              WeatherRoute
            </h1>
            <p className="text-[11px] sm:text-xs text-slate-300">
              Weather- &amp; Load-Aware Truck Route Planner
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs shrink-0">
          {planData?.fixture_mode && (
            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-amber-500/20 text-amber-200 border border-amber-400/40 font-semibold">
              <FlaskConical className="w-3.5 h-3.5" />
              FIXTURE DATA ({planData.fixture_mode})
            </span>
          )}
          {health.status === 'loading' && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-700/80 text-slate-200">
              <Activity className="w-3.5 h-3.5 animate-pulse" />
              {health.slow ? 'Waking the server...' : 'Checking API...'}
            </span>
          )}
          {health.status === 'ready' && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-900/60 text-emerald-200 border border-emerald-500/30">
              <span className="w-2 h-2 rounded-full bg-emerald-400" />
              API Online
            </span>
          )}
          {health.status === 'error' && (
            <span
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-rose-900/60 text-rose-200 border border-rose-500/30"
              title={health.message}
            >
              <span className="w-2 h-2 rounded-full bg-rose-400" />
              API Offline
            </span>
          )}
        </div>
      </header>

      <main className="flex-1 max-w-[1600px] w-full mx-auto p-3 sm:p-5 space-y-5">
        <div className="grid grid-cols-1 lg:grid-cols-[380px_1fr] gap-5 items-start">
          {/* Left Side Panel (scrolls while map stays sticky on desktop) */}
          <aside className="space-y-4 order-2 lg:order-1">
            <div className="lg:hidden flex items-center justify-between bg-white rounded-xl px-4 py-2.5 border border-slate-200 shadow-xs">
              <span className="text-xs font-semibold text-[#102A43]">
                {planData ? 'Route Planner & Options' : 'Trip Parameters'}
              </span>
              <button
                type="button"
                onClick={() => setMobileSheetExpanded((v) => !v)}
                className="inline-flex items-center gap-1 text-xs font-medium text-[#087F8C]"
              >
                {mobileSheetExpanded ? (
                  <>
                    Collapse <ChevronDown className="w-4 h-4" />
                  </>
                ) : (
                  <>
                    Expand <ChevronUp className="w-4 h-4" />
                  </>
                )}
              </button>
            </div>

            <div className={`${mobileSheetExpanded ? 'block' : 'hidden lg:block'} space-y-4`}>
              <RouteForm
                loading={loadingPlan}
                onSubmit={handlePlanSubmit}
                resolvedOrigin={planData?.origin ?? null}
                resolvedDestination={planData?.destination ?? null}
              />

              {planError && (
                <div className="bg-rose-50 border border-rose-200 text-rose-800 rounded-xl p-3.5 text-xs flex items-start gap-2.5 shadow-xs">
                  <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
                  <div>
                    <div className="font-semibold mb-0.5">Unable to Plan Route</div>
                    <p>{planError}</p>
                  </div>
                </div>
              )}

              {loadingPlan && (
                <div className="space-y-3 animate-pulse">
                  <div className="bg-white rounded-xl p-4 border border-slate-200 space-y-2">
                    <div className="h-4 bg-slate-200 rounded w-1/2" />
                    <div className="h-3 bg-slate-100 rounded w-full" />
                    <div className="h-3 bg-slate-100 rounded w-5/6" />
                  </div>
                  {[1, 2, 3].map((n) => (
                    <div key={n} className="bg-white rounded-xl p-3.5 border border-slate-200 space-y-2">
                      <div className="h-4 bg-slate-200 rounded w-1/3" />
                      <div className="grid grid-cols-3 gap-2">
                        <div className="h-6 bg-slate-100 rounded" />
                        <div className="h-6 bg-slate-100 rounded" />
                        <div className="h-6 bg-slate-100 rounded" />
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {planData && !loadingPlan && (
                <>
                  <div
                    className={`rounded-xl p-4 border shadow-xs ${
                      planData.recommendation.has_safe_route
                        ? 'bg-emerald-50/80 border-emerald-200 text-emerald-950'
                        : 'bg-rose-50 border-rose-300 text-rose-950'
                    }`}
                  >
                    <div className="flex items-center gap-2 font-semibold text-sm mb-1.5">
                      {planData.recommendation.has_safe_route ? (
                        <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0" />
                      ) : (
                        <ShieldAlert className="w-4 h-4 text-rose-700 shrink-0" />
                      )}
                      <span>
                        {planData.recommendation.has_safe_route
                          ? planData.recommendation.headline
                          : 'No safe route available — consider delaying departure'}
                      </span>
                    </div>

                    {recommendedRoute && (
                      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 bg-white/75 rounded-lg p-2.5 my-2 text-[11px] border border-emerald-200/70">
                        <div>
                          <span className="text-slate-500 block">Distance</span>
                          <span className="font-semibold text-[#102A43]">
                            {recommendedRoute.distance_miles.toFixed(1)} mi
                          </span>
                        </div>
                        <div>
                          <span className="text-slate-500 block">Duration</span>
                          <span className="font-semibold text-[#102A43]">
                            {formatDuration(recommendedRoute.duration_seconds)}
                          </span>
                        </div>
                        <div>
                          <span className="text-slate-500 block">Local ETA</span>
                          <span className="font-semibold text-[#102A43]">
                            {formatLocalWallIso(
                              recommendedRoute.eta_local_iso,
                              recommendedRoute.timezone_abbr,
                              recommendedRoute.eta_utc,
                            )}
                          </span>
                        </div>
                        <div>
                          <span className="text-slate-500 block">Severe Miles</span>
                          <span className="font-semibold text-[#102A43]">
                            {(recommendedRoute.miles_by_risk.Severe ?? 0).toFixed(1)} mi
                          </span>
                        </div>
                        <div>
                          <span className="text-slate-500 block">High Miles</span>
                          <span className="font-semibold text-[#102A43]">
                            {(recommendedRoute.miles_by_risk.High ?? 0).toFixed(1)} mi
                          </span>
                        </div>
                        <div>
                          <span className="text-slate-500 block">Avg Risk</span>
                          <span className="font-semibold text-[#102A43]">
                            {recommendedRoute.average_risk !== null
                              ? recommendedRoute.average_risk.toFixed(2)
                              : '—'}
                          </span>
                        </div>
                      </div>
                    )}

                    <p className="text-xs leading-relaxed opacity-90">
                      {planData.recommendation.explanation}
                    </p>
                  </div>

                  {planData.fewer_routes_reason && !bannerDismissed && (
                    <div className="bg-amber-50 border border-amber-200 text-amber-900 rounded-xl px-3 py-2 text-xs flex items-start justify-between gap-2">
                      <div className="flex items-start gap-2">
                        <Info className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
                        <span>{planData.fewer_routes_reason}</span>
                      </div>
                      <button
                        type="button"
                        aria-label="Dismiss notice"
                        onClick={() => setBannerDismissed(true)}
                        className="text-amber-700 hover:text-amber-950 shrink-0 cursor-pointer"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  )}

                  <div className="space-y-2.5">
                    <div className="flex items-center justify-between px-1">
                      <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                        Route Options ({planData.routes.length})
                      </h2>
                      <span className="text-[11px] text-slate-500">
                        {planData.duration_label ?? 'truck routing'} · Gross:{' '}
                        {planData.gross_weight_lb.toLocaleString()} lb
                      </span>
                    </div>
                    {planData.routes.map((route, idx) => (
                      <RouteCard
                        key={route.route_id}
                        route={route}
                        routeColor={getRouteLineColor(idx)}
                        isSelected={route.route_id === selectedRoute?.route_id}
                        isRecommended={route.route_id === planData.recommendation.recommended_route_id}
                        onSelect={() => handleSelectRoute(route.route_id)}
                        onHover={(hovered) => setHoveredRouteId(hovered ? route.route_id : null)}
                      />
                    ))}
                  </div>
                </>
              )}
            </div>
          </aside>

          {/* Sticky Map + Heatmap Controls */}
          <section className="lg:sticky lg:top-4 space-y-3 min-w-0 order-1 lg:order-2">
            <RouteMap
              routes={planData?.routes ?? []}
              selectedRouteId={selectedRoute?.route_id ?? null}
              recommendedRouteId={planData?.recommendation.recommended_route_id ?? null}
              hoveredRouteId={hoveredRouteId}
              focusedCheckpointIndex={focusedCheckpointIndex}
              onSelectRoute={handleSelectRoute}
              onSelectCheckpoint={handleSelectCheckpoint}
              corridorData={corridorData}
              heatmapEnabled={heatmapEnabled}
              heatmapHour={heatmapHour}
            />

            {planData && (
              <CorridorHeatmapControls
                baseHourUtc={corridorData?.base_hour_utc ?? null}
                loading={loadingCorridor}
                error={corridorError}
                enabled={heatmapEnabled}
                hour={heatmapHour}
                playing={heatmapPlaying}
                onToggleEnabled={() => setHeatmapEnabled((v) => !v)}
                onChangeHour={(h) => {
                  setHeatmapPlaying(false);
                  setHeatmapHour(h);
                }}
                onTogglePlay={() => setHeatmapPlaying((p) => !p)}
              />
            )}

            {!planData && !loadingPlan && (
              <div className="bg-white rounded-xl shadow-sm border border-slate-200/80 p-6 text-center space-y-2">
                <div className="mx-auto w-10 h-10 rounded-full bg-[#087F8C]/10 text-[#087F8C] flex items-center justify-center">
                  <Compass className="w-5 h-5" />
                </div>
                <h2 className="text-sm font-semibold text-[#102A43]">
                  Enter Origin, Destination, and Load Weight
                </h2>
                <p className="text-xs text-slate-500 max-w-md mx-auto">
                  WeatherRoute evaluates up to 3 commercial truck routes, samples hourly weather at
                  every checkpoint ETA, and recommends the safest option for your load.
                </p>
              </div>
            )}
          </section>
        </div>

        {/* Full-width Tables Below (never overlap sticky map) */}
        {planData && (
          <section className="space-y-4">
            <ComparisonTable
              routes={planData.routes}
              selectedRouteId={selectedRoute?.route_id ?? null}
              recommendedRouteId={planData.recommendation.recommended_route_id}
              onSelectRoute={handleSelectRoute}
            />

            {selectedRoute && (
              <CheckpointTable
                route={selectedRoute}
                focusedCheckpointIndex={focusedCheckpointIndex}
                onSelectCheckpoint={handleSelectCheckpoint}
              />
            )}
          </section>
        )}
      </main>
    </div>
  );
}

export default App;
