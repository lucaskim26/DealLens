import type { ValuationInsight, ValuationLevel } from "../types";
import { ValuationInsightCard } from "./ValuationInsightCard";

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
  if (directions.every((d) => d === "cheap")) return "Trading cheap relative to its own trailing history";
  if (directions.every((d) => d === "rich")) return "Trading rich relative to its own trailing history";
  return "Mixed signals relative to its own trailing history";
}

export function ValuationSection({ insights }: { insights: ValuationInsight[] }) {
  // Deliberately never returns null: a company without a market-data run
  // yet (AAPL/CVNA/KO today) should still read as a complete, intentional
  // page -- an explicit "not available" state, not a silent gap where this
  // whole section used to just be missing.
  const summary = insights.length > 0 ? summarizeDirection(insights) : null;

  return (
    <section className="mx-auto mt-12 max-w-5xl px-6">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-indigo-600">
        Valuation Context
      </h2>

      {insights.length === 0 ? (
        <p className="mt-2 text-sm text-slate-400">
          Valuation data is not currently available for this company. This requires a separate
          market-price data run in addition to SEC fundamentals, and does not affect the Business
          Quality read above.
        </p>
      ) : (
        <>
          {summary && <p className="mt-1 text-lg font-medium text-slate-900">{summary}</p>}
          <p className="mt-1 text-xs text-slate-400">
            How each valuation multiple compares to this company's own 3-year trailing median --
            not a universal benchmark, and kept separate from the Fundamentals verdict above.
          </p>
          <div className="mt-4 grid grid-cols-1 gap-5 sm:grid-cols-3">
            {insights.map((insight) => (
              <ValuationInsightCard key={insight.topic} insight={insight} />
            ))}
          </div>
        </>
      )}
    </section>
  );
}
