import { describe, expect, it } from "vitest";
import {
  PROVENANCE_FLAG_COPY,
  RESTATED_VALUE_PRE_RESTATEMENT_PRICE,
  RESTATEMENT_BASIS_UNDETERMINED,
  collectFlags,
  figureProvenance,
  flaggedValuationMetrics,
  seriesProvenance,
} from "./provenanceFlags";

// Milestone 16.2, Step 1: the disclosure logic, EXECUTED.
//
// Until now these functions were covered only by the typecheck, and the type
// system cannot tell `undefined` from `[]` in the way that matters here: both
// are valid inhabitants of `string[] | undefined`. The one property this file
// exists to pin is that the two never collapse -- a missing
// `provenance_flags` is "nobody looked", and must never come back as the
// positive claim "looked, found nothing".

const A = RESTATED_VALUE_PRE_RESTATEMENT_PRICE;
const B = RESTATEMENT_BASIS_UNDETERMINED;

describe("figureProvenance", () => {
  const series = [
    { period_type: "FY", end: "2023-12-31", provenance_flags: [] },
    { period_type: "FY", end: "2024-12-31", provenance_flags: [A] },
    { period_type: "Q", end: "2024-12-31" }, // legacy row: field never written
  ];

  it("reads an empty list as assessed and clean", () => {
    expect(figureProvenance(series, "FY", "2023-12-31")).toEqual({
      assessed: true,
      flags: [],
    });
  });

  it("returns the flags of the matching row", () => {
    expect(figureProvenance(series, "FY", "2024-12-31")).toEqual({
      assessed: true,
      flags: [A],
    });
  });

  it("NEVER reads an absent provenance_flags as clean", () => {
    const p = figureProvenance(series, "Q", "2024-12-31");
    // Final-review fix C1: the cause is named, not just the state.
    expect(p).toEqual({ assessed: false, reasons: ["unstamped"] });
    expect(p.assessed).toBe(false);
  });

  it("matches on period_type AND end, not end alone", () => {
    // Same end date as the flagged FY row, different period type: must find
    // the legacy Q row, not borrow the FY row's assessment.
    expect(figureProvenance(series, "Q", "2024-12-31").assessed).toBe(false);
  });

  it("treats a figure with no published row as not assessed", () => {
    expect(figureProvenance(series, "FY", "2019-12-31")).toEqual({ assessed: false, reasons: ["missing_figures"] });
  });

  it("treats a missing series as not assessed", () => {
    expect(figureProvenance(undefined, "FY", "2024-12-31")).toEqual({ assessed: false, reasons: ["missing_figures"] });
    expect(figureProvenance([], "FY", "2024-12-31")).toEqual({ assessed: false, reasons: ["missing_figures"] });
  });
});

describe("seriesProvenance", () => {
  it("is not assessed for a missing or empty series", () => {
    expect(seriesProvenance(undefined)).toEqual({ assessed: false, reasons: ["missing_figures"] });
    expect(seriesProvenance([])).toEqual({ assessed: false, reasons: ["missing_figures"] });
  });

  it("is assessed and clean only when every row carries []", () => {
    expect(
      seriesProvenance([{ provenance_flags: [] }, { provenance_flags: [] }]),
    ).toEqual({ assessed: true, flags: [] });
  });

  it("reports the weaker answer for a mix of stamped and legacy rows", () => {
    expect(seriesProvenance([{ provenance_flags: [] }, {}])).toEqual({ assessed: false, reasons: ["unstamped"] });
    // Even when the stamped rows carry flags: the legacy row still means the
    // series as a whole was not assessed -- AND (M16.5, H1) the known flag
    // is kept with it. This line used to expect the flag to be dropped.
    expect(seriesProvenance([{ provenance_flags: [A] }, {}])).toEqual({
      assessed: false, reasons: ["unstamped"], knownFlags: [A],
    });
  });

  it("is not assessed when no row carries the field", () => {
    expect(seriesProvenance([{}, {}])).toEqual({ assessed: false, reasons: ["unstamped"] });
  });

  it("collects flags across rows, deduplicated, in first-seen order", () => {
    expect(
      seriesProvenance([
        { provenance_flags: [B] },
        { provenance_flags: [] },
        { provenance_flags: [A, B] },
      ]),
    ).toEqual({ assessed: true, flags: [B, A] });
  });
});

describe("flaggedValuationMetrics", () => {
  it("returns [] when every figure for the period was assessed clean", () => {
    expect(
      flaggedValuationMetrics(
        {
          pe: [{ period_type: "FY", provenance_flags: [] }],
          pb: [{ period_type: "FY", provenance_flags: [] }],
        },
        "FY",
      ),
    ).toEqual([]);
  });

  it("returns the flagged metrics, sorted", () => {
    expect(
      flaggedValuationMetrics(
        {
          pe: [{ period_type: "FY", provenance_flags: [A] }],
          ev_ebitda: [{ period_type: "FY", provenance_flags: [B] }],
          pb: [{ period_type: "FY", provenance_flags: [] }],
        },
        "FY",
      ),
    ).toEqual(["ev_ebitda", "pe"]);
  });

  it("returns undefined -- not [] -- when any figure in play is unassessed", () => {
    const out = flaggedValuationMetrics(
      {
        pe: [{ period_type: "FY", provenance_flags: [] }],
        pb: [{ period_type: "FY" }],
      },
      "FY",
    );
    expect(out).toBeUndefined();
    expect(out).not.toEqual([]);
  });

  it("returns undefined even when another metric is flagged", () => {
    // A known flag elsewhere must not upgrade the unassessed figure into a
    // partial "only pe is flagged" claim.
    expect(
      flaggedValuationMetrics(
        {
          pe: [{ period_type: "FY", provenance_flags: [A] }],
          pb: [{ period_type: "FY" }],
        },
        "FY",
      ),
    ).toBeUndefined();
  });

  it("returns undefined when a metric mixes stamped and legacy rows", () => {
    expect(
      flaggedValuationMetrics(
        {
          pe: [
            { period_type: "FY", provenance_flags: [] },
            { period_type: "FY" },
          ],
        },
        "FY",
      ),
    ).toBeUndefined();
  });

  it("only considers rows of the requested period type", () => {
    const valuation = {
      pe: [
        { period_type: "FY", provenance_flags: [] },
        { period_type: "Q" }, // legacy, but not in play for FY
      ],
      pb: [{ period_type: "Q", provenance_flags: [A] }], // flagged, not in play for FY
    };
    expect(flaggedValuationMetrics(valuation, "FY")).toEqual([]);
    expect(flaggedValuationMetrics(valuation, "Q")).toBeUndefined();
  });

  it("returns undefined when no metric has figures for the period", () => {
    expect(flaggedValuationMetrics({}, "FY")).toBeUndefined();
    expect(
      flaggedValuationMetrics(
        { pe: [{ period_type: "Q", provenance_flags: [] }] },
        "FY",
      ),
    ).toBeUndefined();
  });
});

describe("collectFlags", () => {
  it("deduplicates in first-seen order and skips undefined groups", () => {
    expect(collectFlags([[B], undefined, [A, B], []])).toEqual([B, A]);
    expect(collectFlags([])).toEqual([]);
  });
});

describe("PROVENANCE_FLAG_COPY", () => {
  it("has short and long copy for every exported flag key", () => {
    for (const key of [A, B]) {
      expect(PROVENANCE_FLAG_COPY[key]?.short.length).toBeGreaterThan(0);
      expect(PROVENANCE_FLAG_COPY[key]?.long.length).toBeGreaterThan(0);
    }
  });

  it("never implies the figure was adjusted", () => {
    // The module header's rule: nothing was adjusted, so the copy must not
    // say "ajustado"/"ajustada". ("corregida" in the short copy refers to the
    // filer's own restatement, which did happen, and is allowed.)
    for (const { short, long } of Object.values(PROVENANCE_FLAG_COPY)) {
      expect(`${short} ${long}`).not.toMatch(/\bajustad[oa]s?\b/i);
      expect(`${short} ${long}`).not.toMatch(/poco confiable/i);
    }
  });
});
