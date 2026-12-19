import { memo, useEffect, useMemo, useRef, useState } from 'react';
import { ArrowUpDown, Filter } from 'lucide-react';
import { formatLocalWallIso, RISK_RANK_WEIGHT } from '../lib/riskColors';
import type { RouteOption } from '../types/weatherRoute';
import { RiskBadge } from './RiskBadge';

interface CheckpointTableProps {
  route: RouteOption;
  focusedCheckpointIndex: number | null;
  onSelectCheckpoint: (index: number) => void;
}

export const CheckpointTable = memo(function CheckpointTable({
  route,
  focusedCheckpointIndex,
  onSelectCheckpoint,
}: CheckpointTableProps) {
  const [sortWorstFirst, setSortWorstFirst] = useState(false);
  const [onlyElevated, setOnlyElevated] = useState(false);
  const rowRefs = useRef<Record<number, HTMLTableRowElement | null>>({});

  useEffect(() => {
    if (focusedCheckpointIndex === null) return;
    const rowEl = rowRefs.current[focusedCheckpointIndex];
    if (rowEl) {
      rowEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }, [focusedCheckpointIndex]);

  const displayedCheckpoints = useMemo(() => {
    let list = route.checkpoints;
    if (onlyElevated) {
      list = list.filter((cp) => cp.risk_level !== 'Low');
    }
    if (sortWorstFirst) {
      list = [...list].sort((a, b) => {
        const diff = (RISK_RANK_WEIGHT[b.risk_level] ?? 0) - (RISK_RANK_WEIGHT[a.risk_level] ?? 0);
        return diff !== 0 ? diff : a.mile_marker - b.mile_marker;
      });
    }
    return list;
  }, [route.checkpoints, onlyElevated, sortWorstFirst]);

  return (
    <div className="bg-white rounded-xl shadow-sm border border-slate-200/80 overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-100 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-[#102A43]">
            Checkpoints — {route.name} ({displayedCheckpoints.length} of {route.checkpoints.length})
          </h3>
          <p className="text-[11px] text-slate-500">
            Click a row to fly to its map marker. Rest breaks are not modeled.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setSortWorstFirst((v) => !v)}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium border cursor-pointer transition-colors ${
              sortWorstFirst
                ? 'bg-[#102A43] text-white border-[#102A43]'
                : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
            }`}
          >
            <ArrowUpDown className="w-3.5 h-3.5" />
            Worst first
          </button>

          <button
            type="button"
            onClick={() => setOnlyElevated((v) => !v)}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium border cursor-pointer transition-colors ${
              onlyElevated
                ? 'bg-[#087F8C] text-white border-[#087F8C]'
                : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
            }`}
          >
            <Filter className="w-3.5 h-3.5" />
            Only elevated risk
          </button>
        </div>
      </div>

      <div className="overflow-x-auto max-h-80 overflow-y-auto">
        <table className="w-full text-xs text-left">
          <thead className="bg-[#F5F8FC] text-slate-600 uppercase text-[11px] sticky top-0 z-10 shadow-2xs">
            <tr>
              <th className="px-3 py-2.5 font-semibold">Mile</th>
              <th className="px-3 py-2.5 font-semibold">Local ETA</th>
              <th className="px-3 py-2.5 font-semibold">Wind (Gusts)</th>
              <th className="px-3 py-2.5 font-semibold">Rain</th>
              <th className="px-3 py-2.5 font-semibold">Snow</th>
              <th className="px-3 py-2.5 font-semibold">Risk</th>
              <th className="px-3 py-2.5 font-semibold">Reason</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {displayedCheckpoints.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-4 py-6 text-center text-slate-500">
                  No elevated-risk checkpoints along {route.name}.
                </td>
              </tr>
            ) : (
              displayedCheckpoints.map((cp) => {
                const isFocused = cp.index === focusedCheckpointIndex;
                return (
                  <tr
                    key={cp.index}
                    ref={(el) => {
                      rowRefs.current[cp.index] = el;
                    }}
                    onClick={() => onSelectCheckpoint(cp.index)}
                    className={`cursor-pointer transition-colors ${
                      isFocused ? 'bg-[#087F8C]/12 ring-1 ring-inset ring-[#087F8C]/40' : 'hover:bg-slate-50'
                    }`}
                  >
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
                    <td className="px-3 py-2 text-slate-600 min-w-[180px]">
                      {cp.risk_level === 'Low' ? (
                        <span className="text-slate-400">Clear</span>
                      ) : (
                        cp.risk_reason
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
});
