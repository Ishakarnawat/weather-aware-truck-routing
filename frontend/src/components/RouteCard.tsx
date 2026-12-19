import { Award, Ban, Clock, MapPin } from 'lucide-react';
import {
  formatDuration,
  formatLocalWallIso,
  RISK_LEVEL_ORDER,
  RISK_STYLES,
} from '../lib/riskColors';
import type { RouteOption } from '../types/weatherRoute';

interface RouteCardProps {
  route: RouteOption;
  routeColor: string;
  isSelected: boolean;
  isRecommended: boolean;
  onSelect: () => void;
  onHover: (hovered: boolean) => void;
}

export function RouteCard({
  route,
  routeColor,
  isSelected,
  isRecommended,
  onSelect,
  onHover,
}: RouteCardProps) {
  return (
    <button
      type="button"
      onClick={onSelect}
      onMouseEnter={() => onHover(true)}
      onMouseLeave={() => onHover(false)}
      className={`w-full text-left rounded-xl p-3.5 border transition-all cursor-pointer ${
        isSelected
          ? 'bg-white border-[#087F8C] ring-2 ring-[#087F8C]/25 shadow-sm'
          : 'bg-white border-slate-200/80 hover:border-slate-300 shadow-xs'
      }`}
    >
      <div className="flex items-start justify-between gap-2 mb-2">
        <div className="flex items-center gap-2">
          <span
            className="w-3 h-3 rounded-sm shrink-0 border border-black/10"
            style={{ backgroundColor: routeColor }}
            aria-hidden="true"
          />
          <span className="font-semibold text-sm text-[#102A43]">{route.name}</span>
          {route.rank !== null && (
            <span className="text-[11px] font-medium px-1.5 py-0.5 rounded bg-slate-100 text-slate-700">
              Rank #{route.rank}
            </span>
          )}
        </div>

        {isRecommended ? (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-[#087F8C]/10 text-[#087F8C] border border-[#087F8C]/30">
            <Award className="w-3 h-3" />
            Recommended
          </span>
        ) : !route.eligible ? (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-rose-100 text-rose-800 border border-rose-200">
            <Ban className="w-3 h-3" />
            {route.incomplete_forecast ? 'Partial forecast' : 'Ineligible'}
          </span>
        ) : null}
      </div>

      <div className="grid grid-cols-3 gap-2 text-xs text-slate-600 mb-2">
        <div>
          <span className="block text-[10px] uppercase tracking-wide text-slate-400">Distance</span>
          <span className="font-semibold text-[#102A43]">{route.distance_miles.toFixed(1)} mi</span>
        </div>
        <div>
          <span className="block text-[10px] uppercase tracking-wide text-slate-400">Drive Time</span>
          <span className="font-semibold text-[#102A43] inline-flex items-center gap-1">
            <Clock className="w-3 h-3 text-slate-400" />
            {formatDuration(route.duration_seconds)}
          </span>
        </div>
        <div>
          <span className="block text-[10px] uppercase tracking-wide text-slate-400">Avg Risk</span>
          <span className="font-semibold text-[#102A43]">
            {route.average_risk !== null ? route.average_risk.toFixed(2) : 'Incomplete'}
          </span>
        </div>
      </div>

      <div className="flex items-center justify-between text-[11px] text-slate-500 mb-2">
        <span>
          ETA:{' '}
          <span className="font-medium text-slate-700">
            {formatLocalWallIso(route.eta_local_iso, route.timezone_abbr, route.eta_utc)}
          </span>
        </span>
        <span className="inline-flex items-center gap-1 text-slate-500">
          <MapPin className="w-3 h-3" />
          {route.checkpoints.length} checkpoints
        </span>
      </div>

      <div className="w-full h-2 rounded-full overflow-hidden bg-slate-100 flex mb-1.5">
        {RISK_LEVEL_ORDER.map((lvl) => {
          const miles = route.miles_by_risk[lvl] ?? 0;
          if (miles <= 0 || route.distance_miles <= 0) return null;
          const pct = Math.max(2, (miles / route.distance_miles) * 100);
          return (
            <div
              key={lvl}
              style={{ width: `${pct}%`, backgroundColor: RISK_STYLES[lvl].hex }}
              title={`${lvl}: ${miles.toFixed(1)} mi`}
            />
          );
        })}
      </div>

      <div className="flex flex-wrap gap-1.5">
        {RISK_LEVEL_ORDER.map((lvl) => {
          const miles = route.miles_by_risk[lvl] ?? 0;
          if (miles <= 0) return null;
          const st = RISK_STYLES[lvl];
          return (
            <span
              key={lvl}
              className={`text-[10px] px-1.5 py-0.5 rounded border ${st.bgClass} ${st.textClass} ${st.borderClass}`}
            >
              {lvl}: {miles.toFixed(1)} mi
            </span>
          );
        })}
      </div>

      {route.ineligibility_reasons.length > 0 && (
        <p className="mt-2 text-[11px] text-rose-700 bg-rose-50 rounded px-2 py-1">
          {route.ineligibility_reasons.join(' ')}
        </p>
      )}
    </button>
  );
}
