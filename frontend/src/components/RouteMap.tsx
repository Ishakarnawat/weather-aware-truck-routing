import { useCallback, useEffect, useRef } from 'react';
import * as maplibregl from 'maplibre-gl';
import maplibreWorkerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import 'maplibre-gl/dist/maplibre-gl.css';
import { formatEtaUtc, RISK_LEVEL_ORDER, RISK_STYLES } from '../lib/riskColors';
import type { Checkpoint, CorridorResponse, RouteOption } from '../types/weatherRoute';

maplibregl.setWorkerUrl(maplibreWorkerUrl);

interface RouteMapProps {
  routes: RouteOption[];
  selectedRouteId: string | null;
  recommendedRouteId: string | null;
  onSelectRoute: (routeId: string) => void;
  corridorData: CorridorResponse | null;
  heatmapEnabled: boolean;
  heatmapHour: number;
}

const OPENFREEMAP_STYLE = 'https://tiles.openfreemap.org/styles/liberty';

function escapeHtml(text: string): string {
  return text
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function buildCheckpointPopupHtml(cp: Checkpoint): string {
  const wind = cp.weather.wind_mph !== null ? `${cp.weather.wind_mph} mph` : 'N/A';
  const gusts = cp.weather.wind_gusts_mph !== null ? ` (gusts ${cp.weather.wind_gusts_mph} mph)` : '';
  const rain = cp.weather.rain_in_hr !== null ? `${cp.weather.rain_in_hr.toFixed(2)} in/hr` : 'N/A';
  const snow = cp.weather.snow_in_hr !== null ? `${cp.weather.snow_in_hr.toFixed(2)} in/hr` : 'N/A';
  const color = RISK_STYLES[cp.risk_level]?.hex ?? '#64748B';

  return `
    <div style="font-family: Inter, system-ui, sans-serif; font-size: 12px; color: #102A43; max-width: 240px;">
      <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:4px;">
        <strong>Mile ${cp.mile_marker.toFixed(1)}</strong>
        <span style="background:${color}; color:#fff; padding:1px 7px; border-radius:999px; font-size:11px; font-weight:600;">
          ${escapeHtml(cp.risk_level)}
        </span>
      </div>
      <div style="color:#475569; margin-bottom:4px;">ETA: ${escapeHtml(formatEtaUtc(cp.eta_utc))}</div>
      <div>Wind: <strong>${escapeHtml(wind)}</strong>${escapeHtml(gusts)}</div>
      <div>Rain: <strong>${escapeHtml(rain)}</strong> · Snow: <strong>${escapeHtml(snow)}</strong></div>
      <div style="margin-top:4px; color:#334155; font-size:11px;">${escapeHtml(cp.risk_reason)}</div>
    </div>
  `;
}

export function RouteMap({
  routes,
  selectedRouteId,
  recommendedRouteId,
  onSelectRoute,
  corridorData,
  heatmapEnabled,
  heatmapHour,
}: RouteMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const loadedRef = useRef(false);

  const onSelectRef = useRef(onSelectRoute);
  const routesRef = useRef(routes);
  const selectedIdRef = useRef(selectedRouteId);
  const recommendedIdRef = useRef(recommendedRouteId);
  const corridorRef = useRef(corridorData);
  const heatmapEnabledRef = useRef(heatmapEnabled);
  const heatmapHourRef = useRef(heatmapHour);

  const syncRoutesAndCheckpoints = useCallback(() => {
    const map = mapRef.current;
    if (!map || !loadedRef.current) return;

    const currentRoutes = routesRef.current;
    const currentSelectedId = selectedIdRef.current;
    const currentRecId = recommendedIdRef.current;

    const routeFeatures = currentRoutes.map((r) => ({
      type: 'Feature' as const,
      properties: {
        route_id: r.route_id,
        selected: r.route_id === currentSelectedId ? 1 : 0,
        recommended: r.route_id === currentRecId ? 1 : 0,
        eligible: r.eligible ? 1 : 0,
      },
      geometry: {
        type: 'LineString' as const,
        coordinates: r.geometry,
      },
    }));

    const routeSource = map.getSource('routes-source') as maplibregl.GeoJSONSource | undefined;
    if (routeSource) {
      routeSource.setData({ type: 'FeatureCollection', features: routeFeatures });
    }

    const activeRoute =
      currentRoutes.find((r) => r.route_id === currentSelectedId) ?? currentRoutes[0] ?? null;

    const cpFeatures = (activeRoute?.checkpoints ?? []).map((cp) => ({
      type: 'Feature' as const,
      properties: {
        index: cp.index,
        risk_level: cp.risk_level,
        color: RISK_STYLES[cp.risk_level]?.hex ?? '#64748B',
        popup_html: buildCheckpointPopupHtml(cp),
      },
      geometry: {
        type: 'Point' as const,
        coordinates: [cp.lng, cp.lat],
      },
    }));

    const cpSource = map.getSource('checkpoints-source') as maplibregl.GeoJSONSource | undefined;
    if (cpSource) {
      cpSource.setData({ type: 'FeatureCollection', features: cpFeatures });
    }

    const coordsToFit = activeRoute
      ? activeRoute.geometry
      : currentRoutes.flatMap((r) => r.geometry);

    if (coordsToFit.length >= 2) {
      const bounds = new maplibregl.LngLatBounds();
      for (const pt of coordsToFit) {
        bounds.extend(pt);
      }
      map.fitBounds(bounds, { padding: 48, duration: 500, maxZoom: 11 });
    }
  }, []);

  const syncCorridorHeatmap = useCallback(() => {
    const map = mapRef.current;
    if (!map || !loadedRef.current) return;

    const layer = map.getLayer('corridor-heatmap-layer');
    if (layer) {
      map.setLayoutProperty(
        'corridor-heatmap-layer',
        'visibility',
        heatmapEnabledRef.current ? 'visible' : 'none',
      );
    }

    const source = map.getSource('corridor-heatmap-source') as maplibregl.GeoJSONSource | undefined;
    if (!source) return;

    const data = corridorRef.current;
    const hour = heatmapHourRef.current;
    if (!data || !data.points.length) {
      source.setData({ type: 'FeatureCollection', features: [] });
      return;
    }

    const features = data.points.map((pt) => {
      const level = pt.risks[hour] ?? 'Unavailable';
      return {
        type: 'Feature' as const,
        properties: {
          risk_level: level,
          color: RISK_STYLES[level]?.hex ?? '#64748B',
        },
        geometry: {
          type: 'Point' as const,
          coordinates: [pt.lng, pt.lat],
        },
      };
    });

    source.setData({ type: 'FeatureCollection', features });
  }, []);

  useEffect(() => {
    onSelectRef.current = onSelectRoute;
  }, [onSelectRoute]);

  useEffect(() => {
    routesRef.current = routes;
    selectedIdRef.current = selectedRouteId;
    recommendedIdRef.current = recommendedRouteId;
    syncRoutesAndCheckpoints();
  }, [routes, selectedRouteId, recommendedRouteId, syncRoutesAndCheckpoints]);

  useEffect(() => {
    corridorRef.current = corridorData;
    heatmapEnabledRef.current = heatmapEnabled;
    heatmapHourRef.current = heatmapHour;
    syncCorridorHeatmap();
  }, [corridorData, heatmapEnabled, heatmapHour, syncCorridorHeatmap]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: OPENFREEMAP_STYLE,
      center: [-95.7, 39.8],
      zoom: 3.8,
      attributionControl: false,
    });

    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');
    map.addControl(
      new maplibregl.AttributionControl({
        compact: true,
        customAttribution: 'Map tiles by OpenFreeMap · © OpenStreetMap contributors',
      }),
      'bottom-right',
    );

    const popup = new maplibregl.Popup({ closeButton: true, closeOnClick: true, offset: 10 });

    map.on('load', () => {
      loadedRef.current = true;

      map.addSource('corridor-heatmap-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'corridor-heatmap-layer',
        type: 'circle',
        source: 'corridor-heatmap-source',
        layout: {
          visibility: heatmapEnabledRef.current ? 'visible' : 'none',
        },
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 3, 18, 6, 30, 9, 44],
          'circle-blur': 0.85,
          'circle-color': ['get', 'color'],
          'circle-opacity': ['case', ['==', ['get', 'risk_level'], 'Low'], 0.22, 0.45],
        },
      });

      map.addSource('routes-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'routes-casing',
        type: 'line',
        source: 'routes-source',
        layout: { 'line-join': 'round', 'line-cap': 'round' },
        paint: {
          'line-color': '#FFFFFF',
          'line-width': ['case', ['==', ['get', 'selected'], 1], 8, 5],
          'line-opacity': ['case', ['==', ['get', 'selected'], 1], 0.95, 0.65],
        },
      });

      map.addLayer({
        id: 'routes-line',
        type: 'line',
        source: 'routes-source',
        layout: { 'line-join': 'round', 'line-cap': 'round' },
        paint: {
          'line-color': [
            'case',
            ['==', ['get', 'selected'], 1],
            '#087F8C',
            ['==', ['get', 'recommended'], 1],
            '#102A43',
            ['==', ['get', 'eligible'], 0],
            '#9F1239',
            '#64748B',
          ],
          'line-width': ['case', ['==', ['get', 'selected'], 1], 5, 3],
          'line-opacity': ['case', ['==', ['get', 'selected'], 1], 0.95, 0.65],
        },
      });

      map.addSource('checkpoints-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'checkpoints-circle',
        type: 'circle',
        source: 'checkpoints-source',
        paint: {
          'circle-radius': 6.5,
          'circle-color': ['get', 'color'],
          'circle-stroke-color': '#FFFFFF',
          'circle-stroke-width': 2,
        },
      });

      map.on('click', 'routes-line', (e: maplibregl.MapLayerMouseEvent) => {
        const feature = e.features?.[0];
        const routeId = feature?.properties?.route_id as string | undefined;
        if (routeId) {
          onSelectRef.current(routeId);
        }
      });

      map.on('click', 'checkpoints-circle', (e: maplibregl.MapLayerMouseEvent) => {
        const feature = e.features?.[0];
        if (!feature || feature.geometry.type !== 'Point') return;
        const coords = feature.geometry.coordinates as [number, number];
        const html = feature.properties?.popup_html as string | undefined;
        if (html) {
          popup.setLngLat(coords).setHTML(html).addTo(map);
        }
      });

      map.on('mouseenter', 'routes-line', () => {
        map.getCanvas().style.cursor = 'pointer';
      });
      map.on('mouseleave', 'routes-line', () => {
        map.getCanvas().style.cursor = '';
      });
      map.on('mouseenter', 'checkpoints-circle', () => {
        map.getCanvas().style.cursor = 'pointer';
      });
      map.on('mouseleave', 'checkpoints-circle', () => {
        map.getCanvas().style.cursor = '';
      });

      syncRoutesAndCheckpoints();
      syncCorridorHeatmap();
    });

    mapRef.current = map;

    return () => {
      loadedRef.current = false;
      map.remove();
      mapRef.current = null;
    };
  }, [syncRoutesAndCheckpoints, syncCorridorHeatmap]);

  return (
    <div className="bg-white rounded-xl shadow-sm border border-slate-200/80 overflow-hidden flex flex-col">
      <div ref={containerRef} className="w-full h-[380px] sm:h-[460px] lg:h-[520px] relative" />
      <div className="px-4 py-2.5 bg-[#F5F8FC] border-t border-slate-200/80 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <span className="font-semibold text-[#102A43]">Risk Legend:</span>
          {RISK_LEVEL_ORDER.map((lvl) => (
            <span key={lvl} className="inline-flex items-center gap-1.5 text-slate-700">
              <span
                className="w-2.5 h-2.5 rounded-full inline-block"
                style={{ backgroundColor: RISK_STYLES[lvl].hex }}
              />
              <span>{lvl}</span>
            </span>
          ))}
        </div>
        <span className="text-[11px] text-slate-500">
          Click a route line or checkpoint marker for details
        </span>
      </div>
    </div>
  );
}
