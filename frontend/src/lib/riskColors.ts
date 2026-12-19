import type { RiskLevel } from '../types/weatherRoute';

export interface RiskStyle {
  hex: string;
  bgClass: string;
  textClass: string;
  borderClass: string;
  label: string;
}

export const RISK_STYLES: Record<RiskLevel, RiskStyle> = {
  Low: {
    hex: '#16A34A',
    bgClass: 'bg-emerald-50',
    textClass: 'text-emerald-800',
    borderClass: 'border-emerald-200',
    label: 'Low',
  },
  Moderate: {
    hex: '#EAB308',
    bgClass: 'bg-amber-50',
    textClass: 'text-amber-800',
    borderClass: 'border-amber-200',
    label: 'Moderate',
  },
  High: {
    hex: '#F97316',
    bgClass: 'bg-orange-50',
    textClass: 'text-orange-800',
    borderClass: 'border-orange-200',
    label: 'High',
  },
  Severe: {
    hex: '#DC2626',
    bgClass: 'bg-red-50',
    textClass: 'text-red-800',
    borderClass: 'border-red-200',
    label: 'Severe',
  },
  'No Travel': {
    hex: '#7F1D1D',
    bgClass: 'bg-rose-950',
    textClass: 'text-rose-50',
    borderClass: 'border-rose-900',
    label: 'No Travel',
  },
  Unavailable: {
    hex: '#64748B',
    bgClass: 'bg-slate-100',
    textClass: 'text-slate-700',
    borderClass: 'border-slate-300',
    label: 'Unavailable',
  },
};

export const RISK_LEVEL_ORDER: RiskLevel[] = [
  'Low',
  'Moderate',
  'High',
  'Severe',
  'No Travel',
  'Unavailable',
];

export function formatDuration(seconds: number): string {
  const totalMinutes = Math.max(0, Math.round(seconds / 60));
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  if (hours === 0) return `${minutes}m`;
  if (minutes === 0) return `${hours}h`;
  return `${hours}h ${minutes}m`;
}

export function formatEtaUtc(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}
