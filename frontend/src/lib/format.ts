export function formatRatioAsPercent(value: number, withSign = false): string {
  const pct = value * 100;
  const sign = withSign && pct > 0 ? "+" : "";
  return `${sign}${pct.toFixed(1)}%`;
}

export function formatRatioAsMultiple(value: number): string {
  return `${value.toFixed(2)}x`;
}

// current_ratio/leverage_ratio (Milestone 07) and pe_ratio/price_to_book
// (Milestone 08) all share CalculatedMetric.unit === "ratio" with margins/
// growth (see src/models.py), but read as a multiple ("1.17x", "44.61x"),
// not a percent -- this is a metric-level display override, not a change
// to the stored unit, which stays "ratio" to match the backend.
// fcf_yield deliberately stays OUT of this set -- unlike P/E and
// Price-to-Book, FCF Yield is conventionally read as a percentage (like a
// bond yield), not a multiple, so it falls through to the percent branch
// below.
export const MULTIPLE_METRICS = new Set(["current_ratio", "leverage_ratio", "pe_ratio", "price_to_book"]);

export function formatMetricValue(
  metric: string,
  unit: "ratio" | "USD",
  value: number,
  withSign = false,
): string {
  if (MULTIPLE_METRICS.has(metric)) return formatRatioAsMultiple(value);
  return unit === "USD" ? formatUsdCompact(value) : formatRatioAsPercent(value, withSign);
}

export function formatUsdCompact(value: number): string {
  const abs = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (abs >= 1_000_000_000) return `${sign}$${(abs / 1_000_000_000).toFixed(2)}B`;
  if (abs >= 1_000_000) return `${sign}$${(abs / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${sign}$${(abs / 1_000).toFixed(0)}K`;
  return `${sign}$${abs.toFixed(0)}`;
}

export function formatPeriodLabel(periodType: "FY" | "Q", fiscalYear: number, end: string): string {
  return periodType === "FY" ? `FY${fiscalYear}` : `Quarter ending ${end}`;
}

// Known abbreviations that title-casing each underscore-split word alone
// would mangle ("pe_valuation" -> "Pe Valuation" instead of "P/E Valuation").
const TOPIC_LABEL_OVERRIDES: Record<string, string> = {
  pe_valuation: "P/E Valuation",
  pb_valuation: "P/B Valuation",
  fcf_yield_valuation: "FCF Yield Valuation",
};

export function formatTopicLabel(topic: string): string {
  if (topic in TOPIC_LABEL_OVERRIDES) return TOPIC_LABEL_OVERRIDES[topic];
  return topic
    .split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}
