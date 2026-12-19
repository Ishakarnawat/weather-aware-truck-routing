import { ChevronLeft, ChevronRight, Eye, EyeOff, Loader2, Pause, Play } from 'lucide-react';

interface CorridorHeatmapControlsProps {
  baseHourUtc: string | null;
  loading: boolean;
  error: string | null;
  enabled: boolean;
  hour: number;
  playing: boolean;
  onToggleEnabled: () => void;
  onChangeHour: (hour: number) => void;
  onTogglePlay: () => void;
}

function formatSliderDateTime(baseIso: string | null, offsetHours: number): string {
  if (!baseIso) return `Hour ${offsetHours}`;
  const base = new Date(baseIso);
  if (Number.isNaN(base.getTime())) return `Hour ${offsetHours}`;
  const target = new Date(base.getTime() + offsetHours * 3600 * 1000);
  const weekday = target.toLocaleString('en-GB', { weekday: 'short' });
  const day = target.toLocaleString('en-GB', { day: '2-digit' });
  const month = target.toLocaleString('en-GB', { month: 'short' });
  const time = target.toLocaleString('en-GB', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
  return `${weekday} ${day} ${month}, ${time}`;
}

export function CorridorHeatmapControls({
  baseHourUtc,
  loading,
  error,
  enabled,
  hour,
  playing,
  onToggleEnabled,
  onChangeHour,
  onTogglePlay,
}: CorridorHeatmapControlsProps) {
  const disabled = loading || !baseHourUtc;

  return (
    <div className="bg-white rounded-xl shadow-sm border border-slate-200/80 px-4 py-3 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-[#102A43]">Corridor Forecast:</span>
          <span className="text-xs font-semibold text-[#087F8C] bg-[#087F8C]/10 px-2 py-0.5 rounded-md">
            {formatSliderDateTime(baseHourUtc, hour)}
          </span>
          {loading && (
            <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
              <Loader2 className="w-3 h-3 animate-spin" />
              Loading 48h grid...
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={disabled || hour <= 0}
            aria-label="Previous hour"
            onClick={() => onChangeHour(Math.max(0, hour - 1))}
            className="inline-flex items-center justify-center p-1.5 rounded-lg text-xs border border-slate-300 bg-white hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
          </button>

          <button
            type="button"
            disabled={disabled}
            onClick={onTogglePlay}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium border border-slate-300 bg-white hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
          >
            {playing ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
            {playing ? 'Pause' : 'Play'}
          </button>

          <button
            type="button"
            disabled={disabled || hour >= 48}
            aria-label="Next hour"
            onClick={() => onChangeHour(Math.min(48, hour + 1))}
            className="inline-flex items-center justify-center p-1.5 rounded-lg text-xs border border-slate-300 bg-white hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
          >
            <ChevronRight className="w-3.5 h-3.5" />
          </button>

          <button
            type="button"
            disabled={disabled}
            onClick={onToggleEnabled}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium border transition-colors cursor-pointer ${
              enabled
                ? 'bg-[#102A43] text-white border-[#102A43]'
                : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
            } disabled:opacity-50`}
          >
            {enabled ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
            {enabled ? 'Heatmap On' : 'Heatmap Off'}
          </button>
        </div>
      </div>

      <div className="flex items-center gap-3">
        <span className="text-[11px] text-slate-500 whitespace-nowrap">
          {formatSliderDateTime(baseHourUtc, 0)}
        </span>
        <input
          type="range"
          min={0}
          max={48}
          step={1}
          value={hour}
          disabled={disabled}
          aria-label="Corridor forecast hour"
          onChange={(e) => onChangeHour(Number(e.target.value))}
          className="flex-1 accent-[#087F8C] cursor-pointer disabled:opacity-50"
        />
        <span className="text-[11px] text-slate-500 whitespace-nowrap text-right">
          {formatSliderDateTime(baseHourUtc, 48)}
        </span>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
        <span>
          Forecast at {formatSliderDateTime(baseHourUtc, hour)} — does not alter ETA-based checkpoint risks.
        </span>
        {error && <span className="text-rose-700">{error}</span>}
      </div>
    </div>
  );
}
