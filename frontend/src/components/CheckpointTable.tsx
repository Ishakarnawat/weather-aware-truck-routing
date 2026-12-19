import { formatLocalWallIso } from '../lib/riskColors';
import type { RouteOption } from '../types/weatherRoute';
import { RiskBadge } from './RiskBadge';

interface CheckpointTableProps {
  route: RouteOption;
}

export function CheckpointTable({ route }: CheckpointTableProps) {
  return (
    <div className="bg-white rounded-xl shadow-sm border border-slate-200/80 overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-100 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-[#102A43]">
          Checkpoints — {route.name} ({route.checkpoints.length} points)
        </h3>
        <span className="text-[11px] text-slate-500">
          Rest breaks are not modeled in checkpoint ETAs.
        </span>
      </div>

      <div className="overflow-x-auto max-h-80 overflow-y-auto">
        <table className="w-full text-xs text-left">
          <thead className="bg-[#F5F8FC] text-slate-600 uppercase text-[11px] sticky top-0">
            <tr>
              <th className="px-3 py-2.5 font-semibold">Mile</th>
              <th className="px-3 py-2.5 font-semibold">ETA</th>
              <th className="px-3 py-2.5 font-semibold">Wind (Gusts)</th>
              <th className="px-3 py-2.5 font-semibold">Rain</th>
              <th className="px-3 py-2.5 font-semibold">Snow</th>
              <th className="px-3 py-2.5 font-semibold">Risk</th>
              <th className="px-3 py-2.5 font-semibold">Reason</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {route.checkpoints.map((cp) => (
              <tr key={cp.index} className="hover:bg-slate-50">
                <td className="px-3 py-2 font-semibold text-[#102A43] whitespace-nowrap">
                  {cp.mile_marker.toFixed(1)} mi
                </td>
                <td className="px-3 py-2 whitespace-nowrap text-slate-700">
                  <div>{formatLocalWallIso(cp.eta_local_iso, cp.timezone_abbr, cp.eta_utc)}</div>
                  {cp.eta_plausible === false && cp.eta_warning && (
                    <div className="text-[10px] text-amber-700 font-medium" title={cp.eta_warning}>
                      ⚠ ETA speed warning
                    </div>
                  )}
                </td>
                <td className="px-3 py-2 whitespace-nowrap">
                  {cp.weather.wind_mph !== null ? `${cp.weather.wind_mph} mph` : 'N/A'}
                  {cp.weather.wind_gusts_mph !== null && (
                    <span className="text-slate-400"> ({cp.weather.wind_gusts_mph})</span>
                  )}
                </td>
                <td className="px-3 py-2 whitespace-nowrap">
                  {cp.weather.rain_in_hr !== null ? `${cp.weather.rain_in_hr.toFixed(2)} in/hr` : 'N/A'}
                </td>
                <td className="px-3 py-2 whitespace-nowrap">
                  {cp.weather.snow_in_hr !== null ? `${cp.weather.snow_in_hr.toFixed(2)} in/hr` : 'N/A'}
                </td>
                <td className="px-3 py-2 whitespace-nowrap">
                  <RiskBadge level={cp.risk_level} />
                </td>
                <td className="px-3 py-2 text-slate-600 min-w-[200px]">{cp.risk_reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
