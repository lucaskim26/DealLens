import { renderToStaticMarkup } from "react-dom/server";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type {
  CalculatedByMetric,
  CalculatedMetric,
  SynthesisResult,
  ValuationInsight,
} from "../types";
import {
  NOT_ASSESSED,
  RESTATED_VALUE_PRE_RESTATEMENT_PRICE,
  UNASSESSED_REASON_COPY,
  contributingValuationMetrics,
  notAssessed,
  type UnassessedReason,
  unassessedCopy,
} from "../lib/provenanceFlags";
import {
  EMPTY_MULTIPLE,
  newAnalysis,
  snapshotProvenanceSummary,
  type StoredAnalysis,
  type ValuationSnapshot,
} from "../lib/analysisStore";
import { MODULES } from "../lib/modules";
import { AggregateProvenanceNote, ProvenanceNote } from "./ProvenanceNote";
import { AnalysisModuleView } from "./analysis/AnalysisModule";
import { ValuationSection } from "./ValuationSection";
import { MetricsExplorer } from "./MetricsExplorer";
import { SynthesisSection } from "./SynthesisSection";
import { CompanyCard } from "./CompanyGrid";
import { JournalScreen } from "../screens/JournalScreen";

const FY_2024 = { type: "FY" as const, end: "2024-12-31" };

// The three defects from the final consolidated provenance review:
//
//   R1  the runtime guard threw on a missing/malformed `missing_metrics`;
//   C1  every not-assessed note blamed old published data, whatever the
//       actual cause;
//   S1  the journal list printed frozen multiples with no provenance marker.

const h = vi.hoisted(() => ({ analyses: [] as unknown[] }));

vi.mock("../data/DealLensDataContext", () => ({
  useDealLensData: () => ({
    state: { status: "loading" }, period: "FY", setPeriod: () => {},
    availablePeriods: ["FY"], ticker: "TEST",
  }),
}));
vi.mock("../data/AnalysisStoreContext", () => ({
  useAnalysisStore: () => ({
    analyses: h.analyses, current: () => null, setAssessment: () => {}, setNotes: () => {},
  }),
}));
vi.mock("../data/CompaniesContext", () => ({
  useCompanies: () => ({ companies: [], loading: false }),
}));

const FLAG = RESTATED_VALUE_PRE_RESTATEMENT_PRICE;
const COPY = UNASSESSED_REASON_COPY;
const ALL_REASONS = Object.keys(COPY) as UnassessedReason[];

function html(el: ReactElement): string {
  return renderToStaticMarkup(<MemoryRouter>{el}</MemoryRouter>);
}

/** The causes a rendered page states, read back from its text. */
function statedReasons(out: string): UnassessedReason[] {
  return ALL_REASONS.filter((r) => out.includes(COPY[r]));
}

function row(metric: string, flags: string[] | "absent", periodType: CalculatedMetric["period_type"] = "FY"): CalculatedMetric {
  return {
    metric, label: metric, period_type: periodType, fiscal_year: 2024,
    end: "2024-12-31", value: 1, unit: "ratio", inputs: [],
    ...(flags === "absent" ? {} : { provenance_flags: flags }),
  };
}

function reading(over: Record<string, unknown> = {}): SynthesisResult {
  return {
    period_type: "FY", fiscal_year: 2024, end: "2024-12-31",
    business_quality: null, label: "label",
    valuation: {
      period_type: "FY", fiscal_year: 2024, end: "2024-12-31",
      direction: "fair", metrics_available: 2, metrics_expected: 3,
      missing_metrics: ["fcf_yield"], disclosed_metrics: [],
      ...over,
    } as SynthesisResult["valuation"],
  };
}

function synthesis(over: Record<string, unknown>, valuation: CalculatedByMetric | null) {
  return html(
    <SynthesisSection synthesis={reading(over)} read={null} valuation={valuation} periodType="FY" />,
  );
}

const CLEAN = { pe_ratio: [row("pe_ratio", [])], price_to_book: [row("price_to_book", [])] };

// ---------------------------------------------------------------------------
// R1 -- malformed readings never throw and never resolve as fully assessed
// ---------------------------------------------------------------------------

describe("R1: the runtime guard treats the reading as untrusted JSON", () => {
  const base = { metrics_expected: 3, missing_metrics: [] as unknown, disclosed_metrics: [] as unknown };

  for (const [label, missing] of [
    ["absent", undefined],
    ["null", null],
    ["a string", "fcf_yield"],
    ["an object", { fcf_yield: true }],
    ["a list of non-strings", [1, 2]],
  ] as const) {
    it(`missing_metrics ${label}: no throw, unverified, cause 'unreadable_record'`, () => {
      const r = contributingValuationMetrics({ ...base, missing_metrics: missing });
      expect(r.listVerified).toBe(false);
      expect(r.issues).toEqual(["unreadable_record"]);
      // Which metrics are missing cannot be known: all known ones contribute.
      expect(r.metrics).toEqual(["pe_ratio", "price_to_book", "fcf_yield"]);
    });
  }

  it("a present-but-malformed disclosed_metrics is unreadable too", () => {
    for (const disclosed of ["pe_ratio", { pe_ratio: 1 }, [42]]) {
      const r = contributingValuationMetrics({ ...base, disclosed_metrics: disclosed });
      expect(r.issues).toEqual(["unreadable_record"]);
    }
  });

  it("an absent or null disclosed_metrics is NOT malformed (it is 'not assessed', handled downstream)", () => {
    for (const disclosed of [undefined, null]) {
      expect(contributingValuationMetrics({ ...base, disclosed_metrics: disclosed }).listVerified).toBe(true);
    }
  });

  for (const [label, expected] of [
    ["absent", undefined], ["null", null], ["a string", "3"], ["NaN", Number.NaN], ["4", 4],
  ] as const) {
    it(`metrics_expected ${label}: unverified, cause 'engine_mismatch'`, () => {
      const r = contributingValuationMetrics({ ...base, metrics_expected: expected });
      expect(r.listVerified).toBe(false);
      expect(r.issues).toEqual(["engine_mismatch"]);
    });
  }

  it("SynthesisSection renders -- does not crash -- on a reading with no missing_metrics", () => {
    let out = "";
    expect(() => {
      out = synthesis({ missing_metrics: undefined }, CLEAN);
    }).not.toThrow();
    expect(out).toContain('data-testid="provenance-unassessed"');
    expect(statedReasons(out)).toEqual(["unreadable_record"]);
    // The reading itself is untouched.
    expect(out).toContain("En línea");
    expect(out).toContain("Basado en 2 de 3 métricas disponibles");
  });

  it("a known warning stays visible beside an unreadable record", () => {
    const out = synthesis(
      { missing_metrics: null },
      { ...CLEAN, pe_ratio: [row("pe_ratio", [FLAG])] },
    );
    expect(out).toContain('data-testid="provenance-aggregate"');
    expect(out).toContain("(P/E)");
    expect(out).toContain("parte de las métricas detrás de esta lectura");
  });

  it("a malformed disclosed_metrics can never resolve as fully assessed", () => {
    expect(synthesis({ disclosed_metrics: "[]" }, CLEAN)).toContain('data-testid="provenance-unassessed"');
  });
});

// ---------------------------------------------------------------------------
// C1 -- each not-assessed note states its own cause, and only that
// ---------------------------------------------------------------------------

describe("C1: the copy names the identified cause", () => {
  it("with no identified cause, no cause is stated", () => {
    const text = unassessedCopy("estos múltiplos");
    expect(statedReasons(text)).toEqual([]);
    expect(html(<ProvenanceNote provenance={NOT_ASSESSED} subject="estos múltiplos" />)).not.toContain("anteriores");
  });

  it("each cause states exactly its own sentence", () => {
    for (const r of ALL_REASONS) {
      expect(statedReasons(unassessedCopy("x", [r]))).toEqual([r]);
    }
  });

  it("several causes are all stated, once each", () => {
    const text = unassessedCopy("x", ["missing_figures", "unstamped"]);
    expect(statedReasons(text).sort()).toEqual(["missing_figures", "unstamped"]);
    expect(notAssessed("unstamped", "unstamped")).toEqual({ assessed: false, reasons: ["unstamped"] });
  });

  it("the closing clause agrees with the plural subjects every caller uses", () => {
    const text = unassessedCopy("las cifras de esta dimensión");
    expect(text).toContain("estén libres");
    expect(text).not.toContain("esta cifra esté");
  });

  describe("per consumer", () => {
    const valuacion = MODULES.find((m) => m.slug === "valuacion")!;
    const vInsight = (metric: string): ValuationInsight => ({
      topic: metric, metric, period_type: "FY", fiscal_year: 2024, end: "2024-12-31",
      level: "fair", headline: "h", detail: "d", evidence: [],
    });
    const moduleOut = (valuation: CalculatedByMetric | null, insights: ValuationInsight[] = []) =>
      html(
        <AnalysisModuleView
          ticker="TEST" module={valuacion} calculated={{}} valuation={valuation}
          insights={[]} valuationInsights={insights} periodType="FY" periodEnd="2024-12-31"
        />,
      );

    it("AnalysisModule, no valuation.json: 'missing figures', NOT old data", () => {
      expect(statedReasons(moduleOut(null))).toEqual(["missing_figures"]);
    });

    it("AnalysisModule, readings without their figures: 'missing figures'", () => {
      expect(statedReasons(moduleOut(null, [vInsight("pe_ratio")]))).toEqual(["missing_figures"]);
    });

    it("AnalysisModule, unstamped rows: 'old data' and nothing else", () => {
      expect(statedReasons(moduleOut({ pe_ratio: [row("pe_ratio", "absent")] }))).toEqual(["unstamped"]);
    });

    it("AnalysisModule, both at once: both stated", () => {
      const out = moduleOut({ price_to_book: [row("price_to_book", "absent")] }, [vInsight("pe_ratio")]);
      expect(statedReasons(out).sort()).toEqual(["missing_figures", "unstamped"]);
    });

    it("ValuationSection, no valuation.json: 'missing figures' on the section and each card", () => {
      const out = html(<ValuationSection period={FY_2024} insights={[vInsight("pe_ratio")]} valuation={null} />);
      expect(statedReasons(out)).toEqual(["missing_figures"]);
      expect(out.split(COPY.missing_figures).length - 1).toBe(2);
    });

    it("ValuationSection, unstamped series: 'old data'", () => {
      const out = html(
        <ValuationSection period={FY_2024} insights={[vInsight("pe_ratio")]} valuation={{ pe_ratio: [row("pe_ratio", "absent")] }} />,
      );
      expect(statedReasons(out)).toEqual(["unstamped"]);
    });

    it("MetricsExplorer, unstamped rows: 'old data'", () => {
      const out = html(<MetricsExplorer calculated={{ gross_margin: [row("gross_margin", "absent")] }} periodType="FY" />);
      expect(statedReasons(out)).toEqual(["unstamped"]);
    });

    it("SynthesisSection, no figures and no record: 'missing figures' + 'no record', NOT old data", () => {
      const out = synthesis({ disclosed_metrics: undefined }, null);
      expect(statedReasons(out).sort()).toEqual(["missing_figures", "no_record"]);
    });

    it("SynthesisSection, engine mismatch: 'engine mismatch', NOT old data", () => {
      expect(statedReasons(synthesis({ metrics_expected: 4 }, CLEAN))).toEqual(["engine_mismatch"]);
    });

    it("SynthesisSection, unstamped figures: 'old data'", () => {
      const out = synthesis({}, { ...CLEAN, price_to_book: [row("price_to_book", "absent")] });
      expect(statedReasons(out)).toEqual(["unstamped"]);
    });

    it("AggregateProvenanceNote with a null record and no reasons: 'no record'", () => {
      const out = html(<AggregateProvenanceNote disclosedMetrics={null} labelFor={(m) => m} />);
      expect(statedReasons(out)).toEqual(["no_record"]);
    });

    it("CompanyGrid marker: 'no record', NOT old data", () => {
      const out = html(
        <CompanyCard company={{ ticker: "T", name: "T", cik: 1 }} synthesis={reading({ disclosed_metrics: undefined })} />,
      );
      expect(out).toContain('data-testid="grid-provenance-unassessed"');
      expect(statedReasons(out)).toEqual(["no_record"]);
      expect(out).not.toContain("anteriores");
    });
  });

  it("the 'old data' sentence is never the default: it appears only for unstamped rows", () => {
    for (const r of ALL_REASONS.filter((x) => x !== "unstamped")) {
      expect(unassessedCopy("x", [r])).not.toContain(COPY.unstamped);
    }
  });
});

// ---------------------------------------------------------------------------
// S1 -- the journal list qualifies the frozen multiples it prints
// ---------------------------------------------------------------------------

describe("S1: journal list provenance", () => {
  const m = (value: number | null, flags: string[] | null) => ({
    ...EMPTY_MULTIPLE, value, periodEnd: "2024-12-31", price: 100, priceDate: "2025-02-01",
    provenanceFlags: flags,
  });
  const snap = (pe: ReturnType<typeof m>, pb = m(5, []), fcf = m(0.04, [])): ValuationSnapshot => ({
    periodType: "FY", pe, pb, fcfYield: fcf, provenanceVersion: 2,
  });

  describe("snapshotProvenanceSummary", () => {
    it("clean", () => {
      expect(snapshotProvenanceSummary(snap(m(20, [])))).toEqual({ flagged: false, unassessed: false });
    });
    it("flagged", () => {
      expect(snapshotProvenanceSummary(snap(m(20, [FLAG])))).toEqual({ flagged: true, unassessed: false });
    });
    it("unassessed", () => {
      expect(snapshotProvenanceSummary(snap(m(20, null)))).toEqual({ flagged: false, unassessed: true });
    });
    it("both at once", () => {
      expect(snapshotProvenanceSummary(snap(m(20, [FLAG]), m(5, null)))).toEqual({ flagged: true, unassessed: true });
    });
    it("a multiple with no value qualifies nothing", () => {
      expect(snapshotProvenanceSummary(snap(m(null, null)))).toEqual({ flagged: false, unassessed: false });
    });
  });

  function journal(snapshot: ValuationSnapshot | null): string {
    const analysis: StoredAnalysis = {
      ...newAnalysis("TEST"), conclusion: "seguir", snapshot,
    };
    h.analyses = [analysis];
    return html(<JournalScreen />);
  }
  const FLAGGED = 'data-testid="journal-provenance-flagged"';
  const UNASSESSED = 'data-testid="journal-provenance-unassessed"';

  it("clean snapshot: the multiples, no marker", () => {
    const out = journal(snap(m(20, [])));
    expect(out).toContain("P/E");
    expect(out).not.toContain(FLAGGED);
    expect(out).not.toContain(UNASSESSED);
  });

  it("flagged snapshot: the flagged marker", () => {
    const out = journal(snap(m(20, [FLAG])));
    expect(out).toContain(FLAGGED);
    expect(out).not.toContain(UNASSESSED);
  });

  it("unassessed snapshot: the unassessed marker (was: printed like a clean one)", () => {
    const out = journal(snap(m(20, null)));
    expect(out).toContain(UNASSESSED);
    expect(out).not.toContain(FLAGGED);
  });

  it("unassessed renders differently from clean", () => {
    expect(journal(snap(m(20, null)))).not.toBe(journal(snap(m(20, []))));
  });

  it("no snapshot: no multiples and no marker", () => {
    const out = journal(null);
    expect(out).not.toContain(FLAGGED);
    expect(out).not.toContain(UNASSESSED);
  });
});
