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
}

// calculated.json: metric key -> its CalculatedMetric history
export type CalculatedByMetric = Record<string, CalculatedMetric[]>;

export interface InsightEvidence {
  metric: string;
  period_type: PeriodType;
  fiscal_year: number;
  end: string;
  value: number;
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
}

// synthesis.json: {"FY": SynthesisResult, "Q": SynthesisResult} -- a
// period_type with no evidence on either axis is simply absent.
export type SynthesisByPeriod = Partial<Record<"FY" | "Q", SynthesisResult>>;
