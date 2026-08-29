import { useMemo } from "react";
import type { CalculatedByMetric, PeriodType } from "../types";
import { useDealLensData } from "../data/DealLensDataContext";
import { MetricChart } from "./MetricChart";
import { MetricsTable, type MetricsTableRow } from "./MetricsTable";

const CHART_METRICS = ["revenue_yoy_growth", "gross_margin", "free_cash_flow", "current_ratio", "leverage_ratio"];
const TABLE_METRICS = [
  "revenue_yoy_growth", "gross_margin", "operating_margin", "net_income_margin", "free_cash_flow",
  "current_ratio", "leverage_ratio",
];
const TABLE_ROW_LIMIT = 8;

// Balance-sheet-derived metrics are "instant" facts -- their
// CalculatedMetric.period_type is "instant-FY"/"instant-Q", not "FY"/"Q"
// (see types.ts, and src/context.py's _INSTANT_PERIOD_TYPE on the backend
// for the same mapping). Every other metric here matches the toggle's
// period_type directly.
const INSTANT_METRICS = new Set(["current_ratio", "leverage_ratio"]);
const INSTANT_PERIOD_TYPE: Record<"FY" | "Q", PeriodType> = { FY: "instant-FY", Q: "instant-Q" };

function periodTypeFor(key: string, periodType: "FY" | "Q"): PeriodType {
  return INSTANT_METRICS.has(key) ? INSTANT_PERIOD_TYPE[periodType] : periodType;
}

function buildTableRows(calculated: CalculatedByMetric, periodType: "FY" | "Q"): MetricsTableRow[] {
  const byEnd = new Map<string, MetricsTableRow>();

  for (const key of TABLE_METRICS) {
    const wantedPeriodType = periodTypeFor(key, periodType);
    for (const m of calculated[key] ?? []) {
      if (m.period_type !== wantedPeriodType) continue;
      if (!byEnd.has(m.end)) {
        byEnd.set(m.end, { fiscal_year: m.fiscal_year, end: m.end, values: {} });
      }
      byEnd.get(m.end)!.values[key] = m.value;
    }
  }

  return Array.from(byEnd.values())
    .sort((a, b) => b.end.localeCompare(a.end))
    .slice(0, TABLE_ROW_LIMIT);
}

export function MetricsExplorer({ calculated, periodType }: { calculated: CalculatedByMetric; periodType: "FY" | "Q" }) {
  const { state } = useDealLensData();
  const ticker = state.status === "ready" ? state.data.company.ticker : "TICKER";
  const tableRows = useMemo(() => buildTableRows(calculated, periodType), [calculated, periodType]);

  const chartSeries = useMemo(
    () =>
      CHART_METRICS.map((key) => ({
        key,
        series: (calculated[key] ?? [])
          .filter((m) => m.period_type === periodTypeFor(key, periodType))
          .sort((a, b) => a.end.localeCompare(b.end)),
      })).filter((c) => c.series.length > 0),
    [calculated, periodType],
  );

  if (tableRows.length === 0 && chartSeries.length === 0) return null;

  return (
    <section className="mx-auto mt-12 max-w-5xl px-6">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
        Explorador de métricas
      </h2>
      <p className="mt-1 text-xs text-slate-400">
        Pasá el cursor sobre el encabezado de una columna para ver una explicación simple de cada métrica.
      </p>

      {chartSeries.length > 0 && (
        <div className="mt-4 grid grid-cols-1 gap-5 sm:grid-cols-3">
          {chartSeries.map((c) => (
            <MetricChart key={c.key} series={c.series} />
          ))}
        </div>
      )}

      {tableRows.length > 0 && (
        <div className="mt-5">
          <MetricsTable rows={tableRows} periodType={periodType} />
          <p className="mt-2 text-xs text-slate-400">
            Mostrando los {tableRows.length} períodos más recientes. El historial completo está en{" "}
            <code className="rounded bg-slate-100 px-1 py-0.5 text-slate-500">data/calculated/{ticker}_calculated.json</code>.
          </p>
        </div>
      )}
    </section>
  );
}
