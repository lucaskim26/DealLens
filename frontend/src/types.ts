// Mirrors src/models.py exactly. Field names and shapes are kept
// identical to the Python dataclasses so the JSON from data/*.json can be
// used as-is, with no client-side remapping.

export type PeriodType = "FY" | "Q" | "YTD-H1" | "YTD-9M" | "instant-FY" | "instant-Q";

export type Signal = "positive" | "negative" | "neutral" | "warning";

// data/company/{TICKER}_company.json -- Milestone 06. Sourced from SEC's
// own entityName plus the ticker/CIK the pipeline was invoked with; not
// hardcoded in any component (see Header.tsx).
export interface CompanyInfo {
  ticker: string;
  name: string;
  cik: number;
}

export interface CalculationInput {
  metric: string;
  period_type: PeriodType;
  fiscal_year: number;
  end: string;
  value: number;
  revision_type: string;
  // Milestone 15.7. True when this input was a quarter reconstructed by
  // subtraction rather than one the filer tagged. This -- not
  // derivations.json -- is what drives the visual marker: it ships in
  // calculated.json and is always present, so a number can always be shown
  // as derived even when its arithmetic cannot be looked up.
  derived: boolean;
}

export interface CalculatedMetric {
  metric: string;
  label: string;
  period_type: PeriodType;
  fiscal_year: number;
  end: string;
  value: number;
  unit: "ratio" | "USD";
  inputs: CalculationInput[];
  // Milestone 16.1. Named limitations of this figure's PROVENANCE, not of
  // its arithmetic. Optional because every artifact published before this
  // milestone lacks it -- and absent means "no information", never
  // "verified clean".
  provenance_flags?: string[];
}

// calculated.json: metric key -> its CalculatedMetric history
export type CalculatedByMetric = Record<string, CalculatedMetric[]>;

export interface InsightEvidence {
  metric: string;
  period_type: PeriodType;
  fiscal_year: number;
  end: string;
  value: number;
  // Milestone 15.7. True when ANY CalculationInput behind this metric was
  // derived -- a margin computed from a derived revenue is itself derived.
  // Set with `any`, not `all`, on the backend.
  derived: boolean;
}

export interface Insight {
  topic: string;
  metric: string;
  period_type: "FY" | "Q";
  fiscal_year: number;
  end: string;
  signal: Signal;
  headline: string;
  detail: string;
  evidence: InsightEvidence[];
}

// Milestone 08. Deliberately a separate interface from Insight, not a
// variant of it -- ValuationInsight has no universal "good" level (see
// src/models.py's ValuationInsight docstring), so `level` describes where
// a multiple sits relative to the company's OWN trailing history, not a
// judgment. Never fed into DealLensTake; rendered in its own section.
export type ValuationLevel = "high" | "fair" | "low";

export interface ValuationInsight {
  topic: string;
  metric: string;
  period_type: "FY" | "Q";
  fiscal_year: number;
  end: string;
  level: ValuationLevel;
  headline: string;
  detail: string;
  evidence: InsightEvidence[];
}

export interface TakeSignal {
  topic: string;
  headline: string;
  signal: Signal;
  weight: number;
}

export interface DealLensTake {
  period_type: "FY" | "Q";
  fiscal_year: number;
  end: string;
  bull_case: TakeSignal[];
  bear_case: TakeSignal[];
  neutral_notes: TakeSignal[];
  verdict_score: number;
  verdict_label: string;
  basis: string;
  // Evidence coverage (backend robustness phase, Step 3) -- observability
  // only, doesn't feed verdict_score/verdict_label. dimensions_expected is
  // topics with either an Insight or a skip; dimensions_available is
  // topics that actually produced an Insight.
  dimensions_expected: number;
  dimensions_available: number;
  missing_dimensions: string[];
}

// take.json: {"FY": DealLensTake, "Q": DealLensTake} -- a period_type
// absent from the object means no take was generated for it.
export type TakesByPeriod = Partial<Record<"FY" | "Q", DealLensTake>>;

// Milestone 09A/09B. Business Quality is a straight re-classification of an
// already-computed DealLensTake.verdict_score (same thresholds, same
// formula -- see src/take.py's verdict_category); this never changes
// Fundamentals scoring, it only carries the category alongside its own
// coverage numbers.
export type BusinessQuality = "strong" | "mixed" | "weak";

export interface BusinessQualityRead {
  period_type: "FY" | "Q";
  fiscal_year: number;
  end: string;
  quality: BusinessQuality;
  dimensions_available: number;
  dimensions_expected: number;
}

// direction is metric-agnostic and already corrects for FCF Yield's
// inversion (see src/synthesis.py) -- "cheap"/"rich" here always means
// the same thing regardless of which metrics produced it.
export type ValuationDirection = "cheap" | "rich" | "fair" | "mixed";

export interface ValuationRead {
  period_type: "FY" | "Q";
  fiscal_year: number;
  end: string;
  direction: ValuationDirection;
  metrics_available: number;
  metrics_expected: number;
  missing_metrics: string[];
  // Milestone 16.2. Which of the metrics behind this reading carry a
  // provenance limitation. The reading itself is unchanged -- a flagged
  // metric still counts in `metrics_available` and still contributes its
  // direction -- so this discloses rather than excludes.
  //
  // THREE STATES, mirroring src/models.py. Absent or null means NOT
  // ASSESSED: a record written before this field existed, or a run that did
  // not look. An empty array means assessed and nothing flagged. A consumer
  // must never read the first as the second.
  disclosed_metrics?: string[] | null;
}

// Milestone 09: describes the RELATIONSHIP between Business Quality and
// Valuation for one period -- never a combined investment score. Both axes
// are independently optional; `label` is plain text mechanically composed
// from each axis's own category, never a hand-written combination table.
export interface SynthesisResult {
  period_type: "FY" | "Q";
  fiscal_year: number;
  end: string;
  business_quality: BusinessQualityRead | null;
  valuation: ValuationRead | null;
  label: string;
  // v0.1: readings left out because they describe another period. Absent
  // in data published before this rule existed.
  out_of_period_valuation?: { metric: string; end: string }[];
}

// synthesis.json: {"FY": SynthesisResult, "Q": SynthesisResult} -- a
// period_type with no evidence on either axis is simply absent.
export type SynthesisByPeriod = Partial<Record<"FY" | "Q", SynthesisResult>>;

// Milestone 12.2. `headline` is always exactly `synthesis.label`,
// unmodified -- Read never re-derives the Business Quality x Valuation
// intersection, only adds an evidence-quality layer around it.
// `evidence_status` is deliberately unused by the frontend (Milestone
// 14): it mechanically restates coverage numbers SynthesisSection's own
// cards already show, so rendering it too would just be redundant text.
export interface DealLensRead {
  period_type: "FY" | "Q";
  fiscal_year: number;
  end: string;
  synthesis: SynthesisResult;
  headline: string;
  evidence_status: string;
  caveats: string[];
}

// read.json: {"FY": DealLensRead, "Q": DealLensRead} -- a period_type
// absent from the object means no Synthesis existed for it either (Read
// never exists without Synthesis), same shape as SynthesisByPeriod.
export type ReadByPeriod = Partial<Record<"FY" | "Q", DealLensRead>>;

// Milestone 13. "reinforcement": both signals point the same favorable
// direction. "divergence": the signals point in different/opposing
// directions -- surfaced as a fact pattern, never a cause. "mechanical":
// a structural cross-check (e.g. Leverage vs Price-to-Book) where the
// point is "read these together," not agreement/disagreement.
export type CrossMetricKind = "reinforcement" | "divergence" | "mechanical";

export interface CrossMetricInsight {
  relationship: string;
  kind: CrossMetricKind;
  period_type: "FY" | "Q";
  fiscal_year: number;
  end: string;
  headline: string;
  // Whichever object actually produced primary/secondary -- has `signal`
  // if it's an Insight, `level` if it's a ValuationInsight; see
  // signalStyles.ts's isValuationInsight() for how components tell them apart.
  primary: Insight | ValuationInsight;
  secondary: Insight | ValuationInsight;
}

// cross_context.json: {"FY": [...], "Q": [...]} -- unlike SynthesisByPeriod/
// ReadByPeriod, BOTH keys are always present (generate_cross_metric_insights
// always returns both), values are simply empty arrays when nothing fired.
export interface CrossContextByPeriod {
  FY: CrossMetricInsight[];
  Q: CrossMetricInsight[];
}

// Milestone 15. "upgrade"/"downgrade" rank the same 4 Insight.signal
// values every rule already produces (negative < warning < neutral <
// positive); "unchanged" means the same signal string on both sides, but
// value_delta/value_pct_change are still populated -- the underlying
// number can move meaningfully even when the category doesn't flip.
export type SignalChangeKind = "upgrade" | "downgrade" | "unchanged";

export interface SignalTransition {
  topic: string;
  metric: string;
  period_type: "FY" | "Q";
  signal_change: SignalChangeKind;
  current: Insight;
  previous: Insight;
  value_delta: number;
  value_pct_change: number | null; // null when the previous value was zero
  friendly_explanation: string; // mechanically composed, plain-English, no jargon
}

export interface PeriodDiff {
  period_type: "FY" | "Q";
  current_end: string;
  previous_end: string;
  // Milestone 15.1: true when previous_end is the period immediately
  // before current_end; false when it's the previous AVAILABLE comparable
  // period because the immediately-preceding one wasn't itself comparable
  // (e.g. KO Q). The frontend derives the "previous X" vs "previous
  // available X" wording from this flag directly -- no gap_label field.
  previous_period_adjacent: boolean;
  verdict_score_delta: number;
  transitions: SignalTransition[];
}

// diff.json: {"FY": PeriodDiff, "Q": PeriodDiff} -- a period_type absent
// means there's no valid previous period to compare against at all (e.g.
// the company's very first tracked period), same shape as SynthesisByPeriod.
export type DiffByPeriod = Partial<Record<"FY" | "Q", PeriodDiff>>;


// ---------------------------------------------------------------------------
// Milestone 15.8: derivations.json
//
// Generated by sync_data.py as a slice of the backend's normalized.json,
// holding ONLY the quarters derive.py reconstructed. Shipping the whole
// normalized set would be 15 MB across the 16 companies and >99% facts the
// filer reported directly, which need no explanation.
//
// This is the source for the PROVENANCE POPOVER, not for the marker. The
// marker comes from the `derived` booleans above, which always ship. The two
// have deliberately different data dependencies: if derivations.json is
// missing or stale, derived numbers are still correctly marked as derived --
// only the arithmetic behind them becomes unavailable, and that is stated
// rather than silently omitted.
// ---------------------------------------------------------------------------

export interface DerivationOperand {
  // "minuend" (the enclosing year-to-date period) or "subtrahend" (the
  // shorter one removed from it). Always exactly one of each.
  role: "minuend" | "subtrahend";
  period_type: string; // "YTD-H1" | "YTD-9M" | "FY" | "Q"
  // Never null on an operand: derive.py's guard 3 refuses to derive from a
  // fact whose fiscal period could not be established, even though
  // NormalizedFact.fiscal_period is nullable in general.
  fiscal_period: string;
  end: string;
  value: number;
  accession_number: string; // the SEC filing this operand came from
  revision_type: string; // "none" | "precision_change"; never a restatement (guard 4)
}

export interface DerivationEntry {
  // The derived fact itself -- what is rendered on screen.
  metric: string;
  label: string;
  unit: string;
  period_type: PeriodType;
  fiscal_year: number;
  fiscal_period: string;
  start: string;
  end: string;
  value: number;
  // How it was produced. `operands` is always exactly two, one per role, so
  // minuend.value - subtrahend.value === value.
  method: string; // "ytd_subtraction" is the only method defined today
  operands: DerivationOperand[];
}

export interface DerivationIndex {
  count: number;
  // Keyed by `${metric}|${period_type}|${end}` -- see lib/derivations.ts.
  by_fact: Record<string, DerivationEntry>;
}


// --- Milestone 16.1: evidence gaps, as published ------------------------
//
// Mirrors src/models.py's EvidenceGap exactly, including `end`, which is
// the MACHINE key a consumer joins on. `period_label` is the human string
// and is only ever displayed, never parsed: it reads "Q 2009-12-31" for a
// quarter but "FY2008" for a year, and a fiscal year is not the calendar
// year of `end` for AAPL, NKE, MU or SBUX -- parsing it would mis-join
// exactly those companies, silently.

export interface EvidenceGap {
  metric: string;
  period_type: "FY" | "Q";
  reason_code: string;
  detail: string;
  topic: string | null;
  period_label: string | null;
  /** The ISO period end. null for a topic-level gap, which names no single
   * period, and for the few sites that fail before a period is identified.
   * A consumer must read null as "no reason recorded for this period",
   * never as a match. */
  end: string | null;
  source_system: string | null;
  missing_input: string | null;
  available_observations: number | null;
  required_observations: number | null;
  observed_value: number | null;
  condition: string | null;
  available_alternative: string | null;
}

export interface GapStage {
  source: string;
  /** False when the stage never ran. Distinct from an empty list, which
   * means it ran and recorded nothing. */
  present: boolean;
  period_level: EvidenceGap[];
  topic_level: EvidenceGap[];
}

export interface GapsByStage {
  schema: number;
  stages: Record<string, GapStage>;
}
