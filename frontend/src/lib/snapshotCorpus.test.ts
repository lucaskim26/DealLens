import { existsSync, readFileSync, readdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { buildSnapshot } from "./analysisStore";

// Milestone 16.1, S2: the snapshot invariant, asserted over the real
// published corpus rather than one fixture.
//
// WHY AGAINST REAL DATA. The mixed-price defect was invisible to unit
// tests because the obvious fixture gives every multiple the same period.
// The shape that breaks it only occurs when a company's three valuation
// series end in different periods -- SBUX's Price-to-Book stops in 2018
// while its P/E runs to 2025 -- which nobody would think to write by hand.
// Two of sixteen published companies have that shape.
//
// THE ASSERTION IS AN INVARIANT, NEVER A TICKER OR A NUMBER. Republishing
// the data must never require editing this file. A failure here after a
// regeneration means a real mismatch appeared, not that the test went
// stale.

const HERE = dirname(fileURLToPath(import.meta.url));
const DATA = resolve(HERE, "..", "..", "public", "data");

interface Row {
  metric: string;
  period_type: string;
  end: string;
  value: number;
  inputs: { metric: string; end: string; value: number }[];
  provenance_flags?: string[];
}

function publishedTickers(): string[] {
  if (!existsSync(DATA)) return [];
  return readdirSync(DATA, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && existsSync(join(DATA, entry.name, "valuation.json")))
    .map((entry) => entry.name)
    .sort();
}

function valuationFor(ticker: string): Record<string, Row[]> {
  return JSON.parse(readFileSync(join(DATA, ticker, "valuation.json"), "utf8"));
}

const TICKERS = publishedTickers();
const PERIODS = ["FY", "Q"] as const;

describe("buildSnapshot over the published corpus", () => {
  // Skipped rather than failed when the data is absent: a fresh checkout
  // that has not run sync_data.py is not broken. Mirrors the
  // `SkipTest("no normalized data")` guard the backend's real-data tests
  // use for the same reason.
  it.skipIf(TICKERS.length === 0)(
    "finds published valuation data to check",
    () => {
      expect(TICKERS.length).toBeGreaterThan(0);
    },
  );

  for (const ticker of TICKERS) {
    for (const periodType of PERIODS) {
      it(`${ticker} ${periodType}: every multiple carries its OWN price and period`, () => {
        const valuation = valuationFor(ticker);
        const snapshot = buildSnapshot(valuation, periodType);

        const checks: [string, (typeof snapshot)["pe"], string][] = [
          ["pe_ratio", snapshot.pe, "pe"],
          ["price_to_book", snapshot.pb, "pb"],
          ["fcf_yield", snapshot.fcfYield, "fcfYield"],
        ];

        for (const [key, multiple, name] of checks) {
          const series = (valuation[key] ?? [])
            .filter((row) => row.period_type === periodType)
            .sort((a, b) => a.end.localeCompare(b.end));

          if (series.length === 0) {
            expect(multiple.value, `${ticker} ${periodType} ${name}`).toBeNull();
            expect(multiple.price, `${ticker} ${periodType} ${name}`).toBeNull();
            continue;
          }

          const latest = series[series.length - 1];
          const price = latest.inputs.find((i) => i.metric === "market_price") ?? null;

          // The value is the latest of this metric's OWN series.
          expect(multiple.value, `${ticker} ${periodType} ${name} value`).toBe(latest.value);
          // The period is that entry's own period.
          expect(multiple.periodEnd, `${ticker} ${periodType} ${name} period`).toBe(latest.end);
          // And the price is the market_price input of that very entry --
          // never another metric's.
          expect(multiple.price, `${ticker} ${periodType} ${name} price`).toBe(
            price?.value ?? null,
          );
          expect(multiple.priceDate, `${ticker} ${periodType} ${name} price date`).toBe(
            price?.end ?? null,
          );
        }
      });
    }
  }

  it.skipIf(TICKERS.length === 0)(
    "freezes whatever provenance flags the published figures carry",
    () => {
      for (const ticker of TICKERS) {
        for (const periodType of PERIODS) {
          const valuation = valuationFor(ticker);
          const snapshot = buildSnapshot(valuation, periodType);
          const series = (valuation["pe_ratio"] ?? [])
            .filter((row) => row.period_type === periodType)
            .sort((a, b) => a.end.localeCompare(b.end));
          if (series.length === 0) continue;
          const latest = series[series.length - 1];
          // Milestone 16.2 remediation A: an absent field freezes as null
          // (NOT assessed). This line used to expect `?? []`, which encoded
          // the defect -- and over the corpus published at baseline every
          // row lacks the field, so every snapshot was frozen as clean.
          expect(snapshot.pe.provenanceFlags, `${ticker} ${periodType}`).toEqual(
            latest.provenance_flags ?? null,
          );
        }
      }
    },
  );

  it.skipIf(TICKERS.length === 0)(
    "never reports a value without recording which period it came from",
    () => {
      for (const ticker of TICKERS) {
        for (const periodType of PERIODS) {
          const snapshot = buildSnapshot(valuationFor(ticker), periodType);
          for (const [name, multiple] of Object.entries({
            pe: snapshot.pe,
            pb: snapshot.pb,
            fcfYield: snapshot.fcfYield,
          })) {
            if (multiple.value === null) continue;
            expect(multiple.periodEnd, `${ticker} ${periodType} ${name}`).not.toBeNull();
          }
        }
      }
    },
  );
});
