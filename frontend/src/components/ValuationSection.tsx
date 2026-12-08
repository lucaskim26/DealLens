import type { CalculatedByMetric, ValuationInsight, ValuationLevel } from "../types";
import { hasDerivedEvidence } from "../lib/derivations";
import {
  combineProvenance,
  seriesProvenance,
  type FigureProvenance,
} from "../lib/provenanceFlags";
import { ValuationInsightCard } from "./ValuationInsightCard";
import { DerivedLegend } from "./DerivedLegend";
import { readEvidence } from "../lib/readingGuards";
import { ProvenanceNote } from "./ProvenanceNote";
import { formatDate } from "../lib/format";
import {
  VALUATION_METRICS,
  splitValuationByPeriod,
  unavailableValuationCopy,
  valuationMetricLabel,
} from "../lib/valuationPeriod";

// Whether "high"/"low" reads as expensive or cheap depends on the metric:
// P/E and Price-to-Book are price/fundamental (high = rich), but FCF Yield
// is fundamental/price (high = cheap, like a bond yield) -- the same
// inversion src/context.py's _classify_valuation_level docstring warns
// about. Kept explicit and metric-aware here rather than treating "high"
// as uniformly "expensive", which would get FCF Yield backwards.
const CHEAP_RICH_DIRECTION: Partial<Record<string, Partial<Record<ValuationLevel, "rich" | "cheap">>>> = {
  pe_ratio: { high: "rich", low: "cheap" },
  price_to_book: { high: "rich", low: "cheap" },
  fcf_yield: { high: "cheap", low: "rich" },
};

// Only renders a one-line summary when every non-"fair" metric agrees on
// direction -- if they disagree, saying "trading cheap" would overclaim
// from a mixed picture, so the per-metric cards are left to speak for
// themselves instead of forcing a single verdict-like headline.
function summarizeDirection(insights: ValuationInsight[]): string | null {
  const directions = insights
    .map((i) => CHEAP_RICH_DIRECTION[i.metric]?.[i.level])
    .filter((d): d is "rich" | "cheap" => d !== undefined);

  if (directions.length === 0) return null;
  if (directions.every((d) => d === "cheap")) return "Cotiza barata respecto de su propia historia";
  if (directions.every((d) => d === "rich")) return "Cotiza cara respecto de su propia historia";
  return "Señales mixtas respecto de su propia historia";
}

export function ValuationSection({
  insights: allInsights,
  valuation,
  period,
}: {
  insights: ValuationInsight[];
  // v0.1: the period being read. Required, so no caller can forget it and
  // let a reading of another period speak for this one (lib/valuationPeriod).
  period: { type: "FY" | "Q"; end: string | null };
  // Milestone 16.2. The published valuation figures, which carry the
  // provenance flags the insights do not. Optional because its absence is
  // a real state -- a company with no market-data run has no valuation.json
  // -- and is reported as "not assessed", never as clean.
  valuation?: CalculatedByMetric | null;
}) {
  // Deliberately never returns null: a company without a market-data run
  // yet (AAPL/CVNA/KO today) should still read as a complete, intentional
  // page -- an explicit "not available" state, not a silent gap where this
  // whole section used to just be missing.
  const { current: insights, outOfPeriod } = splitValuationByPeriod(
    allInsights,
    period.type,
    period.end,
  );
  // Every expected metric without a reading of THIS period is said to be
  // unavailable, with its older reading (if any) named and dated.
  const unavailable = VALUATION_METRICS.filter(
    (metric) => !insights.some((i) => i.metric === metric),
  ).map((metric) => ({
    metric,
    older: outOfPeriod.find((i) => i.metric === metric) ?? null,
  }));
  const summary = insights.length > 0 ? summarizeDirection(insights) : null;

  // The section-level note covers the multiples on display as a group; each
  // card then repeats it for its own metric. Both, deliberately: the
  // summary line above speaks for all three together, so a reader who takes
  // only that away must still see the limitation.
  const perMetric = insights.map((i) => seriesProvenance(valuation?.[i.metric]));
  // The section names every cause its cards found (final-review fix C1).
  // M16.4: the shared combination rule (weaker answer wins, every cause kept).
  const sectionProvenance: FigureProvenance = combineProvenance(perMetric);

  return (
    <section className="mx-auto mt-12 max-w-5xl px-6">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-indigo-600">
        Contexto de valuación
      </h2>

      {allInsights.length === 0 ? (
        <p className="mt-2 text-sm text-slate-400">
          Por ahora no hay datos de valuación para esta empresa. Requieren una carga aparte de
          precios de mercado además de los fundamentals de la SEC, y su ausencia no afecta la
          lectura de calidad del negocio de arriba.
        </p>
      ) : (
        <>
          {summary ? (
            <p className="mt-1 text-lg font-medium text-slate-900">{summary}</p>
          ) : (
            insights.length === 0 && (
              <p className="mt-1 text-lg font-medium text-slate-900">
                Sin evidencia de valuación para este período
              </p>
            )
          )}
          <p className="mt-1 text-xs text-slate-400">
            Cómo se compara cada múltiplo de valuación contra la mediana de los últimos 3 años de
            la propia empresa: no es un parámetro universal, y se mantiene separado del veredicto
            de fundamentos de arriba.
          </p>
          {/* M16.5 (G3): an unreadable evidence series contributes nothing here
              instead of crashing `.some`; its card says it is unreadable. */}
          <DerivedLegend
            show={hasDerivedEvidence(insights.map((i) => ({ evidence: readEvidence(i.evidence) ?? [] })))}
            className="mt-2"
          />
          <ProvenanceNote
            provenance={sectionProvenance}
            subject="estos múltiplos"
            className="mt-3"
          />
          <div className="mt-4 grid grid-cols-1 gap-5 sm:grid-cols-3">
            {insights.map((insight) => (
              <ValuationInsightCard
                key={insight.topic}
                insight={insight}
                series={valuation?.[insight.metric]}
              />
            ))}
            {unavailable.map(({ metric, older }) => (
              <div
                key={`unavailable-${metric}`}
                data-testid={`valuation-unavailable-${metric}`}
                className="rounded-2xl border border-dashed border-slate-300 bg-slate-50 p-6"
              >
                <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                  {valuationMetricLabel(metric, period.type)}
                </h4>
                <p className="mt-3 text-sm font-medium text-slate-700">
                  {unavailableValuationCopy(metric, period.type)}
                </p>
                {older && (
                  <p className="mt-3 text-xs leading-5 text-slate-500">
                    Dato histórico, no usado en esta lectura: el último disponible es del{" "}
                    {formatDate(older.end)} y describe otro período. {older.detail}
                  </p>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
