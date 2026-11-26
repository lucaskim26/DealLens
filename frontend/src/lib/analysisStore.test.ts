import { describe, expect, it, vi } from "vitest";
import {
  activeAnalysis,
  buildSnapshot,
  migrateSnapshot,
  snapshotIsInternallyConsistent,
  newAnalysis,
  previousAnalyses,
  readStore,
  saveAll,
  type StoreBackend,
  type StoredAnalysis,
} from "./analysisStore";

// Milestone 16.0, fix F1. The rule these tests exist to defend:
//
//     An unreadable store is NOT an empty store.
//
// The first version returned [] for both, so a parse error looked like a
// first visit and the next click overwrote whatever could not be parsed.
// Every test below therefore checks the stored BYTES as well as the result.

const KEY = "dealLens.analyses.v1";

/** A localStorage stand-in whose contents the test can inspect byte for
 * byte, and which can be told to fail the way a real one does. */
function backend(initial: string | null = null, failRead = false): StoreBackend & { raw: () => string | null } {
  let value = initial;
  return {
    getItem(key) {
      if (failRead) throw new DOMException("SecurityError");
      return key === KEY ? value : null;
    },
    setItem(key, next) {
      if (key === KEY) value = next;
    },
    raw: () => value,
  };
}

function record(overrides: Partial<StoredAnalysis> = {}): StoredAnalysis {
  return { ...newAnalysis("AAPL"), ...overrides };
}

describe("readStore", () => {
  it("treats a missing key as a valid empty store", () => {
    const result = readStore(backend(null));
    expect(result.status).toBe("empty");
    expect(result.status !== "unreadable" && result.analyses).toEqual([]);
  });

  it("reads valid JSON", () => {
    const stored = [record({ id: "AAPL-1" })];
    const result = readStore(backend(JSON.stringify(stored)));
    expect(result.status).toBe("ready");
    expect(result.status === "ready" && result.analyses[0].id).toBe("AAPL-1");
  });

  it("reports malformed JSON as unreadable instead of empty", () => {
    const result = readStore(backend("{not valid json"));
    expect(result.status).toBe("unreadable");
    expect(result.status === "unreadable" && result.reason).toBe("parse_error");
  });

  it("reports valid JSON that is not a list of analyses as unreadable", () => {
    const result = readStore(backend(JSON.stringify({ analyses: [] })));
    expect(result.status).toBe("unreadable");
    expect(result.status === "unreadable" && result.reason).toBe("invalid_structure");
  });

  it("reports a malformed RECORD as unreadable, naming which one", () => {
    const stored = [record({ id: "AAPL-1" }), { ticker: "KO" }];
    const result = readStore(backend(JSON.stringify(stored)));
    expect(result.status).toBe("unreadable");
    expect(result.status === "unreadable" && result.reason).toBe("invalid_structure");
    expect(result.status === "unreadable" && result.detail).toContain("2 de 2");
  });

  it("reports a read exception as unreadable rather than crashing", () => {
    const result = readStore(backend("[]", true));
    expect(result.status).toBe("unreadable");
    expect(result.status === "unreadable" && result.reason).toBe("read_error");
  });

  it("migrates a legacy string thesis and a missing modules map", () => {
    const legacy = {
      id: "KO-legacy",
      ticker: "KO",
      startedAt: "2026-09-01T10:00:00.000Z",
      updatedAt: "2026-09-01T10:00:00.000Z",
      completedAt: null,
      conclusion: null,
      thesis: "texto viejo",
      snapshot: null,
    };
    const result = readStore(backend(JSON.stringify([legacy])));
    expect(result.status).toBe("ready");
    if (result.status !== "ready") return;
    expect(result.analyses[0].thesis).toEqual({
      convinced: "texto viejo",
      doubts: "",
      wouldChange: "",
    });
    expect(result.analyses[0].modules).toEqual({});
    expect(result.analyses[0].concludedAt).toBeNull();
  });
});

describe("corrupt bytes survive", () => {
  it("is never overwritten by saveAll when the caller refuses to write", () => {
    // The provider's guard is what prevents the write; this pins the
    // property the guard depends on: nothing in the read path mutates the
    // backing store.
    const corrupt = "{not valid json";
    const store = backend(corrupt);
    readStore(store);
    readStore(store);
    expect(store.raw()).toBe(corrupt);
  });

  it("only changes the bytes when a save is actually performed", () => {
    const store = backend("[]");
    expect(saveAll([record({ id: "AAPL-9" })], store)).toBe(true);
    expect(store.raw()).toContain("AAPL-9");
  });

  it("reports a failed write instead of throwing", () => {
    const failing: StoreBackend = {
      getItem: () => null,
      setItem: () => {
        throw new DOMException("QuotaExceededError");
      },
    };
    expect(saveAll([record()], failing)).toBe(false);
  });

  it("reports no storage at all as a failed write", () => {
    expect(saveAll([record()], null)).toBe(false);
  });
});

describe("analysis selection", () => {
  it("returns the most recent analysis for a ticker, concluded or not", () => {
    const older = record({ id: "A", startedAt: "2026-01-01T00:00:00.000Z", conclusion: "comprar" });
    const newer = record({ id: "B", startedAt: "2026-02-01T00:00:00.000Z" });
    expect(activeAnalysis([older, newer], "AAPL")?.id).toBe("B");
  });

  it("treats every earlier analysis as history", () => {
    const older = record({ id: "A", startedAt: "2026-01-01T00:00:00.000Z" });
    const newer = record({ id: "B", startedAt: "2026-02-01T00:00:00.000Z" });
    expect(previousAnalyses([older, newer], "AAPL").map((a) => a.id)).toEqual(["A"]);
  });

  it("ignores other companies", () => {
    const aapl = record({ id: "A", ticker: "AAPL" });
    const ko = record({ id: "K", ticker: "KO" });
    expect(activeAnalysis([aapl, ko], "KO")?.id).toBe("K");
  });
});

describe("buildSnapshot", () => {
  // The fixture that made the old defect invisible: price_to_book has the
  // SAME end as pe_ratio and no market_price input of its own, so taking
  // the price from the first metric looked right. It was not: measured over
  // the sixteen published companies, two of them pair multiples from
  // different periods, and SBUX's differ by seven years.
  const valuation = {
    pe_ratio: [
      {
        metric: "pe_ratio",
        period_type: "FY",
        end: "2025-09-27",
        value: 36.24,
        inputs: [{ metric: "market_price", end: "2025-10-31", value: 270.37 }],
      },
    ],
    price_to_book: [
      {
        metric: "price_to_book",
        period_type: "FY",
        end: "2025-09-27",
        value: 55.02,
        inputs: [{ metric: "market_price", end: "2025-10-31", value: 270.37 }],
      },
    ],
    fcf_yield: [],
  };

  it("gives each multiple the price and period it was built from", () => {
    const snapshot = buildSnapshot(valuation, "FY");
    expect(snapshot.pe).toEqual({
      value: 36.24,
      periodEnd: "2025-09-27",
      price: 270.37,
      priceDate: "2025-10-31",
      // The fixture rows carry no provenance_flags field, so: NOT assessed.
      // (Was `[]` before the 16.2 remediation -- the defect itself.)
      provenanceFlags: null,
    });
    expect(snapshot.pb.value).toBe(55.02);
    expect(snapshot.fcfYield.value).toBeNull();
  });

  it("does NOT lend one multiple's price to another", () => {
    // THE DEFECT. SBUX's real shape: a current P/E and a Price-to-Book
    // whose latest period is seven years older, with its own older price.
    const sbux = {
      pe_ratio: [
        {
          metric: "pe_ratio",
          period_type: "FY",
          end: "2025-09-28",
          value: 30.1,
          inputs: [{ metric: "market_price", end: "2025-11-14", value: 84.78 }],
        },
      ],
      price_to_book: [
        {
          metric: "price_to_book",
          period_type: "FY",
          end: "2018-09-30",
          value: 7.7,
          inputs: [{ metric: "market_price", end: "2018-11-16", value: 68.16 }],
        },
      ],
      fcf_yield: [],
    };
    const snapshot = buildSnapshot(sbux, "FY");
    expect(snapshot.pe.priceDate).toBe("2025-11-14");
    expect(snapshot.pb.priceDate).toBe("2018-11-16");
    expect(snapshot.pb.periodEnd).toBe("2018-09-30");
    expect(snapshotIsInternallyConsistent(snapshot)).toBe(false);
  });

  it("reports a consistent snapshot as consistent", () => {
    expect(snapshotIsInternallyConsistent(buildSnapshot(valuation, "FY"))).toBe(true);
  });

  it("treats a single multiple as trivially consistent", () => {
    const only = { pe_ratio: valuation.pe_ratio, price_to_book: [], fcf_yield: [] };
    expect(snapshotIsInternallyConsistent(buildSnapshot(only, "FY"))).toBe(true);
  });

  it("records a missing market_price input as null rather than borrowing one", () => {
    const noPrice = {
      pe_ratio: [
        {
          metric: "pe_ratio",
          period_type: "FY",
          end: "2025-09-27",
          value: 36.24,
          inputs: [],
        },
      ],
      price_to_book: valuation.price_to_book,
      fcf_yield: [],
    };
    const snapshot = buildSnapshot(noPrice, "FY");
    expect(snapshot.pe.price).toBeNull();
    expect(snapshot.pe.priceDate).toBeNull();
    expect(snapshot.pe.value).toBe(36.24);
  });

  it("freezes each multiple's provenance flags WITH it", () => {
    // A journal entry re-read in six months must still disclose what it
    // disclosed the day it was written, so this cannot be looked up live.
    const flagged = {
      pe_ratio: [
        {
          ...valuation.pe_ratio[0],
          provenance_flags: ["restated_value_pre_restatement_price"],
        },
      ],
      price_to_book: [],
      fcf_yield: [],
    };
    expect(buildSnapshot(flagged, "FY").pe.provenanceFlags).toEqual([
      "restated_value_pre_restatement_price",
    ]);
  });

  it("returns empty multiples rather than guessing when there is no valuation", () => {
    const snapshot = buildSnapshot(null, "Q");
    expect(snapshot.periodType).toBe("Q");
    for (const multiple of [snapshot.pe, snapshot.pb, snapshot.fcfYield]) {
      expect(multiple).toEqual({
        value: null,
        periodEnd: null,
        price: null,
        priceDate: null,
        provenanceFlags: null,
      });
    }
  });

  it("ignores periods of the other type", () => {
    expect(buildSnapshot(valuation, "Q").pe.value).toBeNull();
  });
});

describe("snapshot migration", () => {
  // THE JOURNAL IS THE PART OF DEALLENS WORTH KEEPING. A shape change may
  // never cost somebody an analysis, so every shape a record can already
  // be in on somebody's disk is covered here -- not one ideal fixture.
  //
  // And legacy provenance is never upgraded to verified provenance: a flat
  // record's three multiples shared one price because that is all that was
  // stored, not because anything checked they agreed.

  const flat = {
    price: 270.37,
    priceDate: "2025-10-31",
    peRatio: 36.24,
    pbRatio: 55.02,
    fcfYield: 0.031,
    periodEnd: "2025-09-27",
    periodType: "FY" as const,
  };

  it("carries a populated legacy snapshot forward without losing a figure", () => {
    const migrated = migrateSnapshot(flat)!;
    expect(migrated.pe.value).toBe(36.24);
    expect(migrated.pb.value).toBe(55.02);
    expect(migrated.fcfYield.value).toBe(0.031);
    expect(migrated.periodType).toBe("FY");
  });

  it("marks a legacy snapshot as legacy rather than as verified", () => {
    expect(migrateSnapshot(flat)!.legacyFlatProvenance).toBe(true);
  });

  it("gives every legacy multiple the one price that was stored", () => {
    const migrated = migrateSnapshot(flat)!;
    for (const multiple of [migrated.pe, migrated.pb, migrated.fcfYield]) {
      expect(multiple.price).toBe(270.37);
      expect(multiple.priceDate).toBe("2025-10-31");
      expect(multiple.periodEnd).toBe("2025-09-27");
    }
  });

  it("gives a legacy record no provenance flags, which is an absence of information", () => {
    const migrated = migrateSnapshot(flat)!;
    // null, not [] (16.2 remediation A): the absence is now in the value
    // itself, not only in the legacy marker beside it.
    for (const multiple of [migrated.pe, migrated.pb, migrated.fcfYield]) {
      expect(multiple.provenanceFlags).toBeNull();
    }
    expect(migrated.legacyFlatProvenance).toBe(true);
  });

  it("migrates an all-null legacy snapshot and keeps it distinct from a refusal", () => {
    // A company with no market-data run. An honest absence, and NOT the
    // same thing as a withheld snapshot.
    const empty = {
      price: null, priceDate: null, peRatio: null, pbRatio: null,
      fcfYield: null, periodEnd: null, periodType: "Q" as const,
    };
    const migrated = migrateSnapshot(empty)!;
    expect(migrated).not.toBeNull();
    expect(migrated.pe.value).toBeNull();
    expect(migrated.periodType).toBe("Q");
  });

  it("leaves a record with no snapshot as null", () => {
    expect(migrateSnapshot(null)).toBeNull();
    expect(migrateSnapshot(undefined)).toBeNull();
  });

  it("fills in missing fields on a partial legacy snapshot", () => {
    const partial = { peRatio: 12.0, periodType: "FY" as const };
    const migrated = migrateSnapshot(partial)!;
    expect(migrated.pe.value).toBe(12.0);
    expect(migrated.pb.value).toBeNull();
    expect(migrated.pe.price).toBeNull();
    expect(migrated.legacyFlatProvenance).toBe(true);
  });

  it("defaults an unrecognised periodType to FY rather than storing nonsense", () => {
    const migrated = migrateSnapshot({ peRatio: 1, periodType: "annual" })!;
    expect(migrated.periodType).toBe("FY");
  });

  it("passes a current-shape snapshot through unchanged", () => {
    const current = buildSnapshot(
      {
        pe_ratio: [
          {
            metric: "pe_ratio", period_type: "FY", end: "2025-09-27", value: 36.24,
            inputs: [{ metric: "market_price", end: "2025-10-31", value: 270.37 }],
          },
        ],
        price_to_book: [], fcf_yield: [],
      },
      "FY",
    );
    const migrated = migrateSnapshot(current)!;
    expect(migrated.pe).toEqual(current.pe);
    expect(migrated.legacyFlatProvenance).toBeUndefined();
  });

  it("repairs a current-shape snapshot that is missing a multiple", () => {
    const damaged = { periodType: "FY", pe: { value: 10, periodEnd: "2025-09-27" } };
    const migrated = migrateSnapshot(damaged)!;
    expect(migrated.pe.value).toBe(10);
    expect(migrated.pb).toEqual({
      value: null, periodEnd: null, price: null, priceDate: null, provenanceFlags: null,
    });
  });
});

describe("readStore migration of whole records", () => {
  it("reads a legacy record that already holds a conclusion, keeping it", () => {
    const legacy = [{
      id: "A", ticker: "AAPL", startedAt: "2026-01-01", updatedAt: "2026-01-02",
      completedAt: "2026-01-02", concludedAt: "2026-01-02",
      conclusion: "comprar", thesis: "lo que me convenció",
      modules: { negocio: { assessment: "solida", notes: "n", updatedAt: "2026-01-02" } },
      snapshot: {
        price: 100, priceDate: "2026-01-01", peRatio: 20, pbRatio: 5,
        fcfYield: 0.04, periodEnd: "2025-12-31", periodType: "FY",
      },
    }];
    const read = readStore(backend(JSON.stringify(legacy)));
    expect(read.status).toBe("ready");
    if (read.status !== "ready") return;
    const analysis = read.analyses[0];
    expect(analysis.conclusion).toBe("comprar");
    expect(analysis.concludedAt).toBe("2026-01-02");
    // The thesis was a plain string in that build, and the notes are still here.
    expect(analysis.thesis.convinced).toBe("lo que me convenció");
    expect(analysis.modules.negocio?.notes).toBe("n");
    // The snapshot survived, as legacy provenance.
    expect(analysis.snapshot?.pe.value).toBe(20);
    expect(analysis.snapshot?.legacyFlatProvenance).toBe(true);
    // And it is not a refusal.
    expect(analysis.snapshotWithheld).toBeNull();
  });

  it("reads a legacy record with no snapshot at all", () => {
    const legacy = [{ id: "B", ticker: "KO", startedAt: "2026-01-01", modules: {} }];
    const read = readStore(backend(JSON.stringify(legacy)));
    expect(read.status).toBe("ready");
    if (read.status !== "ready") return;
    expect(read.analyses[0].snapshot).toBeNull();
    expect(read.analyses[0].snapshotWithheld).toBeNull();
  });

  it("reads a legacy record with an all-null snapshot without calling it a refusal", () => {
    const legacy = [{
      id: "C", ticker: "CVNA", startedAt: "2026-01-01", modules: {},
      snapshot: {
        price: null, priceDate: null, peRatio: null, pbRatio: null,
        fcfYield: null, periodEnd: null, periodType: "FY",
      },
    }];
    const read = readStore(backend(JSON.stringify(legacy)));
    if (read.status !== "ready") throw new Error("expected ready");
    expect(read.analyses[0].snapshot).not.toBeNull();
    expect(read.analyses[0].snapshot?.pe.value).toBeNull();
    expect(read.analyses[0].snapshotWithheld).toBeNull();
  });

  it("never writes to the stored bytes while reading a legacy record", () => {
    const raw = JSON.stringify([{ id: "D", ticker: "T", startedAt: "2026-01-01", modules: {} }]);
    const store = backend(raw);
    readStore(store);
    expect(store.raw()).toBe(raw);
  });
});

describe("ids", () => {
  it("are unique per analysis", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-10-12T00:00:00.000Z"));
    const first = newAnalysis("AAPL");
    vi.setSystemTime(new Date("2026-10-12T00:00:01.000Z"));
    const second = newAnalysis("AAPL");
    vi.useRealTimers();
    expect(first.id).not.toBe(second.id);
  });
});
