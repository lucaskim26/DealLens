import { DERIVED_LEGEND_TEXT, derivedDotProps, derivedLegendClasses } from "../lib/derivedStyles";

// Milestone 15.8: the visual key, once per section.
//
// This is the ONLY place the meaning of the marks is spelled out. The
// per-card note (DerivedQuarterNote) names which periods are derived and
// opens the arithmetic; it deliberately does not repeat this sentence, or a
// screen with nine cards would carry nine copies of it.
//
// Renders nothing when the section holds no derived data, so the key never
// describes marks that are not on screen.
export function DerivedLegend({ show, className = "" }: { show: boolean; className?: string }) {
  if (!show) return null;
  // derivedDotProps is a function of the series colour; the legend has no
  // series, so it takes the default accent.
  const dot = derivedDotProps();
  return (
    <p className={`${derivedLegendClasses} ${className}`}>
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true" className="shrink-0">
        <circle cx="6" cy="6" r={dot.r} fill={dot.fill} stroke={dot.stroke} strokeWidth={dot.strokeWidth} />
      </svg>
      <span>{DERIVED_LEGEND_TEXT}</span>
    </p>
  );
}
