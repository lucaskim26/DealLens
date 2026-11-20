import { describe, expect, it } from "vitest";
import { buildGapIndex, reasonsForMissingPeriods } from "./gapLookup";
import type { EvidenceGap, GapsByStage } from "../types";

// Milestone 16.1, S5. The discipline here is negative: what this must
// NEVER do.
//
// The product's claim is that a gap is a statement rather than a silence.
// Showing a reason the engine did not record for that exact period would
// turn that claim into a different kind of lie than the one it replaces, so
// the tests below spend most of their effort on the cases where the honest
// answer is "nothing was recorded".

function gap(overrides: Partial<EvidenceGap> = {}): EvidenceGap {
  return {
    metric: "pe_ratio",
    period_type: "FY",
    reason_code: "invalid_metric_condition",
    detail: "TTM diluted EPS is negative (-0.82); P/E undefined",
    topic: null,
    period_label: "FY2018",
    end: "2018-12-31",
    source_system: null,
    missing_input: null,
    available_observations: null,
    required_observations: null,
    observed_value: -0.82,
    condition: "non_positive_ttm_eps",
    available_alternative: null,
    ...overrides,
  };
}

function gaps(stages: Record<string, Partial<GapsByStage["stages"][string]>>): GapsByStage {
  const full: GapsByStage["stages"] = {};
  for (const [name, stage] of Object.entries(stages)) {
    full[name] = {
      source: `data/${name}/X_${name}_gaps.json`,
      present: true,
      period_level: [],
      topic_level: [],
      ...stage,
    };
  }
  return { schema: 1, stages: full };
}

describe("buildGapIndex", () => {
  it("finds a reason by metric, period type and end together", () => {
    const index = buildGapIndex(gaps({ valuation: { period_level: [gap()] } }));
    expect(index.forPeriod("pe_ratio", "FY", "2018-12-31")?.detail).toContain(
      "TTM diluted EPS is negative",
    );
  });

  it("does not match on the metric alone", () => {
    // A metric-only fallback would confidently show the wrong period's
    // reason, which is worse than showing none.
    const index = buildGapIndex(gaps({ valuation: { period_level: [gap()] } }));
    expect(index.forPeriod("pe_ratio", "FY", "2019-12-31")).toBeUndefined();
  });

  it("does not match across period types", () => {
    const index = buildGapIndex(gaps({ valuation: { period_level: [gap()] } }));
    expect(index.forPeriod("pe_ratio", "Q", "2018-12-31")).toBeUndefined();
  });

  it("does not match a different metric at the same period", () => {
    const index = buildGapIndex(gaps({ valuation: { period_level: [gap()] } }));
    expect(index.forPeriod("price_to_book", "FY", "2018-12-31")).toBeUndefined();
  });

  it("ignores a period-level gap that carries no end, rather than guessing", () => {
    // Some sites fail before a period is identified. Such a gap is real but
    // unjoinable, and placing it somewhere would be invention.
    const index = buildGapIndex(
      gaps({ calculated: { period_level: [gap({ end: null, period_label: "FY2008" })] } }),
    );
    expect(index.forPeriod("pe_ratio", "FY", "2008-12-31")).toBeUndefined();
  });

  it("keeps topic-level gaps separate from period-level ones", () => {
    // Showing a whole-period-type reason against one period would
    // misreport its granularity.
    const topic = gap({
      topic: "pe_valuation", period_label: null, end: null,
      reason_code: "insufficient_history",
      detail: "found 2 of 12 required Q periods",
    });
    const index = buildGapIndex(gaps({ valuation: { topic_level: [topic] } }));
    expect(index.forPeriod("pe_ratio", "FY", "2018-12-31")).toBeUndefined();
    expect(index.forTopic("pe_ratio", "FY")).toHaveLength(1);
  });

  it("prefers the earlier pipeline stage when two refuse the same period", () => {
    // calculated before valuation, the order GAP_SOURCES declares: the
    // earlier stage is the more fundamental cause.
    const index = buildGapIndex(
      gaps({
        calculated: { period_level: [gap({ detail: "no matching revenue" })] },
        valuation: { period_level: [gap({ detail: "TTM EPS negative" })] },
      }),
    );
    expect(index.forPeriod("pe_ratio", "FY", "2018-12-31")?.detail).toBe(
      "no matching revenue",
    );
  });

  it("reports an unpublished artifact as not published, not as empty", () => {
    // "No gaps artifact exists" and "no gap was recorded" are different
    // statements, and the badge says something different for each.
    const index = buildGapIndex(null);
    expect(index.published).toBe(false);
    expect(index.forPeriod("pe_ratio", "FY", "2018-12-31")).toBeUndefined();
  });

  it("reports a published but empty artifact as published", () => {
    expect(buildGapIndex(gaps({ calculated: {} })).published).toBe(true);
  });

  it("survives a stage with no gap arrays at all", () => {
    const malformed = { schema: 1, stages: { calculated: {} } } as unknown as GapsByStage;
    expect(() => buildGapIndex(malformed)).not.toThrow();
  });
});

describe("reasonsForMissingPeriods", () => {
  const metrics = [{ key: "pe_ratio" }, { key: "price_to_book" }];

  it("pairs each missing period with the engine's own words", () => {
    const index = buildGapIndex(gaps({ valuation: { period_level: [gap()] } }));
    const reasons = reasonsForMissingPeriods(index, metrics, "FY", ["2018-12-31"]);
    expect(reasons[0].detail).toContain("TTM diluted EPS is negative");
    expect(reasons[0].label).toBe("FY2018");
  });

  it("INCLUDES a period with no recorded reason, with a null detail", () => {
    // Dropping it would shorten the list and imply every gap was
    // explained. A period is frequently missing from a dimension because
    // another of its series covers it -- balance-sheet metrics arrive as
    // instant-FY and do not share an income-statement series' periods --
    // and nothing refused anything in that case.
    const index = buildGapIndex(gaps({ valuation: { period_level: [gap()] } }));
    const reasons = reasonsForMissingPeriods(index, metrics, "FY", [
      "2018-12-31",
      "2019-12-31",
    ]);
    expect(reasons).toHaveLength(2);
    expect(reasons[1].end).toBe("2019-12-31");
    expect(reasons[1].detail).toBeNull();
  });

  it("checks every metric of the dimension, not just the first", () => {
    const index = buildGapIndex(
      gaps({
        valuation: {
          period_level: [gap({ metric: "price_to_book", detail: "equity is negative" })],
        },
      }),
    );
    const reasons = reasonsForMissingPeriods(index, metrics, "FY", ["2018-12-31"]);
    expect(reasons[0].detail).toBe("equity is negative");
  });

  it("preserves the order it was given", () => {
    const index = buildGapIndex(gaps({ valuation: {} }));
    const ends = ["2016-12-31", "2018-12-31", "2017-12-31"];
    expect(reasonsForMissingPeriods(index, metrics, "FY", ends).map((r) => r.end)).toEqual(
      ends,
    );
  });

  it("returns nothing when nothing is missing", () => {
    const index = buildGapIndex(gaps({ valuation: { period_level: [gap()] } }));
    expect(reasonsForMissingPeriods(index, metrics, "FY", [])).toEqual([]);
  });
});
