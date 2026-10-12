import type { CalculatedMetric, InsightEvidence } from "../../types";
import { formatMetricValue, formatPeriodLabel } from "../../lib/format";
import { METRIC_LABEL } from "../../lib/metricLabels";
import { matchesPeriod } from "../../lib/periods";
import { lazy, Suspense } from "react";

// Step 5: Recharts is ~250 kB of the bundle and only the sparkline needs it
// here, so it arrives with the first module that actually draws one. The
// fallback occupies the chart's exact height, so nothing shifts when it
// lands.
const TrendSparkline = lazy(() =>
  import("../TrendSparkline").then((m) => ({ default: m.TrendSparkline })),
);

// Milestone 16.0 step 2: one series, as evidence.
//
// Three things, in this order: the latest reading, how far back it goes,
// and the shape of it. A number with no span behind it invites exactly the
// over-reading this product exists to prevent, so the period count is not
// optional decoration -- it sits next to the value.
//
// Derived quarters keep their ring markers here, because TrendSparkline
// already draws them from `derived` (M15.8). Provenance does not get
// quietly dropped on the way into the wizard.

// A literal hex, not var(--color-slate-500): Recharts writes this into the
// SVG `stroke` presentation attribute, where a CSS variable does not
// resolve -- the line silently disappeared and only the dots drew. Same
// reason signalStyles.ts keeps hex values for its chart colours.
const SERIES_COLOR = "#64748b"; // slate-500

export function MetricEvidence({
  metricKey,
  series,
  periodType,
}: {
  metricKey: string;
  series: CalculatedMetric[];
  periodType: "FY" | "Q";
}) {
  const periods = series
    .filter((m) => matchesPeriod(m.period_type, periodType))
    .sort((a, b) => a.end.localeCompare(b.end));
  const label = periods[0]?.label ?? METRIC_LABEL[metricKey] ?? metricKey;

  if (periods.length === 0) {
    return (
      <div className="border-t border-slate-200 py-4 first:border-t-0 first:pt-0">
        <div className="flex items-baseline justify-between gap-4">
          <span className="text-sm font-medium text-slate-900">{label}</span>
          <span className="text-xs text-slate-500">
            Sin datos en este período
          </span>
        </div>
      </div>
    );
  }

  const latest = periods[periods.length - 1];
  const evidence: InsightEvidence[] = periods.map((m) => ({
    metric: m.metric,
    period_type: m.period_type,
    fiscal_year: m.fiscal_year,
    end: m.end,
    value: m.value,
    derived: m.inputs.some((i) => i.derived),
  }));

  return (
    <div className="border-t border-slate-200 py-4 first:border-t-0 first:pt-0">
      <div className="flex items-baseline justify-between gap-4">
        <span className="text-sm font-medium text-slate-900">{label}</span>
        <span className="figure text-sm font-semibold">
          {formatMetricValue(latest.metric, latest.unit, latest.value)}
        </span>
      </div>
      <p className="mt-0.5 text-xs text-slate-500">
        {formatPeriodLabel(periodType, latest.fiscal_year, latest.end)} ·{" "}
        <span className="figure">{periods.length}</span>{" "}
        {periods.length === 1 ? "período" : "períodos"} desde{" "}
        {formatPeriodLabel(periodType, periods[0].fiscal_year, periods[0].end)}
      </p>
      {periods.length > 1 && (
        <div className="mt-2">
          <Suspense fallback={<div className="h-16 w-full" />}>
            <TrendSparkline evidence={evidence} color={SERIES_COLOR} />
          </Suspense>
        </div>
      )}
    </div>
  );
}
