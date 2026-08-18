import type { Signal, ValuationLevel } from "../types";

interface SignalStyle {
  text: string;
  bg: string;
  border: string;
  dot: string;
  label: string;
}

// Single source of truth for signal -> color mapping, so bull/bear cards,
// the verdict gauge, and insight markers all agree visually. Tuned for a
// light background: 600-weight text for AA contrast on white, pale-50
// fills, 200-weight borders -- soft rather than saturated, matching a
// premium consumer-fintech look rather than a dense terminal aesthetic.
export const SIGNAL_STYLES: Record<Signal, SignalStyle> = {
  positive: {
    text: "text-emerald-700",
    bg: "bg-emerald-50",
    border: "border-emerald-200",
    dot: "bg-emerald-500",
    label: "Positive",
  },
  negative: {
    text: "text-rose-700",
    bg: "bg-rose-50",
    border: "border-rose-200",
    dot: "bg-rose-500",
    label: "Negative",
  },
  warning: {
    text: "text-amber-700",
    bg: "bg-amber-50",
    border: "border-amber-200",
    dot: "bg-amber-500",
    label: "Warning",
  },
  neutral: {
    text: "text-slate-600",
    bg: "bg-slate-100",
    border: "border-slate-200",
    dot: "bg-slate-400",
    label: "Neutral",
  },
};

// Recharts needs actual color values (SVG stroke/fill), not Tailwind
// classes -- kept alongside SIGNAL_STYLES so the two never drift apart.
export const SIGNAL_HEX: Record<Signal, string> = {
  positive: "#059669", // emerald-600
  negative: "#e11d48", // rose-600
  warning: "#d97706", // amber-600
  neutral: "#94a3b8", // slate-400
};

export function verdictStyle(label: string): SignalStyle {
  if (label.startsWith("Strong")) return SIGNAL_STYLES.positive;
  if (label.startsWith("Weak")) return SIGNAL_STYLES.negative;
  return SIGNAL_STYLES.warning;
}

// Milestone 08: a deliberately separate palette (cool indigo/sky/slate)
// from SIGNAL_STYLES' warm red/amber/green -- Valuation's "high"/"fair"/
// "low" is not a good/bad judgment the way Fundamentals' signal is (see
// ValuationInsight's docstring), so it must not borrow Fundamentals'
// red-is-bad/green-is-good color language. Kept visually distinct on
// purpose, per the Milestone 08 design: Valuation is an independent
// analytical dimension, not a second Fundamentals verdict.
export const VALUATION_LEVEL_STYLES: Record<ValuationLevel, SignalStyle> = {
  high: {
    text: "text-indigo-700",
    bg: "bg-indigo-50",
    border: "border-indigo-200",
    dot: "bg-indigo-500",
    label: "High",
  },
  low: {
    text: "text-sky-700",
    bg: "bg-sky-50",
    border: "border-sky-200",
    dot: "bg-sky-500",
    label: "Low",
  },
  fair: {
    text: "text-slate-600",
    bg: "bg-slate-100",
    border: "border-slate-200",
    dot: "bg-slate-400",
    label: "Fair",
  },
};

export const VALUATION_LEVEL_HEX: Record<ValuationLevel, string> = {
  high: "#4338ca", // indigo-700
  low: "#0369a1", // sky-700
  fair: "#94a3b8", // slate-400
};
