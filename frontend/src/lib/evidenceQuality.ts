import type { CalculatedByMetric } from "../types";
import type { ModuleConfig, ModuleMetric } from "./moduleConfig";
import { matchesPeriod } from "./periods";

// Milestone 16.0 step 2: how well evidenced is this dimension, for THIS
// company?
//
// The whole point of the badge is that it is computed, not asserted. The
// rule, in full:
//
//   1. The company's period universe is every period DealLens produced any
//      figure for, at the selected period type. That is the denominator:
//      "the quarters we know about for this company".
//   2. A period counts as covered for a dimension only when EVERY metric
//      the dimension is judged on has a value there. A P/E with a hole in
//      it is not a complete valuation picture, so it must not read as one.
//   3. The level follows from that ratio, with one override: a metric that
//      is missing entirely drops the dimension to "limitada" regardless of
//      how the rest score.
//
// A missing period IS an EvidenceGap -- it is the gap, seen from the
// consuming end. What this cannot do yet is say WHY a given period is
// missing: the engine records a reason for every refusal, but those gap
// files are not synced to the frontend. Until they are, this reports the
// counts and names the periods, and says plainly that the reason is not
// published rather than inventing one.

export type QualityLevel = "alta" | "parcial" | "limitada" | "pendiente";

const HIGH = 0.85;
const PARTIAL = 0.4;

export interface MetricCoverage {
  key: string;
  available: number;
  expected: number;
}

export interface EvidenceQuality {
  level: QualityLevel;
  available: number;
  expected: number;
  perMetric: MetricCoverage[];
  /** Periods in the universe this dimension has no complete reading for. */
  missingPeriods: string[];
}

function seriesFor(
  metric: ModuleMetric,
  calculated: CalculatedByMetric,
  valuation: CalculatedByMetric | null,
  periodType: "FY" | "Q",
): string[] {
  const source = metric.source === "valuation" ? valuation : calculated;
  return (source?.[metric.key] ?? [])
    .filter((m) => matchesPeriod(m.period_type, periodType))
    .map((m) => m.end);
}

/** Every period DealLens produced any figure for, at this period type. */
export function periodUniverse(
  calculated: CalculatedByMetric,
  valuation: CalculatedByMetric | null,
  periodType: "FY" | "Q",
): string[] {
  const ends = new Set<string>();
  for (const source of [calculated, valuation]) {
    for (const series of Object.values(source ?? {})) {
      for (const m of series) if (matchesPeriod(m.period_type, periodType)) ends.add(m.end);
    }
  }
  return [...ends].sort();
}

export function evidenceQuality(
  config: ModuleConfig,
  calculated: CalculatedByMetric,
  valuation: CalculatedByMetric | null,
  periodType: "FY" | "Q",
): EvidenceQuality {
  const universe = periodUniverse(calculated, valuation, periodType);

  if (config.metrics.length === 0) {
    return { level: "pendiente", available: 0, expected: universe.length, perMetric: [], missingPeriods: [] };
  }

  const byMetric = config.metrics.map((metric) => {
    const ends = new Set(seriesFor(metric, calculated, valuation, periodType));
    return { metric, ends };
  });

  const covered = universe.filter((end) => byMetric.every(({ ends }) => ends.has(end)));
  const perMetric: MetricCoverage[] = byMetric.map(({ metric, ends }) => ({
    key: metric.key,
    available: universe.filter((end) => ends.has(end)).length,
    expected: universe.length,
  }));

  const ratio = universe.length === 0 ? 0 : covered.length / universe.length;
  const anyMetricAbsent = perMetric.some((m) => m.available === 0);

  let level: QualityLevel;
  if (universe.length === 0) level = "pendiente";
  else if (anyMetricAbsent || ratio < PARTIAL) level = "limitada";
  else if (ratio < HIGH) level = "parcial";
  else level = "alta";

  return {
    level,
    available: covered.length,
    expected: universe.length,
    perMetric,
    missingPeriods: universe.filter((end) => !covered.includes(end)),
  };
}
