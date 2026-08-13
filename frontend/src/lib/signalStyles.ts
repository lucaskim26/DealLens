import type { Signal } from "../types";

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
