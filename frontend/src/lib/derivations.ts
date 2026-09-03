import { operandPeriodLabel } from "./derivedStyles";
import type {
  CalculatedByMetric,
  CalculationInput,
  DerivationEntry,
  DerivationIndex,
  DerivationOperand,
  InsightEvidence,
} from "../types";

// Milestone 15.8. Looking up the arithmetic behind a derived number.
//
// The chain, all of it from data already on the client:
//
//   a rendered CalculatedMetric
//     -> its `inputs`, each carrying `derived`
//       -> for a derived input, derivationKey(input) into derivations.json
//         -> the method and both operands, with accession numbers
//
// Nothing is recomputed in the browser and no second request is made. The
// key format is duplicated from sync_data.py's `derivation_key`; the backend
// has a test asserting it matches the CalculationInput identity triple, and
// keyFor below is the only place this side constructs it.

/** `${metric}|${period_type}|${end}` -- must match sync_data.derivation_key. */
export function derivationKey(metric: string, periodType: string, end: string): string {
  return `${metric}|${periodType}|${end}`;
}

export function keyFor(input: Pick<CalculationInput, "metric" | "period_type" | "end">): string {
  return derivationKey(input.metric, input.period_type, input.end);
}

/** Both operands by role. Returns null if the entry is malformed rather than
 *  rendering half an equation. */
export function operandsByRole(
  entry: DerivationEntry,
): { minuend: DerivationOperand; subtrahend: DerivationOperand } | null {
  const minuend = entry.operands.find((o) => o.role === "minuend");
  const subtrahend = entry.operands.find((o) => o.role === "subtrahend");
  if (!minuend || !subtrahend) return null;
  return { minuend, subtrahend };
}

/**
 * The derivation behind one input, or null when it cannot be shown.
 *
 * Null has three distinct causes and the caller must treat them the same
 * way -- say the provenance is unavailable, never omit the marker:
 *
 *   1. derivations.json was not fetched (not synced yet, or a failed load).
 *   2. The index has no entry for this fact.
 *   3. The entry's value disagrees with the number on screen.
 *
 * (3) is the one worth being strict about. A derivations.json left over from
 * an earlier pipeline run would still resolve, and would then explain a
 * DIFFERENT number than the one the reader is looking at -- arithmetic that
 * looks authoritative and is wrong. That is a worse failure than showing
 * nothing, so a mismatch is treated as no provenance at all.
 */
export function derivationFor(
  index: DerivationIndex | null,
  input: Pick<CalculationInput, "metric" | "period_type" | "end" | "value">,
): DerivationEntry | null {
  if (!index) return null;
  const entry = index.by_fact[keyFor(input)];
  if (!entry) return null;
  // Exact equality is correct here: both sides originate from the same
  // backend float, serialized once. Any difference means different runs.
  if (entry.value !== input.value) return null;
  return entry;
}

/** Every derivation behind a calculated metric -- a quarterly Free Cash Flow
 *  has two (operating cash flow and capital expenditures), each with its own
 *  arithmetic, so the popover explains both rather than picking one. */
export function derivationsForInputs(
  index: DerivationIndex | null,
  inputs: CalculationInput[],
): DerivationEntry[] {
  if (!index) return [];
  return inputs
    .filter((i) => i.derived)
    .map((i) => derivationFor(index, i))
    .filter((e): e is DerivationEntry => e !== null);
}

/** True when any input was derived. Drives the MARKER, and deliberately does
 *  not consult the index: a number is derived because the pipeline says so,
 *  not because its explanation happens to be loadable. */
export function hasDerivedInput(inputs: CalculationInput[]): boolean {
  return inputs.some((i) => i.derived);
}

/** The SEC filing an operand came from. CIK comes from company.json, so the
 *  caller passes it rather than this module knowing about company state. */
export function filingUrl(cik: number | string, accessionNumber: string): string {
  const bare = accessionNumber.replace(/-/g, "");
  return `https://www.sec.gov/Archives/edgar/data/${cik}/${bare}/${accessionNumber}-index.htm`;
}


/**
 * The derivations behind one InsightEvidence point.
 *
 * Evidence CANNOT be looked up directly, and this is the trap worth naming:
 * `InsightEvidence.metric` is a CALCULATED metric ("free_cash_flow"), while
 * derivations.json is keyed by NORMALIZED facts ("cash_flow_from_operations",
 * "capital_expenditures"). Passing evidence straight to derivationsForInputs
 * finds nothing and silently reports every quarter as unexplainable.
 *
 * The real chain has a hop in the middle:
 *
 *   evidence -> the CalculatedMetric at the same (metric, period_type, end)
 *            -> its inputs, the ones flagged derived
 *            -> derivations.json
 *
 * A quarterly Free Cash Flow therefore yields TWO entries -- operating cash
 * flow and capital expenditures -- because both were reconstructed, and
 * explaining only one would leave the subtraction looking unbalanced.
 */
export function derivationsForEvidence(
  index: DerivationIndex | null,
  calculated: CalculatedByMetric,
  evidence: Pick<InsightEvidence, "metric" | "period_type" | "end">,
): DerivationEntry[] {
  if (!index) return [];
  const metric = (calculated[evidence.metric] ?? []).find(
    (m) => m.period_type === evidence.period_type && m.end === evidence.end,
  );
  if (!metric) return [];
  return derivationsForInputs(index, metric.inputs);
}

/** Every derived quarter inside one insight's evidence window, newest last. */
export function derivationsForWindow(
  index: DerivationIndex | null,
  calculated: CalculatedByMetric,
  evidence: InsightEvidence[],
): DerivationEntry[] {
  const seen = new Set<string>();
  const out: DerivationEntry[] = [];
  for (const e of evidence) {
    if (!e.derived) continue;
    for (const entry of derivationsForEvidence(index, calculated, e)) {
      const k = keyFor(entry);
      if (seen.has(k)) continue; // one metric can back several evidence points
      seen.add(k);
      out.push(entry);
    }
  }
  return out;
}

/**
 * The arithmetic as one line of plain text: "Q2 = H1 64.088 - Q1 32.226".
 *
 * Plain text, not JSX, because MetricsTable needs it inside a `title`
 * attribute -- see that component for why a positioned popover cannot live
 * in a horizontally scrolling table.
 */
export function derivationSentence(
  entry: DerivationEntry,
  format: (value: number) => string,
): string {
  const ops = operandsByRole(entry);
  if (!ops) return "";
  const { minuend, subtrahend } = ops;
  const period = (o: DerivationOperand) => operandPeriodLabel(o.period_type, o.fiscal_period);
  return (
    `${entry.fiscal_period} = ${period(minuend)} ${format(minuend.value)}` +
    ` \u2212 ${period(subtrahend)} ${format(subtrahend.value)}`
  );
}


/** Whether any card in a section rests on a derived quarter -- the gate for
 *  showing that section's legend. A legend on a section with nothing derived
 *  would be a disclaimer about nothing. */
export function hasDerivedEvidence(insights: { evidence: InsightEvidence[] }[]): boolean {
  return insights.some((i) => i.evidence.some((e) => e.derived));
}
