import { memo } from 'react';
import { formatDuration, formatLocalWallIso } from '../lib/riskColors';
import type { RouteOption } from '../types/weatherRoute';

interface ComparisonTableProps {
  routes: RouteOption[];
  selectedRouteId: string | null;
  recommendedRouteId: string | null;
  onSelectRoute: (routeId: string) => void;
}

export const ComparisonTable = memo(function ComparisonTable({
  routes,
  selectedRouteId,
  recommendedRouteId,
  onSelectRoute,
}: ComparisonTableProps) {
  const minDistance = routes.length ? Math.min(...routes.map((r) => r.distance_miles)) : 0;
  const minDuration = routes.length ? Math.min(...routes.map((r) => r.duration_seconds)) : 0;
  const minHigh = routes.length ? Math.min(...routes.map((r) => r.miles_by_risk.High ?? 0)) : 0;
  const minSevere = routes.length ? Math.min(...routes.map((r) => r.miles_by_risk.Severe ?? 0)) : 0;
  const validAvgs = routes.map((r) => r.average_risk).filter((v): v is number => v !== null);
  const minAvg = validAvgs.length ? Math.min(...validAvgs) : null;

  const bestCell = (isBest: boolean) =>
    isBest ? 'bg-emerald-50/80 text-emerald-800 font-semibold' : '';

  return (
    <div className="bg-white rounded-xl shadow-sm border border-slate-200/80 overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-100 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-[#102A43]">Route Comparison</h3>
        <span className="text-xs text-slate-500">
          Best column values highlighted · Click a row to inspect
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-xs text-left">
          <thead className="bg-[#F5F8FC] text-slate-600 uppercase text-[11px]">
            <tr>
              <th className="px-3 py-2.5 font-semibold">Route</th>
              <th className="px-3 py-2.5 font-semibold">Distance</th>
              <th className="px-3 py-2.5 font-semibold">Duration</th>
              <th className="px-3 py-2.5 font-semibold">Local ETA</th>
              <th className="px-3 py-2.5 font-semibold">Low</th>
              <th className="px-3 py-2.5 font-semibold">Mod</th>
              <th className="px-3 py-2.5 font-semibold">High</th>
              <th className="px-3 py-2.5 font-semibold">Severe</th>
              <th className="px-3 py-2.5 font-semibold">No Travel</th>
              <th className="px-3 py-2.5 font-semibold">Avg Risk</th>
              <th className="px-3 py-2.5 font-semibold">Eligibility</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {routes.map((r) => {
              const selected = r.route_id === selectedRouteId;
              const rec = r.route_id === recommendedRouteId;
              const highMi = r.miles_by_risk.High ?? 0;
              const severeMi = r.miles_by_risk.Severe ?? 0;
              const noTravelMi = r.miles_by_risk['No Travel'] ?? 0;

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
                  <td className={`px-3 py-2.5 whitespace-nowrap ${bestCell(r.distance_miles === minDistance)}`}>
                    {r.distance_miles.toFixed(1)} mi
                  </td>
                  <td className={`px-3 py-2.5 whitespace-nowrap ${bestCell(r.duration_seconds === minDuration)}`}>
                    {formatDuration(r.duration_seconds)}
                  </td>
                  <td className="px-3 py-2.5 whitespace-nowrap">
                    {formatLocalWallIso(r.eta_local_iso, r.timezone_abbr, r.eta_utc)}
                  </td>
                  <td className="px-3 py-2.5">{(r.miles_by_risk.Low ?? 0).toFixed(1)}</td>
                  <td className="px-3 py-2.5">{(r.miles_by_risk.Moderate ?? 0).toFixed(1)}</td>
                  <td className={`px-3 py-2.5 ${bestCell(highMi === minHigh)}`}>{highMi.toFixed(1)}</td>
                  <td className={`px-3 py-2.5 ${bestCell(severeMi === minSevere)}`}>{severeMi.toFixed(1)}</td>
                  <td className="px-3 py-2.5">{noTravelMi.toFixed(1)}</td>
                  <td
                    className={`px-3 py-2.5 ${bestCell(
                      minAvg !== null && r.average_risk !== null && r.average_risk === minAvg,
                    )}`}
                  >
                    {r.average_risk !== null ? r.average_risk.toFixed(2) : 'Incomplete'}
                  </td>
                  <td className="px-3 py-2.5 min-w-[160px]">
                    {r.eligible ? (
                      <span className="text-emerald-700 font-semibold">
                        Eligible{r.rank ? ` (Rank #${r.rank})` : ''}
                      </span>
                    ) : (
                      <span className="text-rose-700 font-medium">
                        Ineligible
                        {r.ineligibility_reasons.length > 0
                          ? `: ${r.ineligibility_reasons[0]}`
                          : ''}
                      </span>
                    )}
                    {r.incomplete_forecast && (
                      <span className="ml-1.5 inline-block text-[10px] px-1.5 py-0.5 rounded bg-amber-100 text-amber-800">
                        Partial forecast
                      </span>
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
});
