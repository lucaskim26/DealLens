import type { CalculatedMetric, ValuationInsight } from "../types";
import { VALUATION_LEVEL_HEX, VALUATION_LEVEL_STYLES } from "../lib/signalStyles";
import { formatTopicLabel } from "../lib/format";
import { seriesProvenance } from "../lib/provenanceFlags";
import { TrendSparkline } from "./TrendSparkline";
import { GlossaryNote } from "./GlossaryNote";
import { DerivedQuarterNote } from "./DerivedQuarterNote";
import { ProvenanceNote } from "./ProvenanceNote";
import {
  UNREADABLE_EVIDENCE_COPY,
  UNREADABLE_HEX,
  UNREADABLE_MARK,
  UNREADABLE_STYLE,
  readEvidence,
  readValuationLevel,
} from "../lib/readingGuards";

export function ValuationInsightCard({
  insight,
  series,
}: {
  insight: ValuationInsight;
  // Milestone 16.2. This metric's own published figures, so the card can
  // disclose a limitation carried by the evidence it draws. The insight
  // itself cannot say: valuation_insights.json records each figure's
  // value and whether it was derived, not its provenance flags.
  //
  // Optional, and its absence means NOT ASSESSED rather than clean -- the
  // card is reachable from a render that has no valuation.json loaded.
  series?: CalculatedMetric[];
}) {
  // M16.4 (F3): an unknown or missing level used to make `style` undefined
  // and crash on `style.text`. It now renders a neutral "No interpretable"
  // badge -- never the colour of a real level.
  const level = readValuationLevel(insight.level);
  const style = level === null ? UNREADABLE_STYLE : VALUATION_LEVEL_STYLES[level];
  // The whole series, not the latest figure: this card's reading compares a
  // multiple against the median of the company's own trailing history, so
  // every period in the sparkline is evidence for it.
  const provenance = seriesProvenance(series);
  // M16.5 (G3): the evidence is validated before it reaches TrendSparkline
  // (`.map`) and DerivedQuarterNote (`.filter`). An unreadable series is
  // SAID to be unreadable -- not drawn as an empty sparkline, which would
  // look like a valid series with no points.
  const evidence = readEvidence(insight.evidence);
  // The heading crashed the same way on a missing topic (formatTopicLabel
  // splits it); fall back to the metric's own key, then to a plain word.
  const heading =
    typeof insight.topic === "string" && insight.topic.length > 0
      ? formatTopicLabel(insight.topic)
      : typeof insight.metric === "string" && insight.metric.length > 0
        ? formatTopicLabel(insight.metric)
        : "Múltiplo";

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex items-center justify-between gap-3">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
          {heading}
        </h4>
        <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${style.text} ${style.bg} ${style.border}`}>
          {level === null && (
            <span aria-hidden="true" className="mr-1 not-italic">{UNREADABLE_MARK}</span>
          )}
          {style.label}
        </span>
      </div>
      <p className="mt-2.5 text-base font-medium text-slate-900">{insight.headline}</p>
      <p className="mt-1 text-xs text-slate-400">{insight.detail}</p>
      {evidence === null ? (
        <p
          className="mt-4 rounded-control border border-dashed border-slate-300 p-3 text-xs leading-5 text-slate-500"
          data-testid="evidence-unreadable"
        >
          {UNREADABLE_EVIDENCE_COPY}
        </p>
      ) : (
        <>
          <div className="mt-4">
            <TrendSparkline evidence={evidence} color={level === null ? UNREADABLE_HEX : VALUATION_LEVEL_HEX[level]} />
          </div>
          <DerivedQuarterNote evidence={evidence} />
        </>
      )}
      <ProvenanceNote
        provenance={provenance}
        subject="los múltiplos de esta tarjeta"
        tone="inline"
        className="mt-2"
      />
      <GlossaryNote metric={insight.metric} />
    </div>
  );
}
