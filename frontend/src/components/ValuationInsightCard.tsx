import type { CalculatedMetric, ValuationInsight } from "../types";
import { VALUATION_LEVEL_HEX, VALUATION_LEVEL_STYLES } from "../lib/signalStyles";
import { formatTopicLabel } from "../lib/format";
import { seriesProvenance } from "../lib/provenanceFlags";
import { TrendSparkline } from "./TrendSparkline";
import { GlossaryNote } from "./GlossaryNote";
import { DerivedQuarterNote } from "./DerivedQuarterNote";
import { ProvenanceNote } from "./ProvenanceNote";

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
  const style = VALUATION_LEVEL_STYLES[insight.level];
  // The whole series, not the latest figure: this card's reading compares a
  // multiple against the median of the company's own trailing history, so
  // every period in the sparkline is evidence for it.
  const provenance = seriesProvenance(series);

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex items-center justify-between gap-3">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-400">
          {formatTopicLabel(insight.topic)}
        </h4>
        <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${style.text} ${style.bg} ${style.border}`}>
          {style.label}
        </span>
      </div>
      <p className="mt-2.5 text-base font-medium text-slate-900">{insight.headline}</p>
      <p className="mt-1 text-xs text-slate-400">{insight.detail}</p>
      <div className="mt-4">
        <TrendSparkline evidence={insight.evidence} color={VALUATION_LEVEL_HEX[insight.level]} />
      </div>
      <DerivedQuarterNote evidence={insight.evidence} />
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
