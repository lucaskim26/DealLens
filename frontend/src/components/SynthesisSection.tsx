import type {
  BusinessQualityRead,
  CalculatedByMetric,
  DealLensRead,
  SynthesisResult,
  ValuationRead,
} from "../types";
import { businessQualityStyle, VALUATION_DIRECTION_STYLES } from "../lib/signalStyles";
import { BUSINESS_QUALITY_LABEL, VALUATION_DIRECTION_LABEL } from "../lib/format";
import { METRIC_LABEL } from "../lib/metricLabels";
import { flaggedValuationMetrics } from "../lib/provenanceFlags";
import { AggregateProvenanceNote } from "./ProvenanceNote";

function BusinessQualityCard({ businessQuality }: { businessQuality: BusinessQualityRead | null }) {
  if (!businessQuality) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Calidad del negocio</h3>
        <p className="mt-3 text-lg font-medium text-slate-400">Evidencia insuficiente sobre el negocio</p>
      </div>
    );
  }

  const style = businessQualityStyle(businessQuality.quality);

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Calidad del negocio</h3>
      <p className={`mt-2 text-2xl font-semibold ${style.text}`}>
        {BUSINESS_QUALITY_LABEL[businessQuality.quality]}
      </p>
      <p className="mt-2 text-xs text-slate-400">
        Basado en {businessQuality.dimensions_available} de {businessQuality.dimensions_expected} dimensiones disponibles
      </p>
    </div>
  );
}

function ValuationCard({
  valuation,
  disclosedMetrics,
}: {
  valuation: ValuationRead | null;
  // Milestone 16.2. Which of the metrics behind this reading carry a
  // provenance limitation. `null`/`undefined` is NOT ASSESSED and says so;
  // it is never rendered as "none".
  disclosedMetrics: string[] | null | undefined;
}) {
  if (!valuation) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Valuación</h3>
        <p className="mt-3 text-lg font-medium text-slate-400">Evidencia de valuación insuficiente</p>
      </div>
    );
  }

  const style = VALUATION_DIRECTION_STYLES[valuation.direction];

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Valuación</h3>
      <p className={`mt-2 text-2xl font-semibold ${style.text}`}>
        {VALUATION_DIRECTION_LABEL[valuation.direction]}
      </p>
      {/* The coverage line and the disclosure sit together on purpose: a
          reader who learns this reading rests on 3 of 3 metrics must learn
          in the same breath that one of those three carries a limitation.
          The count is unchanged -- nothing was excluded. */}
      <p className="mt-2 text-xs text-slate-400">
        Basado en {valuation.metrics_available} de {valuation.metrics_expected} métricas disponibles
      </p>
      <AggregateProvenanceNote
        disclosedMetrics={disclosedMetrics}
        labelFor={(m) => METRIC_LABEL[m] ?? m}
        className="mt-2"
      />
    </div>
  );
}

// Milestone 14: DealLensRead's own contribution beyond synthesis.label
// (already shown above) is its evidence caveats -- a quiet, collapsed-by-
// default disclosure, same shell as VerdictBasis/GlossaryNote (native
// <details>, no extra JS state). Renders nothing at all when there are no
// caveats, so a fully-covered period (MELI, AAPL today) looks identical
// to before this existed. `read.evidence_status` is deliberately never
// rendered here -- it restates the same coverage numbers the two cards
// above already show.
function CaveatsDisclosure({ read }: { read: DealLensRead | null }) {
  if (!read || read.caveats.length === 0) return null;

  return (
    <details className="mt-4 rounded-2xl border border-slate-200 bg-white p-5 text-sm shadow-sm">
      <summary className="cursor-pointer select-none font-medium text-slate-500 hover:text-slate-700">
        Salvedades sobre la evidencia ({read.caveats.length})
      </summary>
      <ul className="mt-3 space-y-2">
        {read.caveats.map((caveat, i) => (
          <li key={i} className="border-l-2 border-slate-200 pl-3 text-xs leading-relaxed text-slate-500">
            {caveat}
          </li>
        ))}
      </ul>
    </details>
  );
}

export function SynthesisSection({
  synthesis,
  read,
  valuation,
  periodType,
}: {
  synthesis: SynthesisResult | null;
  read: DealLensRead | null;
  // Milestone 16.2. The published valuation figures. Preferred over the
  // reading's own `disclosed_metrics` when present, because this screen has
  // the figures themselves and so does not depend on the synthesis artifact
  // having been regenerated. Falls back to the recorded field, and to "not
  // assessed" when neither is available.
  valuation?: CalculatedByMetric | null;
  periodType?: "FY" | "Q";
}) {
  if (!synthesis) return null;

  const fromFigures =
    valuation && periodType
      ? flaggedValuationMetrics(valuation, periodType)
      : undefined;
  const disclosedMetrics =
    fromFigures ?? synthesis.valuation?.disclosed_metrics;

  return (
    <section className="mx-auto mt-10 max-w-5xl px-6">
      {/* Neutral slate heading, not either axis's own color -- this
          section bridges both, it doesn't belong to one of them. */}
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
        Calidad del negocio &times; Valuación
      </h2>
      <p className="mt-1 text-base font-medium text-slate-700">{synthesis.label}</p>
      <p className="mt-1 text-xs text-slate-400">
        Una comparación descriptiva de dos dimensiones independientes, evaluadas por separado:
        no es una recomendación ni un puntaje combinado.
      </p>

      <div className="mt-4 grid grid-cols-1 items-center gap-4 sm:grid-cols-[1fr_auto_1fr]">
        <BusinessQualityCard businessQuality={synthesis.business_quality} />
        <span className="hidden text-center text-2xl font-light text-slate-300 sm:block" aria-hidden="true">
          &times;
        </span>
        <ValuationCard
          valuation={synthesis.valuation}
          disclosedMetrics={disclosedMetrics}
        />
      </div>

      <CaveatsDisclosure read={read} />
    </section>
  );
}
