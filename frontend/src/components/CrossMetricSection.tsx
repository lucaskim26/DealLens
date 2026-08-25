import type { CrossMetricInsight } from "../types";
import { CROSS_METRIC_KIND_LABEL, CROSS_METRIC_KIND_STYLES, isValuationInsight } from "../lib/signalStyles";
import { formatTopicLabel } from "../lib/format";

function signalLabelOf(item: CrossMetricInsight["primary"]): string {
  return isValuationInsight(item) ? item.level : item.signal;
}

function CrossMetricCard({ insight }: { insight: CrossMetricInsight }) {
  const style = CROSS_METRIC_KIND_STYLES[insight.kind];

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex items-center justify-between gap-3">
        <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${style.text} ${style.bg} ${style.border}`}>
          {CROSS_METRIC_KIND_LABEL[insight.kind]}
        </span>
      </div>
      <p className="mt-2.5 text-base font-medium text-slate-900">{insight.headline}</p>
      <div className="mt-4 space-y-1.5 border-t border-slate-100 pt-3 text-xs text-slate-500">
        <p>
          <span className="font-medium text-slate-600">{formatTopicLabel(insight.primary.topic)}</span>
          {" "}({signalLabelOf(insight.primary)}) &mdash; {insight.primary.headline}
        </p>
        <p>
          <span className="font-medium text-slate-600">{formatTopicLabel(insight.secondary.topic)}</span>
          {" "}({signalLabelOf(insight.secondary)}) &mdash; {insight.secondary.headline}
        </p>
      </div>
    </div>
  );
}

// Milestone 14: unlike ValuationSection, this section renders NOTHING --
// not even an empty state -- when there are no relationships. Absence of
// a CrossMetricInsight isn't missing evidence (that's what EvidenceGap/
// Read's caveats communicate); it's "nothing notable co-occurred this
// period," which doesn't need its own card to announce.
export function CrossMetricSection({ insights }: { insights: CrossMetricInsight[] }) {
  if (insights.length === 0) return null;

  return (
    <section className="mx-auto mt-10 max-w-5xl px-6">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Connected Signals</h2>
      <p className="mt-1 text-xs text-slate-400">
        Observable relationships between independently-computed signals &mdash; not a cause, not a
        recommendation.
      </p>

      <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
        {insights.map((insight) => (
          <CrossMetricCard key={`${insight.relationship}-${insight.kind}`} insight={insight} />
        ))}
      </div>
    </section>
  );
}
