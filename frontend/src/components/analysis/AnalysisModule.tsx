import type { AnalysisModule as ModuleDefinition } from "../../lib/modules";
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
import { collectFlags, type FigureProvenance } from "../../lib/provenanceFlags";
import { ProvenanceNote } from "../ProvenanceNote";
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
}: {
  ticker: string;
  module: ModuleDefinition;
  calculated: CalculatedByMetric;
  valuation: CalculatedByMetric | null;
  insights: Insight[];
  valuationInsights: ValuationInsight[];
  periodType: "FY" | "Q";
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
  const seriesFor = (metric: { key: string; source: string }) =>
    (metric.source === "valuation" ? valuation?.[metric.key] : calculated[metric.key]) ?? [];
  const dimensionFigures = config.metrics.flatMap((metric) =>
    seriesFor(metric).filter((m) => m.period_type === periodType),
  );
  const provenance: FigureProvenance =
    dimensionFigures.length === 0
      ? { assessed: true, flags: [] }
      : dimensionFigures.some((m) => m.provenance_flags === undefined)
        ? { assessed: false }
        : {
            assessed: true,
            flags: collectFlags(dimensionFigures.map((m) => m.provenance_flags)),
          };

  const metricKeys = new Set(config.metrics.map((m) => m.key));
  const readings = [...insights, ...valuationInsights].filter(
    (i) => metricKeys.has(i.metric) && i.period_type === periodType,
  );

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

        {provenance.assessed && provenance.flags.length > 0 && (
          <p className="mt-3 rounded-control bg-amber-50 p-3 text-xs leading-5 text-amber-900">
            Al menos una de las series que sostienen esta lectura tiene una
            limitación de procedencia (ver arriba). La lectura no se recalculó
            ni se excluyó ninguna serie; se informa la limitación.
          </p>
        )}
        {!provenance.assessed && (
          <p className="mt-3 text-xs leading-5 text-slate-500">
            DealLens no tiene registro de la procedencia de las series que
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
