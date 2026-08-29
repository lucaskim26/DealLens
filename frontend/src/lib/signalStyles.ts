import type {
  BusinessQuality,
  CrossMetricKind,
  Insight,
  Signal,
  ValuationDirection,
  ValuationInsight,
  ValuationLevel,
} from "../types";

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
    label: "Positivo",
  },
  negative: {
    text: "text-rose-700",
    bg: "bg-rose-50",
    border: "border-rose-200",
    dot: "bg-rose-500",
    label: "Negativo",
  },
  warning: {
    text: "text-amber-700",
    bg: "bg-amber-50",
    border: "border-amber-200",
    dot: "bg-amber-500",
    label: "Alerta",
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

// Keyed off verdict_score, not the display label. It previously parsed
// verdict_label's leading word ("Strong"/"Weak"), which silently broke the
// moment that label stopped being English -- and would break again for any
// future rewording. The score and its +-0.4 thresholds are the actual
// source of truth (src/take.py's _STRONG_THRESHOLD/_WEAK_THRESHOLD), so
// reading them directly is both language-proof and closer to the data.
export const STRONG_THRESHOLD = 0.4;
export const WEAK_THRESHOLD = -0.4;

export function verdictStyle(score: number): SignalStyle {
  if (score >= STRONG_THRESHOLD) return SIGNAL_STYLES.positive;
  if (score <= WEAK_THRESHOLD) return SIGNAL_STYLES.negative;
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
    label: "Alto",
  },
  low: {
    text: "text-sky-700",
    bg: "bg-sky-50",
    border: "border-sky-200",
    dot: "bg-sky-500",
    label: "Bajo",
  },
  fair: {
    text: "text-slate-600",
    bg: "bg-slate-100",
    border: "border-slate-200",
    dot: "bg-slate-400",
    label: "En línea",
  },
};

export const VALUATION_LEVEL_HEX: Record<ValuationLevel, string> = {
  high: "#4338ca", // indigo-700
  low: "#0369a1", // sky-700
  fair: "#94a3b8", // slate-400
};

// Milestone 09B: Business Quality's category ("strong"/"mixed"/"weak") is
// literally the same classification verdictStyle() reads off
// verdict_label's leading word -- same color language, just keyed by the
// lowercase category string SynthesisResult carries directly instead of
// parsing it back out of a display label.
export function businessQualityStyle(quality: BusinessQuality): SignalStyle {
  if (quality === "strong") return SIGNAL_STYLES.positive;
  if (quality === "weak") return SIGNAL_STYLES.negative;
  return SIGNAL_STYLES.warning;
}

// Milestone 09B: ValuationRead.direction ("cheap"/"rich"/"fair"/"mixed") is
// a DIFFERENT axis from VALUATION_LEVEL_STYLES' metric-relative "high"/
// "fair"/"low" above, so it gets its own map -- but deliberately stays in
// the same cool indigo/sky family, never green/red. "Cheap" is not "good"
// and "rich" is not "bad": borrowing Fundamentals' positive/negative color
// language here would visually imply a judgment the data doesn't make.
export const VALUATION_DIRECTION_STYLES: Record<ValuationDirection, SignalStyle> = {
  cheap: {
    text: "text-sky-700",
    bg: "bg-sky-50",
    border: "border-sky-200",
    dot: "bg-sky-500",
    label: "Barata",
  },
  rich: {
    text: "text-indigo-700",
    bg: "bg-indigo-50",
    border: "border-indigo-200",
    dot: "bg-indigo-500",
    label: "Cara",
  },
  fair: {
    text: "text-slate-600",
    bg: "bg-slate-100",
    border: "border-slate-200",
    dot: "bg-slate-400",
    label: "En línea",
  },
  mixed: {
    text: "text-violet-700",
    bg: "bg-violet-50",
    border: "border-violet-200",
    dot: "bg-violet-500",
    label: "Mixta",
  },
};

// Milestone 13/14: CrossMetricInsight.kind gets its own small lookup,
// same convention as every other category-to-style table here -- never an
// inline conditional in a component. Colors are reused, not invented:
// reinforcement borrows Fundamentals' positive green, divergence borrows
// its warning amber, and mechanical borrows Valuation's indigo (the one
// mechanical rule shipped in M13, Leverage vs Price-to-Book, is itself a
// Valuation cross-check).
export const CROSS_METRIC_KIND_STYLES: Record<CrossMetricKind, SignalStyle> = {
  reinforcement: SIGNAL_STYLES.positive,
  divergence: SIGNAL_STYLES.warning,
  mechanical: VALUATION_LEVEL_STYLES.high,
};

export const CROSS_METRIC_KIND_LABEL: Record<CrossMetricKind, string> = {
  reinforcement: "Se refuerzan",
  divergence: "Divergen",
  mechanical: "Chequeo estructural",
};

// CrossMetricInsight.primary/secondary is a union: an Insight has
// `signal`, a ValuationInsight has `level` instead -- this is the one
// place a component needs to tell them apart to know which field to read.
export function isValuationInsight(item: Insight | ValuationInsight): item is ValuationInsight {
  return "level" in item;
}
