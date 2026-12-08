import { useMemo } from "react";
import type { CalculatedByMetric, PeriodType } from "../types";
import { useDealLensData } from "../data/DealLensDataContext";
import { derivationSentence, derivationsForInputs, hasDerivedInput } from "../lib/derivations";
import { formatUsdCompact } from "../lib/format";
import { derivedMetricLabel } from "../lib/derivedStyles";
import { INSTANT_PERIOD_TYPE } from "../lib/periods";
import type { DerivationIndex } from "../types";
import { MetricChart } from "./MetricChart";
import { MetricsTable, type MetricsTableRow } from "./MetricsTable";
import { DerivedLegend } from "./DerivedLegend";
import { ProvenanceNote } from "./ProvenanceNote";
import {
  combineProvenance,
  readStringList,
  rowProvenance,
  type FigureProvenance,
} from "../lib/provenanceFlags";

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
// INSTANT_PERIOD_TYPE moved to lib/periods.ts in M16.0 step 2, so the
// analysis modules share one definition of this translation.

function periodTypeFor(key: string, periodType: "FY" | "Q"): PeriodType {
  return INSTANT_METRICS.has(key) ? INSTANT_PERIOD_TYPE[periodType] : periodType;
}

function buildTableRows(
  calculated: CalculatedByMetric,
  periodType: "FY" | "Q",
  derivations: DerivationIndex | null,
): MetricsTableRow[] {
  const byEnd = new Map<string, MetricsTableRow>();

  for (const key of TABLE_METRICS) {
    const wantedPeriodType = periodTypeFor(key, periodType);
    for (const m of calculated[key] ?? []) {
      if (m.period_type !== wantedPeriodType) continue;
      if (!byEnd.has(m.end)) {
        byEnd.set(m.end, {
          fiscal_year: m.fiscal_year, end: m.end, values: {}, derived: {},
          derivationTitles: {}, provenanceFlags: {},
        });
      }
      const row = byEnd.get(m.end)!;
      row.values[key] = m.value;
      // Read from the figure itself rather than looked up: these rows ARE
      // the published CalculatedMetrics. An undefined field means the row
      // predates provenance being recorded, and is reported as unassessed
      // at section level rather than as an empty per-cell list here.
      //
      // Milestone 16.4 (F2): only a VALID non-empty flag list marks a cell.
      // A malformed one (a string, say, whose `.length` is truthy) used to
      // reach MetricsTable as-is and crash its `.map`; it is now left to
      // the section note, which reports it as unreadable.
      const cellFlags = readStringList(m.provenance_flags);
      if (cellFlags !== null && cellFlags.length > 0) {
        row.provenanceFlags[key] = cellFlags;
      }
      // Marking and explaining are decided separately and on purpose: the
      // mark comes from the inputs (always present), the explanation from
      // derivations.json (which may not be).
      row.derived[key] = hasDerivedInput(m.inputs);
      if (row.derived[key]) {
        const entries = derivationsForInputs(derivations, m.inputs);
        if (entries.length > 0) {
          row.derivationTitles[key] = entries
            .map((e) => `${derivedMetricLabel(e.metric, e.label)}: ${derivationSentence(e, formatUsdCompact)}`)
            .join("\n");
        }
      }
    }
  }

  return Array.from(byEnd.values())
    .sort((a, b) => b.end.localeCompare(a.end))
    .slice(0, TABLE_ROW_LIMIT);
}

export function MetricsExplorer({
  calculated,
  periodType,
}: {
  calculated: CalculatedByMetric;
  periodType: "FY" | "Q";
}) {
  const { state } = useDealLensData();
  const ticker = state.status === "ready" ? state.data.company.ticker : "TICKER";
  const derivations = state.status === "ready" ? state.data.derivations : null;
  const tableRows = useMemo(
    () => buildTableRows(calculated, periodType, derivations),
    [calculated, periodType, derivations],
  );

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

  // One legend for the whole section: it keys the rings in the charts AND
  // the dotted underlines in the table, which are the same language.
  const hasDerived =
    tableRows.some((r) => Object.values(r.derived).some(Boolean)) ||
    chartSeries.some((c) => c.series.some((m) => hasDerivedInput(m.inputs)));

  // Whether the figures ON DISPLAY were assessed, and what they carry. A
  // row written before provenance existed reports unassessed rather than
  // clean, which is the one thing this must never get wrong.
  const shown = TABLE_METRICS.flatMap((key) =>
    (calculated[key] ?? []).filter((m) => m.period_type === periodTypeFor(key, periodType)),
  );
  // `shown.length === 0` renders nothing below (no table, no chart), so the
  // clean value there is never displayed. Rows are read with the shared
  // rowProvenance rule (M16.4 F2): absent -> unstamped, null or malformed
  // -> unreadable, never clean.
  const tableProvenance: FigureProvenance = shown.length === 0
    ? { assessed: true, flags: [] }
    : combineProvenance(shown.map((m) => rowProvenance(m.provenance_flags)));

  if (tableRows.length === 0 && chartSeries.length === 0) return null;

  return (
    <section className="mx-auto mt-12 max-w-5xl px-6">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
        Explorador de métricas
      </h2>
      <p className="mt-1 text-xs text-slate-400">
        Pasá el cursor sobre el encabezado de una columna para ver una explicación simple de cada métrica.
      </p>
      <DerivedLegend show={hasDerived} className="mt-1.5" />
      <ProvenanceNote
        provenance={tableProvenance}
        subject="las métricas de esta tabla"
        className="mt-1.5"
      />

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
