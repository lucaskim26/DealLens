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
  RESTATED_VALUE_PRE_RESTATEMENT_PRICE,
  UNASSESSED_REASON_COPY,
  collectFlags,
  combineProvenance,
  figureProvenance,
  flaggedValuationMetrics,
  readStringList,
  recordOnlyDisclosure,
  resolveValuationDisclosure,
  rowProvenance,
  seriesProvenance,
} from "../lib/provenanceFlags";
import { buildSnapshot, migrateSnapshot } from "../lib/analysisStore";
import { MODULES } from "../lib/modules";
import { AnalysisModuleView } from "./analysis/AnalysisModule";
import { ValuationSection } from "./ValuationSection";
import { ValuationInsightCard } from "./ValuationInsightCard";
import { MetricsExplorer } from "./MetricsExplorer";
import { SynthesisSection } from "./SynthesisSection";
import { CompanyCard } from "./CompanyGrid";

const FY_2024 = { type: "FY" as const, end: "2024-12-31" };

// Milestone 16.4: malformed provenance and reading safety.
//
//   F1  CompanyGrid read a malformed `disclosed_metrics` (number, boolean,
//       object) as assessed-clean.
//   F2  `provenance_flags: null` (or any non-list) read as clean everywhere
//       except buildSnapshot; a malformed flag string could crash
//       MetricsTable.
//   F3  an unknown or missing `direction` crashed SynthesisSection.
//
// The rule now lives in ONE place (readStringList / rowProvenance), and
// the consistency block at the end feeds the same malformed figure to
// every consumer and requires the same answer from all of them.

vi.mock("../data/DealLensDataContext", () => ({
  useDealLensData: () => ({
    state: { status: "loading" }, period: "FY", setPeriod: () => {},
    availablePeriods: ["FY"], ticker: "TEST",
  }),
}));
vi.mock("../data/AnalysisStoreContext", () => ({
  useAnalysisStore: () => ({ current: () => null, setAssessment: () => {}, setNotes: () => {} }),
}));

const FLAG = RESTATED_VALUE_PRE_RESTATEMENT_PRICE;
const UNASSESSED = 'data-testid="provenance-unassessed"';
const FLAGGED = 'data-testid="provenance-flags"';
const AGGREGATE = 'data-testid="provenance-aggregate"';

/** Every malformed shape a published list field could take. */
const MALFORMED: [string, unknown][] = [
  ["null", null],
  ["a number", 7],
  ["zero", 0],
  ["true", true],
  ["false", false],
  ["an object", { pe_ratio: true }],
  ["a string", "pe_ratio"],
  ["an empty string", ""],
  ["a list of numbers", [1, 2]],
  ["a list with null", [null]],
  ["a list with an empty string", [""]],
  ["a valid entry beside a bad one", ["pe_ratio", 2]],
];

function html(el: ReactElement): string {
  return renderToStaticMarkup(<MemoryRouter>{el}</MemoryRouter>);
}

/** A published row whose `provenance_flags` is exactly `flags` (or absent). */
function row(metric: string, flags: unknown, periodType: CalculatedMetric["period_type"] = "FY"): CalculatedMetric {
  const base = {
    metric, label: metric, period_type: periodType, fiscal_year: 2024,
    end: "2024-12-31", value: 1, unit: "ratio" as const,
    inputs: [{ metric: "market_price", period_type: periodType, fiscal_year: 2024, end: "2025-02-01", value: 100, revision_type: "original", derived: false }],
  };
  return (flags === "absent" ? base : { ...base, provenance_flags: flags }) as CalculatedMetric;
}

function reading(over: Record<string, unknown> = {}, bq: unknown = null): SynthesisResult {
  return {
    period_type: "FY", fiscal_year: 2024, end: "2024-12-31",
    business_quality: bq, label: "label",
    valuation: {
      period_type: "FY", fiscal_year: 2024, end: "2024-12-31",
      direction: "fair", metrics_available: 2, metrics_expected: 3,
      missing_metrics: ["fcf_yield"], disclosed_metrics: [],
      ...over,
    },
  } as SynthesisResult;
}

// ---------------------------------------------------------------------------
// The shared rule
// ---------------------------------------------------------------------------

describe("readStringList / rowProvenance: the one rule", () => {
  it("[] is a valid empty list; a list of non-empty strings is valid", () => {
    expect(readStringList([])).toEqual([]);
    expect(readStringList(["a", "b"])).toEqual(["a", "b"]);
  });

  for (const [label, value] of [["undefined", undefined] as [string, unknown], ...MALFORMED]) {
    it(`${label} is not a valid list`, () => {
      expect(readStringList(value)).toBeNull();
    });
  }

  it("rowProvenance: [] clean, [flag] flagged, absent unstamped", () => {
    expect(rowProvenance([])).toEqual({ assessed: true, flags: [] });
    expect(rowProvenance([FLAG])).toEqual({ assessed: true, flags: [FLAG] });
    expect(rowProvenance(undefined)).toEqual({ assessed: false, reasons: ["unstamped"] });
  });

  for (const [label, value] of MALFORMED) {
    it(`rowProvenance: ${label} is not assessed (unreadable), never clean`, () => {
      expect(rowProvenance(value)).toEqual({ assessed: false, reasons: ["unreadable_figures"] });
    });
  }

  it("a valid entry beside a bad one is rejected whole -- not trimmed to the good part", () => {
    expect(rowProvenance([FLAG, 3]).assessed).toBe(false);
    expect(collectFlags([[FLAG, 3]])).toEqual([]);
  });

  it("collectFlags never crashes on, or takes flags from, malformed groups", () => {
    expect(collectFlags(["abc", 5, null, { x: 1 }, [FLAG], [FLAG, "other"]])).toEqual([FLAG, "other"]);
  });

  it("combineProvenance: the weaker answer wins and every cause is kept", () => {
    expect(
      combineProvenance([rowProvenance([]), rowProvenance(null), rowProvenance(undefined)]),
    ).toEqual({ assessed: false, reasons: ["unreadable_figures", "unstamped"] });
  });
});

describe("F2: the library functions", () => {
  for (const [label, value] of MALFORMED) {
    it(`${label}: figureProvenance, seriesProvenance, flaggedValuationMetrics never read it as clean`, () => {
      const series = [row("pe_ratio", value)];
      expect(figureProvenance(series, "FY", "2024-12-31").assessed).toBe(false);
      expect(seriesProvenance(series).assessed).toBe(false);
      expect(seriesProvenance([row("pe_ratio", []), ...series]).assessed).toBe(false);
      expect(flaggedValuationMetrics({ pe_ratio: series }, "FY")).toBeUndefined();
    });

    it(`${label}: resolveValuationDisclosure is incomplete, cause 'unreadable_figures'`, () => {
      const d = resolveValuationDisclosure({
        contributing: ["pe_ratio"], valuation: { pe_ratio: [row("pe_ratio", value)] },
        periodType: "FY", recorded: [],
      });
      expect(d.complete).toBe(false);
      expect(d.reasons).toContain("unreadable_figures");
    });

    it(`${label}: buildSnapshot freezes it as not assessed`, () => {
      const s = buildSnapshot({ pe_ratio: [row("pe_ratio", value)] as never }, "FY");
      expect(s.pe.provenanceFlags).toBeNull();
    });

    it(`${label}: a stored snapshot holding it migrates to not assessed`, () => {
      const m = migrateSnapshot({
        periodType: "FY", provenanceVersion: 2,
        pe: { value: 20, periodEnd: "2024-12-31", price: 1, priceDate: "2025-01-01", provenanceFlags: value },
      });
      expect(m!.pe.provenanceFlags).toBeNull();
    });
  }

  it("a known warning on a valid row is kept beside an unreadable row", () => {
    const d = resolveValuationDisclosure({
      contributing: ["pe_ratio"],
      valuation: { pe_ratio: [row("pe_ratio", [FLAG]), { ...row("pe_ratio", null), end: "2023-12-31" }] },
      periodType: "FY", recorded: [],
    });
    expect(d.flagged).toEqual(["pe_ratio"]);
    expect(d.complete).toBe(false);
  });

  it("valid data behaves exactly as before", () => {
    expect(seriesProvenance([row("pe_ratio", [])])).toEqual({ assessed: true, flags: [] });
    expect(seriesProvenance([row("pe_ratio", [FLAG])])).toEqual({ assessed: true, flags: [FLAG] });
    expect(buildSnapshot({ pe_ratio: [row("pe_ratio", [])] as never }, "FY").pe.provenanceFlags).toEqual([]);
    expect(buildSnapshot({ pe_ratio: [row("pe_ratio", [FLAG])] as never }, "FY").pe.provenanceFlags).toEqual([FLAG]);
  });
});

// ---------------------------------------------------------------------------
// F2 consistency: the SAME malformed figure, every consumer, the same answer
// ---------------------------------------------------------------------------

describe("F2 consistency across consumers", () => {
  const valuacion = MODULES.find((m) => m.slug === "valuacion")!;
  const insight = (metric: string): ValuationInsight => ({
    topic: metric, metric, period_type: "FY", fiscal_year: 2024, end: "2024-12-31",
    level: "fair", headline: "h", detail: "d", evidence: [],
  });
  const UNREADABLE = UNASSESSED_REASON_COPY.unreadable_figures;

  for (const [label, value] of MALFORMED) {
    describe(`provenance_flags = ${label}`, () => {
      const valuation: CalculatedByMetric = {
        pe_ratio: [row("pe_ratio", value)],
        price_to_book: [row("price_to_book", [])],
        fcf_yield: [row("fcf_yield", [])],
      };

      const surfaces: [string, () => string][] = [
        ["AnalysisModule", () => html(
          <AnalysisModuleView ticker="T" module={valuacion} calculated={{}} valuation={valuation}
            insights={[]} valuationInsights={[]} periodType="FY" periodEnd="2024-12-31" />,
        )],
        ["ValuationSection", () => html(
          <ValuationSection period={FY_2024} insights={[insight("pe_ratio"), insight("price_to_book")]} valuation={valuation} />,
        )],
        ["SynthesisSection", () => html(
          <SynthesisSection synthesis={reading()} read={null} valuation={valuation} periodType="FY" />,
        )],
        ["MetricsExplorer", () => html(
          <MetricsExplorer
            calculated={{ gross_margin: [row("gross_margin", value)], operating_margin: [row("operating_margin", [])] }}
            periodType="FY"
          />,
        )],
      ];

      for (const [name, render] of surfaces) {
        it(`${name}: renders, says not assessed with the unreadable cause, never clean`, () => {
          let out = "";
          expect(render).not.toThrow();
          out = render();
          expect(out).toContain(UNASSESSED);
          expect(out).toContain(UNREADABLE);
          // The malformed value is never shown as a flag either.
          expect(out).not.toContain(FLAGGED);
          expect(out).not.toContain('data-testid="provenance-cell-marker"');
        });
      }

      it("SnapshotCard path: frozen as not assessed", () => {
        expect(buildSnapshot(valuation as never, "FY").pe.provenanceFlags).toBeNull();
      });
    });
  }

  it("the ValuationSection card for the clean metric stays clean beside the malformed one", () => {
    const out = html(
      <ValuationSection period={FY_2024}
        insights={[insight("pe_ratio"), insight("price_to_book")]}
        valuation={{ pe_ratio: [row("pe_ratio", null)], price_to_book: [row("price_to_book", [])] }}
      />,
    );
    // Section note + the P/E card: two notes. The P/B card: none.
    expect(out.split(UNASSESSED).length - 1).toBe(2);
  });

  it("a SynthesisSection flagged metric stays visible beside an unreadable one", () => {
    const out = html(
      <SynthesisSection
        synthesis={reading()} read={null} periodType="FY"
        valuation={{ pe_ratio: [row("pe_ratio", [FLAG])], price_to_book: [row("price_to_book", null)] }}
      />,
    );
    expect(out).toContain(AGGREGATE);
    expect(out).toContain("(P/E)");
    expect(out).toContain(UNASSESSED_REASON_COPY.unreadable_figures);
  });
});

// ---------------------------------------------------------------------------
// F1: CompanyGrid, every shape of disclosed_metrics
// ---------------------------------------------------------------------------

describe("F1: CompanyGrid disclosed_metrics", () => {
  const G_UNASSESSED = 'data-testid="grid-provenance-unassessed"';
  const G_FLAGGED = 'data-testid="grid-provenance-marker"';
  const card = (over: Record<string, unknown>) =>
    html(<CompanyCard company={{ ticker: "T", name: "T", cik: 1 }} synthesis={reading(over)} />);

  it("[] -> assessed clean: no marker", () => {
    const out = card({ disclosed_metrics: [] });
    expect(out).not.toContain(G_UNASSESSED);
    expect(out).not.toContain(G_FLAGGED);
  });

  it("valid non-empty list -> flagged only", () => {
    const out = card({ disclosed_metrics: ["pe_ratio"] });
    expect(out).toContain(G_FLAGGED);
    expect(out).not.toContain(G_UNASSESSED);
  });

  for (const [label, value] of [["absent", undefined], ["null", null]] as [string, unknown][]) {
    it(`${label} -> not assessed, cause 'no record'`, () => {
      const out = card(value === undefined ? { disclosed_metrics: undefined } : { disclosed_metrics: value });
      expect(out).toContain(G_UNASSESSED);
      expect(out).toContain(UNASSESSED_REASON_COPY.no_record);
      expect(out).not.toContain(G_FLAGGED);
    });
  }

  for (const [label, value] of MALFORMED.filter(([l]) => l !== "null")) {
    it(`${label} -> not assessed, cause 'unreadable record', never clean`, () => {
      const out = card({ disclosed_metrics: value });
      expect(out).toContain(G_UNASSESSED);
      expect(out).toContain(UNASSESSED_REASON_COPY.unreadable_record);
      // Not read as a warning either: a malformed record names nothing.
      expect(out).not.toContain(G_FLAGGED);
      expect(out).not.toBe(card({ disclosed_metrics: [] }));
    });
  }

  it("engine mismatch -> not assessed even with []", () => {
    const out = card({ disclosed_metrics: [], metrics_expected: 4 });
    expect(out).toContain(G_UNASSESSED);
    expect(out).toContain(UNASSESSED_REASON_COPY.engine_mismatch);
  });

  it("recordOnlyDisclosure matches the card for every shape", () => {
    expect(recordOnlyDisclosure({ missing_metrics: [], metrics_expected: 3, disclosed_metrics: [] }))
      .toEqual({ flagged: [], complete: true, reasons: [] });
    for (const [, value] of MALFORMED.filter(([l]) => l !== "null")) {
      const d = recordOnlyDisclosure({ missing_metrics: [], metrics_expected: 3, disclosed_metrics: value });
      expect(d.complete).toBe(false);
      expect(d.flagged).toEqual([]);
    }
  });
});

// ---------------------------------------------------------------------------
// F3: unknown or missing reading fields
// ---------------------------------------------------------------------------

describe("F3: unknown or missing reading fields never crash and never fabricate", () => {
  const DIRECTION_LABELS = ["Barata", "Cara", "En línea", "Mixta"];
  const synthesis = (over: Record<string, unknown>, bq: unknown = null) =>
    html(<SynthesisSection synthesis={reading(over, bq)} read={null} valuation={null} periodType="FY" />);

  for (const [label, value] of [
    ["missing", undefined], ["null", null], ["unknown", "bullish"], ["a number", 7], ["an object", {}],
  ] as [string, unknown][]) {
    it(`direction ${label}: renders 'No interpretable', no direction label`, () => {
      let out = "";
      expect(() => {
        out = synthesis({ direction: value });
      }).not.toThrow();
      expect(out).toContain('data-testid="valuation-direction-unreadable"');
      for (const l of DIRECTION_LABELS) expect(out).not.toContain(`>${l}<`);
    });

    it(`direction ${label}: the grid card says 'No interpretable', not 'Sin evidencia'`, () => {
      const out = html(<CompanyCard company={{ ticker: "T", name: "T", cik: 1 }} synthesis={reading({ direction: value })} />);
      expect(out).toContain('data-testid="grid-reading-unreadable"');
      // Negocio has no reading here (null), so it alone says "Sin evidencia";
      // the present-but-unreadable Valuación reading must not.
      expect(out.split("Sin evidencia").length - 1).toBe(1);
    });
  }

  it("valid reading text is preserved beside an unreadable direction", () => {
    const out = synthesis({ direction: "bullish" });
    expect(out).toContain("Basado en 2 de 3 métricas disponibles");
    expect(out).toContain(">label</p>"); // synthesis.label, the reading's own text
  });

  it("a valid direction still renders its own label", () => {
    expect(synthesis({ direction: "rich" })).toContain(">Cara<");
  });

  it("malformed coverage counts are omitted, never printed as 'undefined'", () => {
    const out = synthesis({ metrics_available: "two", metrics_expected: undefined });
    expect(out).not.toContain("undefined");
    expect(out).not.toContain("Basado en");
  });

  it("an unknown business quality renders 'No interpretable', not an empty amber 'Mixta' line", () => {
    const bq = { period_type: "FY", fiscal_year: 2024, end: "2024-12-31", quality: "great", dimensions_available: 4, dimensions_expected: 5 };
    const out = synthesis({}, bq);
    expect(out).toContain('data-testid="business-quality-unreadable"');
    expect(out).toContain("Basado en 4 de 5 dimensiones disponibles");
    const grid = html(<CompanyCard company={{ ticker: "T", name: "T", cik: 1 }} synthesis={reading({}, bq)} />);
    expect(grid).toContain('data-testid="grid-reading-unreadable"');
  });

  it("a malformed label does not crash", () => {
    const r = { ...reading(), label: 42 } as unknown as SynthesisResult;
    expect(() => html(<SynthesisSection synthesis={r} read={null} />)).not.toThrow();
  });

  it("ValuationInsightCard: an unknown level renders a neutral badge, no crash", () => {
    const i = { topic: "pe", metric: "pe_ratio", period_type: "FY", fiscal_year: 2024, end: "2024-12-31",
      level: "sky-high", headline: "h", detail: "d", evidence: [] } as unknown as ValuationInsight;
    let out = "";
    expect(() => {
      out = html(<ValuationInsightCard insight={i} series={[row("pe_ratio", [])]} />);
    }).not.toThrow();
    expect(out).toContain("No interpretable");
    for (const l of ["Alto", "En línea", "Bajo"]) expect(out).not.toContain(`>${l}<`);
  });
});
