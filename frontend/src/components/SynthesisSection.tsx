import type {
  BusinessQualityRead,
  CalculatedByMetric,
  DealLensRead,
  SynthesisResult,
  ValuationRead,
} from "../types";
import { businessQualityStyle, VALUATION_DIRECTION_STYLES } from "../lib/signalStyles";
import { formatDate, BUSINESS_QUALITY_LABEL, VALUATION_DIRECTION_LABEL } from "../lib/format";
import { METRIC_LABEL } from "../lib/metricLabels";
import { valuationMetricLabel } from "../lib/valuationPeriod";
import {
  contributingValuationMetrics,
  readStringList,
  resolveValuationDisclosure,
  type AggregateDisclosure,
} from "../lib/provenanceFlags";
import { AggregateProvenanceNote } from "./ProvenanceNote";
import {
  UNREADABLE_CAVEATS_COPY,
  UNREADABLE_MARK,
  UNREADABLE_READING_COPY,
  UNREADABLE_STYLE,
  readBusinessQuality,
  readCoverage,
  readValuationDirection,
} from "../lib/readingGuards";

/** "Basado en N de M <unit> disponibles", or nothing when the pair is not
 * a valid coverage -- never "undefined de 3" (M16.4, F3) and never "5 de 3"
 * (M16.5). */
function CoverageLine({ available, expected, unit }: { available: unknown; expected: unknown; unit: string }) {
  const c = readCoverage(available, expected);
  if (c === null) return null;
  return (
    <p className="mt-2 text-xs text-slate-400">
      Basado en {c.available} de {c.expected} {unit} disponibles
    </p>
  );
}

/** The value line for a reading whose categorical field could not be read:
 * says so, and draws no conclusion (Milestone 16.4, F3). */
function UnreadableReading({ testId }: { testId: string }) {
  return (
    <>
      {/* M16.5: a dashed outline, italics and a "?" mark, so it cannot be
          mistaken for the valid slate "En línea" by colour alone. */}
      <p
        className={`mt-2 inline-flex items-center gap-2 rounded-control border px-2.5 py-1 text-lg font-semibold ${UNREADABLE_STYLE.border} ${UNREADABLE_STYLE.text}`}
        data-testid={testId}
      >
        <span aria-hidden="true" className="not-italic">{UNREADABLE_MARK}</span>
        {UNREADABLE_STYLE.label}
      </p>
      <p className="mt-1 text-xs leading-5 text-slate-500">{UNREADABLE_READING_COPY}</p>
    </>
  );
}

function BusinessQualityCard({ businessQuality }: { businessQuality: BusinessQualityRead | null }) {
  if (!businessQuality) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Calidad del negocio</h3>
        <p className="mt-3 text-lg font-medium text-slate-400">Evidencia insuficiente sobre el negocio</p>
      </div>
    );
  }

  // M16.4 (F3): businessQualityStyle falls back to the "mixed" amber for an
  // unknown value, and the label table returns undefined -- together, an
  // empty amber line that reads like "Mixta". Validate first.
  const quality = readBusinessQuality(businessQuality.quality);

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Calidad del negocio</h3>
      {quality === null ? (
        <UnreadableReading testId="business-quality-unreadable" />
      ) : (
        <p className={`mt-2 text-2xl font-semibold ${businessQualityStyle(quality).text}`}>
          {BUSINESS_QUALITY_LABEL[quality]}
        </p>
      )}
      <CoverageLine
        available={businessQuality.dimensions_available}
        expected={businessQuality.dimensions_expected}
        unit="dimensiones"
      />
    </div>
  );
}

// v0.1: the readings the engine left out of this period's valuation
// because they describe an earlier period (src/synthesis.py
// split_by_period). Named with their own date so a reader never wonders
// where the P/E went -- and never mistakes it for a current figure.
function OutOfPeriodNote({ items, periodType }: { items: unknown; periodType: "FY" | "Q" }) {
  if (!Array.isArray(items) || items.length === 0) return null;
  const valid = items.filter(
    (o): o is { metric: string; end: string } =>
      typeof o?.metric === "string" && typeof o?.end === "string",
  );
  if (valid.length === 0) return null;
  return (
    <p className="mt-2 text-xs leading-5 text-slate-500" data-testid="valuation-out-of-period-note">
      No se usa{valid.length > 1 ? "n" : ""} en esta lectura por describir otro período:{" "}
      {valid
        .map((o) => `${valuationMetricLabel(o.metric, periodType)} (último dato del ${formatDate(o.end)})`)
        .join(", ")}
      .
    </p>
  );
}

function ValuationCard({
  valuation,
  disclosure,
  outOfPeriod,
  periodType,
}: {
  outOfPeriod?: unknown;
  periodType: "FY" | "Q";
  valuation: ValuationRead | null;
  // Milestone 16.2. Which of the metrics behind this reading carry a
  // provenance limitation, and whether every one of them was assessed. An
  // incomplete disclosure is never rendered as "none".
  disclosure: AggregateDisclosure;
}) {
  if (!valuation) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Valuación</h3>
        <p className="mt-3 text-lg font-medium text-slate-400">Evidencia de valuación insuficiente</p>
        <OutOfPeriodNote items={outOfPeriod} periodType={periodType} />
      </div>
    );
  }

  // M16.4 (F3): an unknown or missing direction used to make `style`
  // undefined and crash on `style.text`. It now renders as unreadable --
  // no colour or label of a real reading is borrowed for it. The coverage
  // line and the provenance disclosure below are independent of the
  // direction and are still shown when they are valid.
  const direction = readValuationDirection(valuation.direction);

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Valuación</h3>
      {direction === null ? (
        <UnreadableReading testId="valuation-direction-unreadable" />
      ) : (
        <p className={`mt-2 text-2xl font-semibold ${VALUATION_DIRECTION_STYLES[direction].text}`}>
          {VALUATION_DIRECTION_LABEL[direction]}
        </p>
      )}
      {/* The coverage line and the disclosure sit together on purpose: a
          reader who learns this reading rests on 3 of 3 metrics must learn
          in the same breath that one of those three carries a limitation.
          The count is unchanged -- nothing was excluded. */}
      <CoverageLine
        available={valuation.metrics_available}
        expected={valuation.metrics_expected}
        unit="métricas"
      />
      <AggregateProvenanceNote
        disclosedMetrics={disclosure.flagged}
        complete={disclosure.complete}
        reasons={disclosure.reasons}
        labelFor={(m) => METRIC_LABEL[m] ?? m}
        className="mt-2"
      />
      <OutOfPeriodNote items={outOfPeriod} periodType={periodType} />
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
//
// Milestone 16.5 (G2): `caveats` is validated with the shared string-list
// rule before any `.length` or `.map`. A missing, null, non-array or
// malformed value used to crash the page; it now says the caveats could
// not be read. It never renders as "no caveats", which is what a fully
// covered period looks like.
function CaveatsDisclosure({ read }: { read: DealLensRead | null }) {
  if (!read) return null;
  const caveats = readStringList((read as { caveats?: unknown }).caveats);
  if (caveats === null) {
    return (
      <p
        className="mt-4 rounded-2xl border border-dashed border-slate-300 bg-white p-5 text-xs leading-5 text-slate-500"
        data-testid="caveats-unreadable"
      >
        {UNREADABLE_CAVEATS_COPY}
      </p>
    );
  }
  if (caveats.length === 0) return null;

  return (
    <details className="mt-4 rounded-2xl border border-slate-200 bg-white p-5 text-sm shadow-sm">
      <summary className="cursor-pointer select-none font-medium text-slate-500 hover:text-slate-700">
        Salvedades sobre la evidencia ({caveats.length})
      </summary>
      <ul className="mt-3 space-y-2">
        {caveats.map((caveat, i) => (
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
  // Milestone 16.2. The published valuation figures, read together with the
  // reading's own `disclosed_metrics` PER CONTRIBUTING METRIC -- see
  // resolveValuationDisclosure for the precedence. Absent means no figures
  // were loaded: missing data, which the record may still speak for, and
  // not the same thing as figures that were never assessed.
  valuation?: CalculatedByMetric | null;
  periodType?: "FY" | "Q";
}) {
  if (!synthesis) return null;

  // Disclosure only: which metrics count in the reading is the backend's
  // decision (`missing_metrics`) and is not re-derived here. With no
  // reading there is nothing to disclose; ValuationCard says so itself.
  // The reading is published JSON and may be malformed; the guard reads it
  // as untrusted and never throws (final-review fix R1).
  const { metrics: contributing, listVerified, issues } = synthesis.valuation
    ? contributingValuationMetrics(synthesis.valuation)
    : { metrics: [], listVerified: true, issues: [] };
  const disclosure = resolveValuationDisclosure({
    contributing,
    listVerified,
    listIssues: issues,
    valuation,
    periodType,
    recorded: synthesis.valuation?.disclosed_metrics,
  });

  return (
    <section className="mx-auto mt-10 max-w-5xl px-6">
      {/* Neutral slate heading, not either axis's own color -- this
          section bridges both, it doesn't belong to one of them. */}
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
        Calidad del negocio &times; Valuación
      </h2>
      {typeof synthesis.label === "string" && synthesis.label.length > 0 && (
        <p className="mt-1 text-base font-medium text-slate-700">{synthesis.label}</p>
      )}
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
          disclosure={disclosure}
          outOfPeriod={(synthesis as { out_of_period_valuation?: unknown }).out_of_period_valuation}
          periodType={periodType ?? synthesis.period_type}
        />
      </div>

      <CaveatsDisclosure read={read} />
    </section>
  );
}
