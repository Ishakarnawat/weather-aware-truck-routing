import { RISK_STYLES } from '../lib/riskColors';
import type { RiskLevel } from '../types/weatherRoute';

interface RiskBadgeProps {
  level: RiskLevel;
  size?: 'sm' | 'md';
}

export function RiskBadge({ level, size = 'sm' }: RiskBadgeProps) {
  const style = RISK_STYLES[level] ?? RISK_STYLES.Unavailable;
  const sizeClasses = size === 'sm' ? 'px-2 py-0.5 text-xs' : 'px-2.5 py-1 text-xs font-semibold';

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border font-medium whitespace-nowrap ${style.bgClass} ${style.textClass} ${style.borderClass} ${sizeClasses}`}
    >
      <span
        className="w-2 h-2 rounded-full shrink-0"
        style={{ backgroundColor: style.hex }}
        aria-hidden="true"
      />
      <span>{style.label}</span>
    </span>
  );
}
