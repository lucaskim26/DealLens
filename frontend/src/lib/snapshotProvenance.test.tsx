import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  SNAPSHOT_PROVENANCE_VERSION,
  buildSnapshot,
  migrateSnapshot,
  newAnalysis,
  readStore,
  saveAll,
  type StoreBackend,
  type ValuationSnapshot,
} from "./analysisStore";
import {
  PROVENANCE_FLAG_COPY,
  RESTATED_VALUE_PRE_RESTATEMENT_PRICE,
} from "./provenanceFlags";
import { SnapshotCard } from "../components/analysis/SnapshotCard";

// Milestone 16.2 remediation A: a snapshot's provenance has THREE states,
// and each one survives every step a journal entry goes through:
//
//     build (from published rows) -> serialize (localStorage JSON)
//       -> read + migrate -> render
//
// The defect was in the first step -- `provenance_flags ?? []` froze an
// unassessed figure as a clean one -- but a fix there is worthless if the
// JSON round-trip or the migration flattens the distinction again, so the
// whole path is exercised here.

const FLAG = RESTATED_VALUE_PRE_RESTATEMENT_PRICE;
const FLAG_SHORT = PROVENANCE_FLAG_COPY[FLAG].short;
const UNASSESSED = 'data-testid="snapshot-provenance-unassessed"';
const FLAGGED = 'data-testid="snapshot-provenance-flag"';

type Flags = string[] | "absent";

function rows(metric: string, flags: Flags) {
  return [
    {
      metric,
      period_type: "FY",
      end: "2024-12-31",
      value: 20,
      inputs: [{ metric: "market_price", end: "2025-02-01", value: 100 }],
      ...(flags === "absent" ? {} : { provenance_flags: flags }),
    },
  ];
}

function build(pe: Flags, pb: Flags = pe, fcf: Flags = pe): ValuationSnapshot {
  return buildSnapshot(
    {
      pe_ratio: rows("pe_ratio", pe),
      price_to_book: rows("price_to_book", pb),
      fcf_yield: rows("fcf_yield", fcf),
    },
    "FY",
  );
}

/** Through localStorage and back, exactly as the app does it. */
function roundTrip(snapshot: ValuationSnapshot): ValuationSnapshot {
  let stored: string | null = null;
  const backend: StoreBackend = {
    getItem: () => stored,
    setItem: (_key, value) => {
      stored = value;
    },
  };
  saveAll([{ ...newAnalysis("TEST"), snapshot }], backend);
  const read = readStore(backend);
  if (read.status !== "ready") throw new Error(`expected ready, got ${read.status}`);
  return read.analyses[0].snapshot!;
}

function render(snapshot: ValuationSnapshot | null): string {
  return renderToStaticMarkup(<SnapshotCard snapshot={snapshot} />);
}

describe("buildSnapshot freezes three distinct states", () => {
  it("assessed clean -> []", () => {
    const s = build([]);
    expect(s.pe.provenanceFlags).toEqual([]);
    expect(s.provenanceVersion).toBe(SNAPSHOT_PROVENANCE_VERSION);
  });

  it("assessed flagged -> [flag]", () => {
    expect(build([FLAG]).pe.provenanceFlags).toEqual([FLAG]);
  });

  it("absent field -> null, NEVER []", () => {
    const s = build("absent");
    for (const m of [s.pe, s.pb, s.fcfYield]) {
      expect(m.provenanceFlags).toBeNull();
      expect(m.provenanceFlags).not.toEqual([]);
    }
  });

  it("an explicit null field (malformed row) is also unassessed", () => {
    const s = buildSnapshot(
      {
        pe_ratio: [{ ...rows("pe_ratio", [])[0], provenance_flags: null as unknown as string[] }],
      },
      "FY",
    );
    expect(s.pe.provenanceFlags).toBeNull();
  });

  it("each multiple keeps its own state", () => {
    const s = build([], [FLAG], "absent");
    expect(s.pe.provenanceFlags).toEqual([]);
    expect(s.pb.provenanceFlags).toEqual([FLAG]);
    expect(s.fcfYield.provenanceFlags).toBeNull();
  });
});

describe("serialization round-trip preserves all three states", () => {
  it("clean stays clean, flagged stays flagged, unassessed stays unassessed", () => {
    const back = roundTrip(build([], [FLAG], "absent"));
    expect(back.pe.provenanceFlags).toEqual([]);
    expect(back.pb.provenanceFlags).toEqual([FLAG]);
    expect(back.fcfYield.provenanceFlags).toBeNull();
    expect(back.provenanceVersion).toBe(SNAPSHOT_PROVENANCE_VERSION);
  });

  it("is stable across repeated save/read cycles", () => {
    const once = roundTrip(build([], [FLAG], "absent"));
    expect(roundTrip(once)).toEqual(once);
  });
});

describe("migration never upgrades unknown provenance to clean", () => {
  // The 16.1 per-multiple shape: `provenanceFlags` always an array, no
  // `provenanceVersion`. Its `[]` is exactly the ambiguous value the defect
  // produced.
  const v1 = {
    periodType: "FY",
    pe: { value: 20, periodEnd: "2024-12-31", price: 100, priceDate: "2025-02-01", provenanceFlags: [] },
    pb: { value: 5, periodEnd: "2024-12-31", price: 100, priceDate: "2025-02-01", provenanceFlags: [FLAG] },
    fcfYield: { value: 0.04, periodEnd: "2024-12-31", price: 100, priceDate: "2025-02-01" },
  };

  it("reads a 16.1 record's [] as unassessed", () => {
    expect(migrateSnapshot(v1)!.pe.provenanceFlags).toBeNull();
  });

  it("keeps a 16.1 record's non-empty flags -- a flag implies an assessment", () => {
    expect(migrateSnapshot(v1)!.pb.provenanceFlags).toEqual([FLAG]);
  });

  it("reads a missing provenanceFlags field as unassessed", () => {
    expect(migrateSnapshot(v1)!.fcfYield.provenanceFlags).toBeNull();
  });

  it("stamps the migrated record, so a re-save is unambiguous", () => {
    const migrated = migrateSnapshot(v1)!;
    expect(migrated.provenanceVersion).toBe(SNAPSHOT_PROVENANCE_VERSION);
    expect(migrateSnapshot(JSON.parse(JSON.stringify(migrated)))).toEqual(migrated);
  });

  it("trusts [] only on a record that declares the three-valued version", () => {
    const v2 = { ...v1, provenanceVersion: SNAPSHOT_PROVENANCE_VERSION };
    expect(migrateSnapshot(v2)!.pe.provenanceFlags).toEqual([]);
  });

  it("does not trust [] under an unknown version number", () => {
    const future = { ...v1, provenanceVersion: 99 };
    expect(migrateSnapshot(future)!.pe.provenanceFlags).toBeNull();
  });

  it("migrates a pre-16.1 flat record to unassessed + legacy", () => {
    const flat = {
      price: 100, priceDate: "2025-02-01", peRatio: 20, pbRatio: 5,
      fcfYield: 0.04, periodEnd: "2024-12-31", periodType: "FY",
    };
    const migrated = migrateSnapshot(flat)!;
    expect(migrated.legacyFlatProvenance).toBe(true);
    for (const m of [migrated.pe, migrated.pb, migrated.fcfYield]) {
      expect(m.provenanceFlags).toBeNull();
    }
  });

  it("reads a whole stored 16.1 analysis through readStore as unassessed", () => {
    const stored = JSON.stringify([{ ...newAnalysis("TEST"), snapshot: v1 }]);
    const read = readStore({ getItem: () => stored, setItem: () => {} });
    if (read.status !== "ready") throw new Error("expected ready");
    expect(read.analyses[0].snapshot!.pe.provenanceFlags).toBeNull();
  });
});

describe("SnapshotCard renders the frozen state", () => {
  it("clean: no flag, no unassessed note", () => {
    const out = render(roundTrip(build([])));
    expect(out).not.toContain(FLAGGED);
    expect(out).not.toContain(UNASSESSED);
  });

  it("flagged: the flag's copy, no unassessed note", () => {
    const out = render(roundTrip(build([FLAG], [], [])));
    expect(out.split(FLAGGED).length - 1).toBe(1);
    expect(out).toContain(FLAG_SHORT);
    expect(out).not.toContain(UNASSESSED);
  });

  it("unassessed: one note per unassessed figure, and no flag", () => {
    const out = render(roundTrip(build("absent")));
    expect(out.split(UNASSESSED).length - 1).toBe(3);
    expect(out).toContain("Procedencia no evaluada cuando se congeló esta cifra.");
    expect(out).not.toContain(FLAGGED);
  });

  it("mixed: each figure says its own thing", () => {
    const out = render(roundTrip(build([], [FLAG], "absent")));
    expect(out.split(FLAGGED).length - 1).toBe(1);
    expect(out.split(UNASSESSED).length - 1).toBe(1);
  });

  it("unassessed renders differently from clean -- the contract in one line", () => {
    expect(render(roundTrip(build("absent")))).not.toBe(render(roundTrip(build([]))));
  });

  it("a migrated 16.1 record with [] renders as unassessed, not clean", () => {
    const out = render(
      migrateSnapshot({
        periodType: "FY",
        pe: { value: 20, periodEnd: "2024-12-31", price: 100, priceDate: "2025-02-01", provenanceFlags: [] },
      }),
    );
    expect(out.split(UNASSESSED).length - 1).toBe(1);
  });

  it("a migrated flat legacy record keeps its legacy wording", () => {
    const out = render(
      migrateSnapshot({ peRatio: 20, price: 100, priceDate: "2025-02-01", periodEnd: "2024-12-31", periodType: "FY" }),
    );
    expect(out).toContain("Procedencia por múltiplo no registrada en este análisis.");
    expect(out).toContain("comparten un precio");
  });

  it("a figure with no value carries no provenance note at all", () => {
    // No valuation at all: three empty multiples, each `null` provenance,
    // and nothing to qualify -- the dash is the whole statement.
    const out = render(buildSnapshot(null, "FY"));
    expect(out).not.toContain(UNASSESSED);
  });
});
