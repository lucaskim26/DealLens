import type { InsightEvidence } from "../types";
import { useDealLensData } from "../data/DealLensDataContext";
import { derivationsForEvidence } from "../lib/derivations";
import { formatDate } from "../lib/format";
import { DERIVED_PERIODS_LABEL, derivedLegendClasses } from "../lib/derivedStyles";
import { DerivationPopover } from "./DerivationPopover";

// Milestone 15.8: the per-card legend, and the entry point to tier 2.
//
// Renders NOTHING when a card's window contains no derived quarters, so the
// note always refers to something actually on screen -- a blanket "some data
// may be derived" on every card would be the generic disclaimer this design
// set out to avoid.
//
// One trigger per derived period rather than one for the whole card: the
// popover has to explain a specific quarter's arithmetic, and a card whose
// window holds two derived quarters has two different explanations.
export function DerivedQuarterNote({ evidence }: { evidence: InsightEvidence[] }) {
  const { state } = useDealLensData();
  const derived = evidence.filter((e) => e.derived);
  if (derived.length === 0) return null;

  // Fundamentals metrics live in calculated.json, valuation multiples in
  // valuation.json -- and this component renders on BOTH kinds of card, so
  // searching only the first left every valuation card reporting its detail
  // as unavailable. The key spaces are disjoint (pe_ratio / fcf_yield /
  // price_to_book appear in one, margins and free_cash_flow in the other),
  // so a shallow merge cannot shadow anything.
  const calculated =
    state.status === "ready" ? { ...state.data.calculated, ...(state.data.valuation ?? {}) } : {};
  const index = state.status === "ready" ? state.data.derivations : null;

  return (
    // No ring glyph and no explanation of the mark here: DerivedLegend says
    // both once per section. Repeating them on every card would put the same
    // sentence on screen nine times over.
    <p className={`mt-2 ${derivedLegendClasses}`}>
      <span>
        {DERIVED_PERIODS_LABEL}:{" "}
        {derived.map((e, i) => {
          const entries = derivationsForEvidence(index, calculated, e);
          // "Q2 2022" rather than "30/06/2022". Shorter, and it names the
          // thing being derived -- a quarter -- instead of a day. A long
          // valuation window can hold seven of these, and dates would run
          // the note to three lines, inflating every card in the row.
          // Falls back to the date when the derivation could not be
          // resolved, so an unexplainable period is still listed.
          const first = entries[0];
          const text = first ? `${first.fiscal_period} ${first.fiscal_year}` : formatDate(e.end);
          return (
            <span key={e.end}>
              {i > 0 && ", "}
              <DerivationPopover label={text} entries={entries}>
                {text}
              </DerivationPopover>
            </span>
          );
        })}
      </span>
    </p>
  );
}
