import { memo, useCallback, useEffect, useRef } from 'react';
import * as maplibregl from 'maplibre-gl';
import maplibreWorkerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import 'maplibre-gl/dist/maplibre-gl.css';
import {
  formatLocalWallIso,
  getRouteLineColor,
  RISK_LEVEL_ORDER,
  RISK_STYLES,
} from '../lib/riskColors';
import type { Checkpoint, CorridorResponse, RouteOption } from '../types/weatherRoute';

maplibregl.setWorkerUrl(maplibreWorkerUrl);

interface RouteMapProps {
  routes: RouteOption[];
  selectedRouteId: string | null;
  recommendedRouteId: string | null;
  hoveredRouteId: string | null;
  focusedCheckpointIndex: number | null;
  onSelectRoute: (routeId: string) => void;
  onSelectCheckpoint: (index: number) => void;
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
  const etaStr = formatLocalWallIso(cp.eta_local_iso, cp.timezone_abbr, cp.eta_utc);

  return `
    <div style="font-family: Inter, system-ui, sans-serif; font-size: 12px; color: #102A43; max-width: 245px;">
      <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:4px;">
        <strong>Mile ${cp.mile_marker.toFixed(1)}</strong>
        <span style="background:${color}; color:#fff; padding:1px 7px; border-radius:999px; font-size:11px; font-weight:600;">
          ${escapeHtml(cp.risk_level)}
        </span>
      </div>
      <div style="color:#475569; margin-bottom:4px;">ETA: ${escapeHtml(etaStr)}</div>
      <div>Wind: <strong>${escapeHtml(wind)}</strong>${escapeHtml(gusts)}</div>
      <div>Rain: <strong>${escapeHtml(rain)}</strong> · Snow: <strong>${escapeHtml(snow)}</strong></div>
      ${
        cp.risk_level !== 'Low'
          ? `<div style="margin-top:4px; color:#334155; font-size:11px;">${escapeHtml(cp.risk_reason)}</div>`
          : ''
      }
    </div>
  `;
}

export const RouteMap = memo(function RouteMap({
  routes,
  selectedRouteId,
  recommendedRouteId,
  hoveredRouteId,
  focusedCheckpointIndex,
  onSelectRoute,
  onSelectCheckpoint,
  corridorData,
  heatmapEnabled,
  heatmapHour,
}: RouteMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const popupRef = useRef<maplibregl.Popup | null>(null);
  const labelMarkersRef = useRef<maplibregl.Marker[]>([]);
  const loadedRef = useRef(false);
  const lastFittedRouteKeyRef = useRef<string>('');

  const onSelectRouteRef = useRef(onSelectRoute);
  const onSelectCpRef = useRef(onSelectCheckpoint);
  const routesRef = useRef(routes);
  const selectedIdRef = useRef(selectedRouteId);
  const recommendedIdRef = useRef(recommendedRouteId);
  const hoveredIdRef = useRef(hoveredRouteId);
  const corridorRef = useRef(corridorData);
  const heatmapEnabledRef = useRef(heatmapEnabled);
  const heatmapHourRef = useRef(heatmapHour);

  const syncRouteLabels = useCallback(() => {
    const map = mapRef.current;
    if (!map || !loadedRef.current) return;

    for (const m of labelMarkersRef.current) {
      m.remove();
    }
    labelMarkersRef.current = [];

    const currentRoutes = routesRef.current;
    const currentSelectedId = selectedIdRef.current;
    const currentRecId = recommendedIdRef.current;

    const labelFractions = [0.22, 0.50, 0.78];
    currentRoutes.forEach((route, idx) => {
      if (route.geometry.length < 2) return;
      const frac = labelFractions[idx % labelFractions.length];
      const ptIdx = Math.min(route.geometry.length - 1, Math.floor(route.geometry.length * frac));
      const [lng, lat] = route.geometry[ptIdx];
      const color = getRouteLineColor(idx);
      const isSelected = route.route_id === currentSelectedId;
      const isRec = route.route_id === currentRecId;

      const el = document.createElement('button');
      el.type = 'button';
      el.textContent = isRec ? `${route.name} ★` : route.name;
      el.style.cssText = `
        background: ${isSelected ? color : '#FFFFFF'};
        color: ${isSelected ? '#FFFFFF' : '#102A43'};
        border: 2px solid ${color};
        border-radius: 999px;
        padding: 1px 7px;
        font-size: 11px;
        font-weight: 700;
        box-shadow: 0 1px 4px rgba(16,42,67,0.22);
        cursor: pointer;
        white-space: nowrap;
      `;
      el.addEventListener('click', (ev) => {
        ev.stopPropagation();
        onSelectRouteRef.current(route.route_id);
      });

      const marker = new maplibregl.Marker({ element: el, anchor: 'center' })
        .setLngLat([lng, lat])
        .addTo(map);
      labelMarkersRef.current.push(marker);
    });
  }, []);

  const syncRoutesAndCheckpoints = useCallback(() => {
    const map = mapRef.current;
    if (!map || !loadedRef.current) return;

    const currentRoutes = routesRef.current;
    const currentSelectedId = selectedIdRef.current;
    const currentRecId = recommendedIdRef.current;
    const currentHoveredId = hoveredIdRef.current;

    const offsets = [0, 3.5, -3.5];
    const routeFeatures = currentRoutes.map((r, idx) => ({
      type: 'Feature' as const,
      properties: {
        route_id: r.route_id,
        color: getRouteLineColor(idx),
        line_offset: r.route_id === currentSelectedId ? 0 : offsets[idx % offsets.length],
        selected: r.route_id === currentSelectedId ? 1 : 0,
        recommended: r.route_id === currentRecId ? 1 : 0,
        hovered: r.route_id === currentHoveredId ? 1 : 0,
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

    syncRouteLabels();

    // Only fitBounds when the selected route or route list changes (not on hover!)
    const fitKey = `${activeRoute?.route_id ?? ''}:${currentRoutes.length}:${activeRoute?.geometry.length ?? 0}`;
    if (fitKey !== lastFittedRouteKeyRef.current) {
      lastFittedRouteKeyRef.current = fitKey;
      const coordsToFit = activeRoute
        ? activeRoute.geometry
        : currentRoutes.flatMap((r) => r.geometry);

      if (coordsToFit.length >= 2) {
        const bounds = new maplibregl.LngLatBounds();
        for (const pt of coordsToFit) {
          bounds.extend(pt);
        }
        map.fitBounds(bounds, { padding: 52, duration: 450, maxZoom: 11 });
      }
    }
  }, [syncRouteLabels]);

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
    onSelectRouteRef.current = onSelectRoute;
    onSelectCpRef.current = onSelectCheckpoint;
  }, [onSelectRoute, onSelectCheckpoint]);

  useEffect(() => {
    routesRef.current = routes;
    selectedIdRef.current = selectedRouteId;
    recommendedIdRef.current = recommendedRouteId;
    hoveredIdRef.current = hoveredRouteId;
    syncRoutesAndCheckpoints();
  }, [routes, selectedRouteId, recommendedRouteId, hoveredRouteId, syncRoutesAndCheckpoints]);

  useEffect(() => {
    corridorRef.current = corridorData;
    heatmapEnabledRef.current = heatmapEnabled;
    heatmapHourRef.current = heatmapHour;
    syncCorridorHeatmap();
  }, [corridorData, heatmapEnabled, heatmapHour, syncCorridorHeatmap]);

  useEffect(() => {
    const map = mapRef.current;
    const popup = popupRef.current;
    if (!map || !popup || !loadedRef.current || focusedCheckpointIndex === null) return;

    const activeRoute =
      routesRef.current.find((r) => r.route_id === selectedIdRef.current) ?? routesRef.current[0];
    const cp = activeRoute?.checkpoints.find((c) => c.index === focusedCheckpointIndex);
    if (!cp) return;

    map.flyTo({ center: [cp.lng, cp.lat], zoom: Math.max(map.getZoom(), 7.5), duration: 450 });
    popup.setLngLat([cp.lng, cp.lat]).setHTML(buildCheckpointPopupHtml(cp)).addTo(map);
  }, [focusedCheckpointIndex]);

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
    popupRef.current = popup;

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
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 3, 20, 6, 34, 9, 48],
          'circle-blur': 0.9,
          'circle-color': ['get', 'color'],
          'circle-opacity': [
            'match',
            ['get', 'risk_level'],
            'Low',
            0.07,
            'Moderate',
            0.36,
            'High',
            0.48,
            'Severe',
            0.58,
            'No Travel',
            0.68,
            0.42,
          ],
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
          'line-offset': ['get', 'line_offset'],
          'line-width': [
            'case',
            ['==', ['get', 'selected'], 1],
            9,
            ['==', ['get', 'hovered'], 1],
            8,
            ['==', ['get', 'recommended'], 1],
            7,
            5,
          ],
          'line-opacity': ['case', ['==', ['get', 'selected'], 1], 0.95, 0.75],
        },
      });

      map.addLayer({
        id: 'routes-line',
        type: 'line',
        source: 'routes-source',
        layout: { 'line-join': 'round', 'line-cap': 'round' },
        paint: {
          'line-color': ['get', 'color'],
          'line-offset': ['get', 'line_offset'],
          'line-width': [
            'case',
            ['==', ['get', 'selected'], 1],
            6,
            ['==', ['get', 'hovered'], 1],
            5.5,
            ['==', ['get', 'recommended'], 1],
            5,
            3.5,
          ],
          'line-opacity': [
            'case',
            ['==', ['get', 'selected'], 1],
            0.98,
            ['==', ['get', 'hovered'], 1],
            0.92,
            0.72,
          ],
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
          onSelectRouteRef.current(routeId);
        }
      });

      map.on('click', 'checkpoints-circle', (e: maplibregl.MapLayerMouseEvent) => {
        const feature = e.features?.[0];
        if (!feature || feature.geometry.type !== 'Point') return;
        const coords = feature.geometry.coordinates as [number, number];
        const html = feature.properties?.popup_html as string | undefined;
        const idx = feature.properties?.index as number | undefined;
        if (html) {
          popup.setLngLat(coords).setHTML(html).addTo(map);
        }
        if (typeof idx === 'number') {
          onSelectCpRef.current(idx);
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
      for (const m of labelMarkersRef.current) {
        m.remove();
      }
      labelMarkersRef.current = [];
      map.remove();
      mapRef.current = null;
      popupRef.current = null;
    };
  }, [syncRoutesAndCheckpoints, syncCorridorHeatmap]);

  return (
    <div className="bg-white rounded-xl shadow-sm border border-slate-200/80 overflow-hidden flex flex-col">
      <div
        ref={containerRef}
        className="w-full h-[340px] sm:h-[440px] lg:h-[72vh] lg:min-h-[520px] relative"
      />
      <div className="px-4 py-2.5 bg-[#F5F8FC] border-t border-slate-200/80 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <span className="font-semibold text-[#102A43]">Risk Legend:</span>
          {RISK_LEVEL_ORDER.map((lvl) => (
            <span key={lvl} className="inline-flex items-center gap-1.5 text-slate-700">
              <span
                className="w-2.5 h-2.5 rounded-full inline-block border border-black/10"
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
});
