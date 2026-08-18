export function formatRatioAsPercent(value: number, withSign = false): string {
  const pct = value * 100;
  const sign = withSign && pct > 0 ? "+" : "";
  return `${sign}${pct.toFixed(1)}%`;
}

export function formatRatioAsMultiple(value: number): string {
  return `${value.toFixed(2)}x`;
}

// current_ratio/leverage_ratio share CalculatedMetric.unit === "ratio" with
// margins/growth (see src/models.py), but read as a multiple ("1.17x"),
// not a percent -- this is a metric-level display override, not a change
// to the stored unit, which stays "ratio" to match the backend.
const MULTIPLE_METRICS = new Set(["current_ratio", "leverage_ratio"]);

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

export function formatTopicLabel(topic: string): string {
  return topic
    .split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}
