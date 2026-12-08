import type { ValuationInsight } from "../types";

// v0.1 integrity rule, mirrored from src/synthesis.py's split_by_period.
//
// A valuation reading may describe a period only if its own `end` IS that
// period's end. Each engine rule anchors on the latest period its metric
// happens to have, and for quarterly P/E that can be years old (a TTM
// window needs four discrete quarters of EPS, and fiscal Q4 EPS is rarely
// filed on its own). Shown beside the current quarter, a 2021 P/E made the
// page say "cotiza cara" about 2026 on evidence that does not describe it.
//
// The old reading is not thrown away -- the history is real -- it is
// returned separately so every surface can name it, with its date, as
// something this period's reading does not rest on.

export const VALUATION_METRICS = ["pe_ratio", "price_to_book", "fcf_yield"] as const;

export interface ValuationByPeriod {
  /** Readings of exactly this period: the only ones a verdict may use. */
  current: ValuationInsight[];
  /** Readings that exist but describe another (earlier) period. */
  outOfPeriod: ValuationInsight[];
}

/**
 * `periodEnd` null means there is no period to anchor on (no Take); then
 * nothing is current, because "current" cannot be established -- never
 * the latest reading by default.
 */
export function splitValuationByPeriod(
  insights: ValuationInsight[],
  periodType: "FY" | "Q",
  periodEnd: string | null,
): ValuationByPeriod {
  const ofType = insights.filter((i) => i.period_type === periodType);
  if (periodEnd === null) return { current: [], outOfPeriod: ofType };
  return {
    current: ofType.filter((i) => i.end === periodEnd),
    outOfPeriod: ofType.filter((i) => i.end !== periodEnd),
  };
}

/** The display name, saying TTM where the quarterly P/E is a TTM figure. */
export function valuationMetricLabel(metric: string, periodType: "FY" | "Q"): string {
  if (metric === "pe_ratio") return periodType === "Q" ? "P/E TTM" : "P/E";
  if (metric === "price_to_book") return "Precio/valor libro";
  if (metric === "fcf_yield") return "Rendimiento de FCF";
  return metric;
}

export function unavailableValuationCopy(metric: string, periodType: "FY" | "Q"): string {
  return (
    `${valuationMetricLabel(metric, periodType)} no disponible para este período. ` +
    "No hay evidencia suficiente para evaluar este indicador."
  );
}
