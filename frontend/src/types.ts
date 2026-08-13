// Mirrors src/models.py exactly. Field names and shapes are kept
// identical to the Python dataclasses so the JSON from data/*.json can be
// used as-is, with no client-side remapping.

export type PeriodType = "FY" | "Q" | "YTD-H1" | "YTD-9M" | "instant-FY" | "instant-Q";

export type Signal = "positive" | "negative" | "neutral" | "warning";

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

// data/calculated/MELI_calculated.json: metric key -> its CalculatedMetric history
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
}

// data/take/MELI_take.json: {"FY": DealLensTake, "Q": DealLensTake} --
// a period_type absent from the object means no take was generated for it.
export type TakesByPeriod = Partial<Record<"FY" | "Q", DealLensTake>>;
