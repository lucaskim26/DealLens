import type { ValuationInsight } from "../types";
import { VALUATION_LEVEL_HEX, VALUATION_LEVEL_STYLES } from "../lib/signalStyles";
import { formatTopicLabel } from "../lib/format";
import { TrendSparkline } from "./TrendSparkline";
import { GlossaryNote } from "./GlossaryNote";
import { DerivedQuarterNote } from "./DerivedQuarterNote";

export function ValuationInsightCard({ insight }: { insight: ValuationInsight }) {
  const style = VALUATION_LEVEL_STYLES[insight.level];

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
      <GlossaryNote metric={insight.metric} />
    </div>
  );
}
