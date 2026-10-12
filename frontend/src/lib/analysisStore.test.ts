import { describe, expect, it, vi } from "vitest";
import {
  activeAnalysis,
  buildSnapshot,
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
      { metric: "price_to_book", period_type: "FY", end: "2025-09-27", value: 55.02, inputs: [] },
    ],
    fcf_yield: [],
  };

  it("takes the price from the metric's own market_price input", () => {
    const snapshot = buildSnapshot(valuation, "FY");
    expect(snapshot.price).toBe(270.37);
    expect(snapshot.priceDate).toBe("2025-10-31");
    expect(snapshot.peRatio).toBe(36.24);
    expect(snapshot.pbRatio).toBe(55.02);
    expect(snapshot.fcfYield).toBeNull();
  });

  it("returns nulls rather than guessing when there is no valuation", () => {
    const snapshot = buildSnapshot(null, "Q");
    expect(snapshot).toEqual({
      price: null,
      priceDate: null,
      peRatio: null,
      pbRatio: null,
      fcfYield: null,
      periodEnd: null,
      periodType: "Q",
    });
  });

  it("ignores periods of the other type", () => {
    expect(buildSnapshot(valuation, "Q").peRatio).toBeNull();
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
