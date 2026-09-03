import type { Insight } from "../types";
import { hasDerivedEvidence } from "../lib/derivations";
import { InsightCard } from "./InsightCard";
import { DerivedLegend } from "./DerivedLegend";

export function InsightDetails({ insights }: { insights: Insight[] }) {
  if (insights.length === 0) return null;

  return (
    <section className="mx-auto mt-12 max-w-5xl px-6">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
        Detalle de las señales
      </h2>
      <DerivedLegend show={hasDerivedEvidence(insights)} className="mt-1.5" />
      <div className="mt-4 grid grid-cols-1 gap-5 sm:grid-cols-3">
        {insights.map((insight) => (
          <InsightCard key={insight.topic} insight={insight} />
        ))}
      </div>
    </section>
  );
}
