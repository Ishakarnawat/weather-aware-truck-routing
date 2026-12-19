import { formatDuration, formatEtaUtc } from '../lib/riskColors';
import type { RouteOption } from '../types/weatherRoute';

interface ComparisonTableProps {
  routes: RouteOption[];
  selectedRouteId: string | null;
  recommendedRouteId: string | null;
  onSelectRoute: (routeId: string) => void;
}

export function ComparisonTable({
  routes,
  selectedRouteId,
  recommendedRouteId,
  onSelectRoute,
}: ComparisonTableProps) {
  return (
    <div className="bg-white rounded-xl shadow-sm border border-slate-200/80 overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-100 flex items-center justify-between">
        <h3 className="text-sm font-semibold text-[#102A43]">Route Comparison</h3>
        <span className="text-xs text-slate-500">Click a row to inspect route &amp; checkpoints</span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-xs text-left">
          <thead className="bg-[#F5F8FC] text-slate-600 uppercase text-[11px]">
            <tr>
              <th className="px-3 py-2.5 font-semibold">Route</th>
              <th className="px-3 py-2.5 font-semibold">Distance</th>
              <th className="px-3 py-2.5 font-semibold">Duration</th>
              <th className="px-3 py-2.5 font-semibold">ETA</th>
              <th className="px-3 py-2.5 font-semibold">Low</th>
              <th className="px-3 py-2.5 font-semibold">Mod</th>
              <th className="px-3 py-2.5 font-semibold">High</th>
              <th className="px-3 py-2.5 font-semibold">Severe</th>
              <th className="px-3 py-2.5 font-semibold">No Travel</th>
              <th className="px-3 py-2.5 font-semibold">Avg Risk</th>
              <th className="px-3 py-2.5 font-semibold">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {routes.map((r) => {
              const selected = r.route_id === selectedRouteId;
              const rec = r.route_id === recommendedRouteId;
              return (
                <tr
                  key={r.route_id}
                  onClick={() => onSelectRoute(r.route_id)}
                  className={`cursor-pointer transition-colors ${
                    selected ? 'bg-[#087F8C]/8' : 'hover:bg-slate-50'
                  }`}
                >
                  <td className="px-3 py-2.5 font-semibold text-[#102A43] whitespace-nowrap">
                    {r.name}
                    {rec && (
                      <span className="ml-1.5 text-[10px] px-1.5 py-0.5 rounded bg-[#087F8C] text-white">
                        Best
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2.5 whitespace-nowrap">{r.distance_miles.toFixed(1)} mi</td>
                  <td className="px-3 py-2.5 whitespace-nowrap">{formatDuration(r.duration_seconds)}</td>
                  <td className="px-3 py-2.5 whitespace-nowrap">{formatEtaUtc(r.eta_utc)}</td>
                  <td className="px-3 py-2.5">{(r.miles_by_risk.Low ?? 0).toFixed(1)}</td>
                  <td className="px-3 py-2.5">{(r.miles_by_risk.Moderate ?? 0).toFixed(1)}</td>
                  <td className="px-3 py-2.5">{(r.miles_by_risk.High ?? 0).toFixed(1)}</td>
                  <td className="px-3 py-2.5">{(r.miles_by_risk.Severe ?? 0).toFixed(1)}</td>
                  <td className="px-3 py-2.5">{(r.miles_by_risk['No Travel'] ?? 0).toFixed(1)}</td>
                  <td className="px-3 py-2.5 font-medium">
                    {r.average_risk !== null ? r.average_risk.toFixed(2) : '—'}
                  </td>
                  <td className="px-3 py-2.5 whitespace-nowrap">
                    {r.eligible ? (
                      <span className="text-emerald-700 font-semibold">
                        Eligible{r.rank ? ` (#${r.rank})` : ''}
                      </span>
                    ) : (
                      <span className="text-rose-700 font-semibold">Ineligible</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
