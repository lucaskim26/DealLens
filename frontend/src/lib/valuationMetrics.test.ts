import { existsSync, readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import {
  VALUATION_METRICS,
  contributingValuationMetrics,
  resolveValuationDisclosure,
} from "./provenanceFlags";

// Milestone 16.3 (D1): the frontend's valuation-metric list may never drift
// from the backend's.
//
// TWO HALVES.
//
//  - PARITY (build time). This file parses `_ALL_VALUATION_METRICS` out of
//    src/synthesis.py and compares it with the imported VALUATION_METRICS;
//    tests/test_valuation_metrics_parity.py does the mirror image from the
//    Python side. A change on either side fails both suites, whichever one
//    the author happens to run. Missing, extra and reordered metrics are
//    each reported by name.
//
//  - RUNTIME GUARD. A deployed bundle can still meet data from a newer
//    engine, so contributingValuationMetrics also checks the reading's own
//    `metrics_expected` and named metrics, and a divergence makes the
//    disclosure incomplete instead of letting an unnamed metric pass as
//    assessed.

const HERE = dirname(fileURLToPath(import.meta.url));
const SYNTHESIS_PY = resolve(HERE, "..", "..", "..", "src", "synthesis.py");

/** The tuple literal assigned to `_ALL_VALUATION_METRICS`, as strings.
 * Throws -- never returns [] -- when the assignment cannot be found, so a
 * rename or reshape on the backend fails this test rather than passing it
 * against an empty list. */
function backendValuationMetrics(source: string): string[] {
  const match = source.match(/^_ALL_VALUATION_METRICS\s*=\s*\(([^)]*)\)/m);
  if (!match) {
    throw new Error(
      "could not find `_ALL_VALUATION_METRICS = (...)` in src/synthesis.py -- " +
        "if it was renamed or reshaped, update this parser AND the Python mirror test",
    );
  }
  const names = [...match[1].matchAll(/["']([^"']+)["']/g)].map((m) => m[1]);
  if (names.length === 0) throw new Error("`_ALL_VALUATION_METRICS` parsed as empty");
  return names;
}

describe("D1 parity: VALUATION_METRICS === src/synthesis.py _ALL_VALUATION_METRICS", () => {
  it("can read the backend source", () => {
    // Not skipped when absent: the backend lives in this repository, and a
    // parity test that silently skips is a parity test that never runs.
    expect(existsSync(SYNTHESIS_PY), SYNTHESIS_PY).toBe(true);
  });

  const backend = backendValuationMetrics(readFileSync(SYNTHESIS_PY, "utf8"));
  const frontend: string[] = [...VALUATION_METRICS];

  it("has no metric the backend lacks (extra)", () => {
    expect(frontend.filter((m) => !backend.includes(m))).toEqual([]);
  });

  it("lacks no metric the backend has (missing)", () => {
    expect(backend.filter((m) => !frontend.includes(m))).toEqual([]);
  });

  it("lists them in the backend's order", () => {
    expect(frontend).toEqual(backend);
  });

  it("the parser reports missing and extra metrics, not just 'different'", () => {
    // The parser's own contract, against synthetic sources.
    const added = backendValuationMetrics(
      '_ALL_VALUATION_METRICS = ("pe_ratio", "price_to_book", "fcf_yield", "ev_ebitda")',
    );
    expect(added.filter((m) => !frontend.includes(m))).toEqual(["ev_ebitda"]);
    const removed = backendValuationMetrics('_ALL_VALUATION_METRICS = ("pe_ratio", "fcf_yield")');
    expect(frontend.filter((m) => !removed.includes(m))).toEqual(["price_to_book"]);
    expect(() => backendValuationMetrics("VALUATION = ()")).toThrow(/could not find/);
  });
});

describe("D1 runtime guard: contributingValuationMetrics", () => {
  const base = { metrics_expected: VALUATION_METRICS.length, missing_metrics: [] as string[] };

  it("matching engine: every known metric minus the missing ones, verified", () => {
    expect(contributingValuationMetrics({ ...base, missing_metrics: ["fcf_yield"] })).toEqual({
      metrics: ["pe_ratio", "price_to_book"],
      listVerified: true,
      issues: [],
    });
  });

  it("an engine that knew more metrics is not verified", () => {
    const r = contributingValuationMetrics({ ...base, metrics_expected: 4 });
    expect(r.listVerified).toBe(false);
  });

  it("an engine that knew fewer metrics is not verified", () => {
    const r = contributingValuationMetrics({ ...base, metrics_expected: 2 });
    expect(r.listVerified).toBe(false);
  });

  it("a flagged metric this bundle cannot name still contributes -- its warning is never dropped", () => {
    const r = contributingValuationMetrics({ ...base, metrics_expected: 4, disclosed_metrics: ["ev_ebitda"] });
    expect(r.metrics).toContain("ev_ebitda");
    expect(r.listVerified).toBe(false);
  });

  it("an unknown name in missing_metrics alone is enough to fail verification", () => {
    const r = contributingValuationMetrics({ ...base, missing_metrics: ["ev_ebitda"] });
    expect(r.listVerified).toBe(false);
    expect(r.metrics).not.toContain("ev_ebitda");
  });

  it("an unverified list can never resolve as complete, even with clean figures and record []", () => {
    const clean = { pe_ratio: [{ period_type: "FY", provenance_flags: [] }] };
    const d = resolveValuationDisclosure({
      contributing: ["pe_ratio"],
      listVerified: false,
      valuation: clean,
      periodType: "FY",
      recorded: [],
    });
    expect(d.complete).toBe(false);
  });

  it("a verified list with clean figures resolves complete (the guard is not always-on)", () => {
    const clean = { pe_ratio: [{ period_type: "FY", provenance_flags: [] }] };
    expect(
      resolveValuationDisclosure({
        contributing: ["pe_ratio"],
        listVerified: true,
        valuation: clean,
        periodType: "FY",
        recorded: [],
      }),
    ).toEqual({ flagged: [], complete: true, reasons: [] });
  });
});
