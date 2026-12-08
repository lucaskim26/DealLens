import type { AnalysisModule as ModuleDefinition } from "../../lib/modules";
import {
  splitValuationByPeriod,
  unavailableValuationCopy,
} from "../../lib/valuationPeriod";
import { formatDate } from "../../lib/format";
import type {
  CalculatedByMetric,
  Insight,
  ValuationInsight,
} from "../../types";
import { MODULE_CONFIG } from "../../lib/moduleConfig";
import { evidenceQuality } from "../../lib/evidenceQuality";
import { EvidenceQualityBadge } from "./EvidenceQualityBadge";
import { MetricEvidence } from "./MetricEvidence";
import { AssessmentPanel } from "./AssessmentPanel";
import { useAnalysisStore } from "../../data/AnalysisStoreContext";
import { useDealLensData } from "../../data/DealLensDataContext";
import { buildGapIndex, reasonsForMissingPeriods } from "../../lib/gapLookup";
import {
  combineProvenance,
  flagsOf,
  notAssessed,
  rowProvenance,
  type FigureProvenance,
} from "../../lib/provenanceFlags";
import { ProvenanceNote } from "../ProvenanceNote";
import { matchesPeriod } from "../../lib/periods";
import { PeriodToggle } from "../PeriodToggle";

// Milestone 16.0 step 2: ONE module component for all seven dimensions.
//
// Everything that differs between Fase and Riesgo lives in
// lib/moduleConfig.ts: which series to show and why those. Nothing here
// knows what a phase is. That is the same separation ttm.py holds on the
// backend -- infrastructure renders the window, methodology decides what
// the window means -- and it exists for the same reason: M16.1-M16.5 will
// each deepen one dimension, and none of them should require a seventh
// screen implementation to be written and then reconciled.
//
// The three sections never reorder, because the order is the argument:
//
//     Evidencia        what the filings say, gaps included
//     Interpretación   what the engine reads in it, deterministically
//     Tu evaluación    your call, empty until you make it

export function AnalysisModuleView({
  ticker,
  module,
  calculated,
  valuation,
  insights,
  valuationInsights,
  periodType,
  periodEnd,
}: {
  ticker: string;
  module: ModuleDefinition;
  calculated: CalculatedByMetric;
  valuation: CalculatedByMetric | null;
  insights: Insight[];
  valuationInsights: ValuationInsight[];
  periodType: "FY" | "Q";
  // v0.1: the end of the period being read. Required, so no caller can let
  // a valuation reading of another period speak for this one. null = no
  // period to anchor on: then no valuation reading counts as current.
  periodEnd: string | null;
}) {
  // Step 3: the assessment lives in the saved analysis, not in component
  // state, so leaving the dimension (or the page) keeps it.
  const store = useAnalysisStore();
  const entry = store.current(ticker)?.modules[module.slug];

  const { state } = useDealLensData();
  const config = MODULE_CONFIG[module.slug];
  const quality = evidenceQuality(config, calculated, valuation, periodType);

  // Milestone 16.1. The engine's recorded reasons for the periods this
  // dimension cannot read, when they were published.
  const gapIndex = buildGapIndex(state.status === "ready" ? state.data.gaps : null);
  const reasons = gapIndex.published
    ? reasonsForMissingPeriods(gapIndex, config.metrics, periodType, quality.missingPeriods)
    : undefined;

  // Milestone 16.1. Provenance limitations carried by the figures in THIS
  // dimension, disclosed here rather than only in the manifest. Collected
  // across the dimension's own series so the note appears beside the
  // evidence it qualifies.
  //
  // Milestone 16.2 moved the markup into the shared ProvenanceNote and
  // added the unassessed state. A figure whose row carries no
  // provenance_flags field was never checked, and this module used to read
  // that as clean -- which is the one inference the field's own
  // documentation forbids.
  //
  // Milestone 16.3 (D2). Two corrections:
  //
  //  1. Figures are matched with matchesPeriod, not `=== periodType`. The
  //     strict comparison silently dropped every balance-sheet (instant)
  //     figure -- exactly the failure lib/periods.ts warns about -- so an
  //     unstamped current_ratio or leverage_ratio never made Riesgo or
  //     Gestión unassessed.
  //
  //  2. Missing figures are NOT clean. A dimension that needs figures and
  //     has none, or that prints a reading for a metric whose figures are
  //     not loaded (valuation_insights.json present, valuation.json not),
  //     has nothing that was assessed behind what it shows. Only a
  //     dimension that needs no figures at all (Negocio, today) has nothing
  //     to disclose.
  const seriesFor = (metric: { key: string; source: string }) =>
    (metric.source === "valuation" ? valuation?.[metric.key] : calculated[metric.key]) ?? [];
  const figuresByMetric = config.metrics.map((metric) => ({
    key: metric.key,
    figures: seriesFor(metric).filter((m) => matchesPeriod(m.period_type, periodType)),
  }));
  const dimensionFigures = figuresByMetric.flatMap((f) => f.figures);

  const metricKeys = new Set(config.metrics.map((m) => m.key));
  // v0.1: a valuation reading counts only if it describes THIS period
  // (lib/valuationPeriod). One that describes an earlier period is named
  // below as unavailable-for-this-period, with its own date.
  const valuationByPeriod = splitValuationByPeriod(
    valuationInsights.filter((i) => metricKeys.has(i.metric)),
    periodType,
    periodEnd,
  );
  const readings = [
    ...insights.filter((i) => metricKeys.has(i.metric) && i.period_type === periodType),
    ...valuationByPeriod.current,
  ];
  const outOfPeriod = valuationByPeriod.outOfPeriod;
  // Out-of-period readings are printed too (as dated history), so they
  // count as readings shown when asking whether their figures are loaded.
  const readMetrics = new Set([...readings, ...outOfPeriod].map((r) => r.metric));
  const readingWithoutFigures = figuresByMetric.some(
    (f) => f.figures.length === 0 && readMetrics.has(f.key),
  );

  // Each identified cause is named (final-review fix C1): missing figures
  // and unstamped figures are different statements and can both be true.
  //
  // Milestone 16.4 (F2): each row is read with the shared rowProvenance
  // rule, so a null or malformed `provenance_flags` is "unreadable", never
  // the clean `[]` the old `=== undefined` check let it become.
  const figureProvenances = combineProvenance(
    dimensionFigures.map((m) => rowProvenance(m.provenance_flags)),
  );
  //
  // Milestone 16.5 (H1): missing figures are combined with the figures'
  // own provenance through the shared rule, so a known warning on the
  // figures that ARE here survives a gap beside it (it used to be dropped
  // whenever anything in the dimension was unassessed).
  const missingFigures = dimensionFigures.length === 0 || readingWithoutFigures;
  const provenance: FigureProvenance =
    config.metrics.length === 0
      ? { assessed: true, flags: [] } // no figures required: nothing to disclose
      : combineProvenance([
          ...(missingFigures ? [notAssessed("missing_figures")] : []),
          figureProvenances,
        ]);
  const knownWarnings = flagsOf(provenance);

  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
          {module.label}
        </h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">
          {module.question}
        </p>
      </header>

      <EvidenceQualityBadge
        quality={quality}
        periodType={periodType}
        reasons={reasons}
      />

      <section className="card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base font-semibold text-slate-900">Evidencia</h2>
          <PeriodToggle />
        </div>
        <p className="mt-1.5 text-sm leading-6 text-slate-600">
          {config.rationale}
        </p>

        {config.pending && (
          <p className="mt-3 rounded-control bg-slate-50 p-3 text-xs leading-5 text-slate-600">
            {config.pending}
          </p>
        )}

        <ProvenanceNote
          provenance={provenance}
          subject="las cifras de esta dimensión"
          className="mt-3"
        />

        {config.metrics.length > 0 && (
          <div className="mt-4">
            {config.metrics.map((metric) => (
              <MetricEvidence
                key={metric.key}
                metricKey={metric.key}
                series={
                  (metric.source === "valuation"
                    ? valuation?.[metric.key]
                    : calculated[metric.key]) ?? []
                }
                periodType={periodType}
              />
            ))}
          </div>
        )}
      </section>

      <section className="card p-5">
        <h2 className="text-base font-semibold text-slate-900">
          Interpretación
        </h2>
        <p className="mt-1.5 text-sm leading-6 text-slate-600">
          Generada por reglas determinísticas a partir de las series de arriba.
          Describe lo que muestran; no recomienda nada.
        </p>

        {/* Both can show (M16.5, H1): a known warning is stated even when
            the rest of the dimension could not be assessed. */}
        {knownWarnings.length > 0 && (
          <p className="mt-3 rounded-control bg-amber-50 p-3 text-xs leading-5 text-amber-900">
            Al menos una de las series que sostienen esta lectura tiene una
            limitación de procedencia (ver arriba). La lectura no se recalculó
            ni se excluyó ninguna serie; se informa la limitación.
          </p>
        )}
        {!provenance.assessed && (
          <p className="mt-3 text-xs leading-5 text-slate-500">
            DealLens no tiene registro de la procedencia de{" "}
            {knownWarnings.length > 0 ? "parte de las series" : "las series"} que
            sostienen esta lectura, así que no se puede afirmar que esté libre
            de las limitaciones que hoy sí se informan.
          </p>
        )}

        {readings.length === 0 ? (
          <p className="mt-4 text-sm leading-6 text-slate-600">
            El motor no emitió ninguna lectura para estas series en este
            período.
          </p>
        ) : (
          <ul className="mt-4 space-y-4">
            {readings.map((reading) => (
              <li key={`${reading.topic}-${reading.end}`}>
                <p className="text-sm font-medium text-slate-900">
                  {reading.headline}
                </p>
                <p className="mt-1 text-sm leading-6 text-slate-600">
                  {reading.detail}
                </p>
              </li>
            ))}
          </ul>
        )}

        {outOfPeriod.length > 0 && (
          <ul className="mt-4 space-y-3" data-testid="valuation-out-of-period">
            {outOfPeriod.map((older) => (
              <li
                key={`older-${older.topic}-${older.end}`}
                className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-3"
              >
                <p className="text-sm font-medium text-slate-700">
                  {unavailableValuationCopy(older.metric, periodType)}
                </p>
                <p className="mt-1 text-xs leading-5 text-slate-500">
                  Dato histórico, no usado en esta lectura: el último disponible es del{" "}
                  {formatDate(older.end)} y describe otro período. {older.detail}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>

      <AssessmentPanel
        module={module.slug}
        value={entry?.assessment ?? null}
        notes={entry?.notes ?? ""}
        onChange={(value) => store.setAssessment(ticker, module.slug, value)}
        onNotes={(value) => store.setNotes(ticker, module.slug, value)}
        footnote="Se guarda solo, en este navegador. Todavía no hay cuentas: cambiar de dispositivo empieza de cero."
      />
    </div>
  );
}
