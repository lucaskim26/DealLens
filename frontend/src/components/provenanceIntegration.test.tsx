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
  PROVENANCE_FLAG_COPY,
  RESTATED_VALUE_PRE_RESTATEMENT_PRICE,
} from "../lib/provenanceFlags";
import { buildSnapshot } from "../lib/analysisStore";
import { MODULES } from "../lib/modules";
import { AnalysisModuleView } from "./analysis/AnalysisModule";
import { SnapshotCard } from "./analysis/SnapshotCard";
import { ValuationSection } from "./ValuationSection";
import { MetricsExplorer } from "./MetricsExplorer";
import { SynthesisSection } from "./SynthesisSection";
import { CompanyCard } from "./CompanyGrid";

const FY_2024 = { type: "FY" as const, end: "2024-12-31" };

// Milestone 16.2: the provenance contract at each of the five places that
// render it.
//
// ProvenanceNote.test.tsx proves the note renders each state correctly WHEN
// HANDED that state. This file proves each consumer HANDS it the right one:
// that a consumer built from published rows turns
//
//     provenance_flags: []           into "assessed, clean"   (nothing shown)
//     provenance_flags: [flag]       into "flagged"           (the copy shown)
//     provenance_flags absent        into "not assessed"      (its own note)
//
// and, for every aggregate, that ONE unassessed contributor makes the whole
// aggregate unassessed rather than letting the stamped rows speak for it.
//
// Each consumer is rendered with renderToStaticMarkup and only its
// provenance markers are asserted -- by the data-testid each state carries,
// plus the copy where the testid is shared. Nothing here tests layout.
//
// The three gaps this file first found (snapshot, synthesis precedence,
// company grid) were written as `it.fails`; the 16.2 remediation closed
// them and they are ordinary tests now. Snapshot serialization and
// migration are covered in lib/snapshotProvenance.test.tsx.

// The two contexts are replaced with the minimum each component reads. A
// "loading" data state means no gaps index and no derivations, which is
// exactly what isolates the provenance logic from the rest of the page.
vi.mock("../data/DealLensDataContext", () => ({
  useDealLensData: () => ({
    state: { status: "loading" },
    period: "FY",
    setPeriod: () => {},
    availablePeriods: ["FY"],
    ticker: "TEST",
  }),
}));
vi.mock("../data/AnalysisStoreContext", () => ({
  useAnalysisStore: () => ({
    current: () => null,
    setAssessment: () => {},
    setNotes: () => {},
  }),
}));

const FLAG = RESTATED_VALUE_PRE_RESTATEMENT_PRICE;
const FLAG_SHORT = PROVENANCE_FLAG_COPY[FLAG].short;

const UNASSESSED = 'data-testid="provenance-unassessed"';
const FLAGGED = 'data-testid="provenance-flags"';
const AGGREGATE = 'data-testid="provenance-aggregate"';
const CELL_MARKER = 'data-testid="provenance-cell-marker"';
const GRID_MARKER = 'data-testid="grid-provenance-marker"';

/** `"absent"` is a row published before the field existed. */
type Flags = string[] | "absent";

function row(
  metric: string,
  end: string,
  flags: Flags,
  periodType: CalculatedMetric["period_type"] = "FY",
): CalculatedMetric {
  return {
    metric,
    label: metric,
    period_type: periodType,
    fiscal_year: Number(end.slice(0, 4)),
    end,
    value: 0.25,
    unit: "ratio",
    inputs: [
      {
        metric: "market_price", period_type: periodType,
        fiscal_year: Number(end.slice(0, 4)), end, value: 100,
        revision_type: "original", derived: false,
      },
    ],
    ...(flags === "absent" ? {} : { provenance_flags: flags }),
  };
}

/** Two periods of one metric, both with the same provenance. */
function series(metric: string, flags: Flags, periodType: CalculatedMetric["period_type"] = "FY") {
  return [
    row(metric, "2023-12-31", flags, periodType),
    row(metric, "2024-12-31", flags, periodType),
  ];
}

function html(el: ReactElement): string {
  return renderToStaticMarkup(<MemoryRouter>{el}</MemoryRouter>);
}

function count(haystack: string, needle: string): number {
  return haystack.split(needle).length - 1;
}

/** The three states are mutually exclusive in what they render. */
function expectClean(out: string) {
  expect(out).not.toContain(UNASSESSED);
  expect(out).not.toContain(FLAGGED);
  expect(out).not.toContain(AGGREGATE);
  expect(out).not.toContain(FLAG_SHORT);
}
function expectFlagged(out: string) {
  expect(out).toContain(FLAGGED);
  expect(out).toContain(FLAG_SHORT);
  expect(out).not.toContain(UNASSESSED);
}
function expectUnassessed(out: string) {
  expect(out).toContain(UNASSESSED);
  expect(out).not.toContain(FLAGGED);
}

// ---------------------------------------------------------------------------
// 1. AnalysisModule
// ---------------------------------------------------------------------------

describe("1. AnalysisModuleView", () => {
  const valuacion = MODULES.find((m) => m.slug === "valuacion")!;
  const crecimiento = MODULES.find((m) => m.slug === "crecimiento")!;

  function renderModule(
    module: typeof valuacion,
    { calculated = {}, valuation = null }: {
      calculated?: CalculatedByMetric;
      valuation?: CalculatedByMetric | null;
    },
  ) {
    return html(
      <AnalysisModuleView
        ticker="TEST"
        module={module}
        calculated={calculated}
        valuation={valuation}
        insights={[]}
        valuationInsights={[]}
        periodType="FY" periodEnd="2024-12-31"
      />,
    );
  }

  const INTERP_FLAGGED = "Al menos una de las series que sostienen esta lectura";
  const INTERP_UNASSESSED = "no tiene registro de la procedencia de las series";

  it("clean: discloses nothing in Evidencia or Interpretación", () => {
    const out = renderModule(valuacion, {
      valuation: {
        pe_ratio: series("pe_ratio", []),
        price_to_book: series("price_to_book", []),
        fcf_yield: series("fcf_yield", []),
      },
    });
    expectClean(out);
    expect(out).not.toContain(INTERP_FLAGGED);
    expect(out).not.toContain(INTERP_UNASSESSED);
  });

  it("flagged: discloses the flag in Evidencia and qualifies Interpretación", () => {
    const out = renderModule(valuacion, {
      valuation: {
        pe_ratio: [row("pe_ratio", "2023-12-31", []), row("pe_ratio", "2024-12-31", [FLAG])],
        price_to_book: series("price_to_book", []),
        fcf_yield: series("fcf_yield", []),
      },
    });
    expectFlagged(out);
    expect(out).toContain(INTERP_FLAGGED);
    expect(out).not.toContain(INTERP_UNASSESSED);
  });

  it("unassessed: one legacy row makes the whole dimension unassessed -- and the known warning stays", () => {
    // M16.5 (H1). This test used to assert the P/E warning was HIDDEN here
    // (expectUnassessed forbids the flags block). The rule since 16.2 B is
    // that a known warning is never hidden behind a gap, so both are now
    // required: the gap for the dimension, and the P/E flag.
    const out = renderModule(valuacion, {
      valuation: {
        pe_ratio: series("pe_ratio", [FLAG]),
        price_to_book: [row("price_to_book", "2023-12-31", []), row("price_to_book", "2024-12-31", "absent")],
        fcf_yield: series("fcf_yield", []),
      },
    });
    expect(out).toContain(UNASSESSED);
    expect(out).toContain("las cifras de esta dimensión");
    expect(out).toContain(FLAGGED);
    expect(count(out, FLAG_SHORT)).toBe(1);
    // Interpretación states both too.
    expect(out).toContain(INTERP_FLAGGED);
    expect(out).toContain("no tiene registro de la procedencia de parte de las series");
  });

  it("reads calculated-source dimensions from `calculated`, with the same three states", () => {
    const clean = { revenue_yoy_growth: series("revenue_yoy_growth", []), free_cash_flow: series("free_cash_flow", []) };
    expectClean(renderModule(crecimiento, { calculated: clean }));
    expectUnassessed(
      renderModule(crecimiento, {
        calculated: { ...clean, free_cash_flow: series("free_cash_flow", "absent") },
      }),
    );
  });

  it("ignores rows of the other period type", () => {
    const out = renderModule(crecimiento, {
      calculated: {
        revenue_yoy_growth: [...series("revenue_yoy_growth", []), ...series("revenue_yoy_growth", "absent", "Q")],
        free_cash_flow: series("free_cash_flow", []),
      },
    });
    expectClean(out);
  });
});

// ---------------------------------------------------------------------------
// 2. SnapshotCard, fed by buildSnapshot from published rows
// ---------------------------------------------------------------------------

describe("2. SnapshotCard ← buildSnapshot", () => {
  const LEGACY_NOTE = "Procedencia por múltiplo no registrada";

  function snapshotFrom(pe: Flags, pb: Flags = [], fcf: Flags = []) {
    return html(
      <SnapshotCard
        snapshot={buildSnapshot(
          {
            pe_ratio: series("pe_ratio", pe),
            price_to_book: series("price_to_book", pb),
            fcf_yield: series("fcf_yield", fcf),
          },
          "FY",
        )}
      />,
    );
  }

  it("clean: freezes no flag and no caveat", () => {
    const out = snapshotFrom([]);
    expect(out).not.toContain(FLAG_SHORT);
    expect(out).not.toContain(LEGACY_NOTE);
  });

  it("flagged: freezes the flag onto the multiple that carried it, once", () => {
    const out = snapshotFrom([FLAG]);
    expect(count(out, FLAG_SHORT)).toBe(1);
  });

  it("takes the flags of the LATEST period, which is the figure it freezes", () => {
    const out = html(
      <SnapshotCard
        snapshot={buildSnapshot(
          {
            pe_ratio: [row("pe_ratio", "2023-12-31", [FLAG]), row("pe_ratio", "2024-12-31", [])],
          },
          "FY",
        )}
      />,
    );
    expect(out).not.toContain(FLAG_SHORT);
  });

  // Was a KNOWN GAP: buildSnapshot wrote `provenance_flags ?? []`, so a
  // figure nobody assessed was frozen exactly as a clean one.
  it("unassessed: a figure frozen without provenance does not render as clean", () => {
    const out = snapshotFrom("absent", "absent", "absent");
    expect(out).not.toBe(snapshotFrom([], [], []));
    expect(count(out, 'data-testid="snapshot-provenance-unassessed"')).toBe(3);
    expect(out).not.toContain(FLAG_SHORT);
  });

  it("mixed: only the unassessed multiple says so", () => {
    const out = snapshotFrom([], [FLAG], "absent");
    expect(count(out, 'data-testid="snapshot-provenance-unassessed"')).toBe(1);
    expect(count(out, FLAG_SHORT)).toBe(1);
  });
});

// ---------------------------------------------------------------------------
// 3. ValuationSection / ValuationInsightCard
// ---------------------------------------------------------------------------

describe("3. ValuationSection + ValuationInsightCard", () => {
  function insight(metric: string): ValuationInsight {
    return {
      topic: `${metric}_vs_history`,
      metric,
      period_type: "FY",
      fiscal_year: 2024,
      end: "2024-12-31",
      level: "fair",
      headline: `${metric} headline`,
      detail: "detail",
      evidence: [
        { metric, period_type: "FY", fiscal_year: 2023, end: "2023-12-31", value: 20, derived: false },
        { metric, period_type: "FY", fiscal_year: 2024, end: "2024-12-31", value: 21, derived: false },
      ],
    };
  }
  const INSIGHTS = [insight("pe_ratio"), insight("price_to_book")];
  const SECTION_UNASSESSED = "no tiene registro de la procedencia de estos múltiplos";
  const CARD_UNASSESSED = "no tiene registro de la procedencia de los múltiplos de esta tarjeta";

  function section(valuation: CalculatedByMetric | null | undefined) {
    return html(<ValuationSection period={FY_2024} insights={INSIGHTS} valuation={valuation} />);
  }

  it("clean: neither the section nor any card discloses anything", () => {
    expectClean(
      section({ pe_ratio: series("pe_ratio", []), price_to_book: series("price_to_book", []) }),
    );
  });

  it("flagged: the section note AND the affected card disclose; the other card does not", () => {
    const out = section({
      pe_ratio: series("pe_ratio", [FLAG]),
      price_to_book: series("price_to_book", []),
    });
    expectFlagged(out);
    // Once in the section's block note, once inline on the P/E card --
    // and not a third time on the Price-to-Book card.
    expect(count(out, FLAG_SHORT)).toBe(2);
  });

  it("unassessed: no valuation figures loaded -> section and every card unassessed", () => {
    for (const valuation of [undefined, null]) {
      const out = section(valuation);
      expectUnassessed(out);
      expect(count(out, SECTION_UNASSESSED)).toBe(1);
      expect(count(out, CARD_UNASSESSED)).toBe(2);
    }
  });

  it("aggregate: one unassessed metric makes the SECTION unassessed, even beside a flagged one", () => {
    const out = section({
      pe_ratio: series("pe_ratio", [FLAG]),
      price_to_book: [row("price_to_book", "2023-12-31", []), row("price_to_book", "2024-12-31", "absent")],
    });
    // Section: unassessed, never the flattering "only P/E is flagged" --
    // AND (M16.5, H1) the P/E warning stays in the section note. This used
    // to expect it only on the card, i.e. dropped from the section. Since
    // a warning IS known, the section's gap is for "parte de" the multiples.
    expect(count(out, "no tiene registro de la procedencia de parte de estos múltiplos")).toBe(1);
    expect(count(out, SECTION_UNASSESSED)).toBe(0);
    // Cards: each reports its own state.
    expect(count(out, FLAG_SHORT)).toBe(2); // section block + the P/E card, inline
    expect(count(out, CARD_UNASSESSED)).toBe(1); // the P/B card
  });

  it("aggregate: a metric with an insight but no published series is unassessed", () => {
    const out = section({ pe_ratio: series("pe_ratio", []) });
    expect(count(out, SECTION_UNASSESSED)).toBe(1);
    expect(count(out, CARD_UNASSESSED)).toBe(1);
  });
});

// ---------------------------------------------------------------------------
// 4. MetricsExplorer / MetricsTable
// ---------------------------------------------------------------------------

describe("4. MetricsExplorer + MetricsTable", () => {
  const TABLE_UNASSESSED = "no tiene registro de la procedencia de las métricas de esta tabla";

  function base(flags: Flags = []): CalculatedByMetric {
    return {
      gross_margin: series("gross_margin", flags),
      operating_margin: series("operating_margin", []),
      current_ratio: series("current_ratio", [], "instant-FY"),
    };
  }
  function explorer(calculated: CalculatedByMetric) {
    return html(<MetricsExplorer calculated={calculated} periodType="FY" />);
  }

  it("clean: no section note and no cell marker", () => {
    const out = explorer(base());
    expectClean(out);
    expect(out).not.toContain(CELL_MARKER);
  });

  it("flagged: section note AND a marker on exactly the flagged cells", () => {
    const out = explorer({
      ...base(),
      gross_margin: [row("gross_margin", "2023-12-31", []), row("gross_margin", "2024-12-31", [FLAG])],
    });
    expectFlagged(out);
    expect(count(out, CELL_MARKER)).toBe(1);
  });

  it("unassessed: one legacy row makes the table unassessed, with no cell marker", () => {
    const out = explorer({
      ...base(),
      operating_margin: [row("operating_margin", "2023-12-31", []), row("operating_margin", "2024-12-31", "absent")],
    });
    expectUnassessed(out);
    expect(out).toContain(TABLE_UNASSESSED);
    expect(out).not.toContain(CELL_MARKER);
  });

  it("unassessed: an instant (balance-sheet) metric is checked under its instant period type", () => {
    const out = explorer({ ...base(), current_ratio: series("current_ratio", "absent", "instant-FY") });
    expect(out).toContain(TABLE_UNASSESSED);
  });

  it("ignores legacy rows of the other period type", () => {
    const out = explorer({
      ...base(),
      operating_margin: [...series("operating_margin", []), ...series("operating_margin", "absent", "Q")],
      current_ratio: [...series("current_ratio", [], "instant-FY"), ...series("current_ratio", "absent", "instant-Q")],
    });
    expectClean(out);
  });
});

// ---------------------------------------------------------------------------
// 5. SynthesisSection / CompanyGrid -- the aggregate valuation reading
// ---------------------------------------------------------------------------

function synthesisWith(disclosed: string[] | null | undefined): SynthesisResult {
  return {
    period_type: "FY",
    fiscal_year: 2024,
    end: "2024-12-31",
    business_quality: null,
    valuation: {
      period_type: "FY",
      fiscal_year: 2024,
      end: "2024-12-31",
      direction: "fair",
      metrics_available: 2,
      metrics_expected: 3,
      missing_metrics: ["fcf_yield"],
      ...(disclosed === undefined ? {} : { disclosed_metrics: disclosed }),
    },
    label: "label",
  };
}

describe("5a. SynthesisSection", () => {
  const READING_UNASSESSED = "no tiene registro de la procedencia de las métricas detrás de esta lectura";
  const PART_UNASSESSED = "no tiene registro de la procedencia de parte de las métricas detrás de esta lectura";

  function synthesis(
    valuation: CalculatedByMetric | null,
    disclosed: string[] | null | undefined,
  ) {
    return html(
      <SynthesisSection
        synthesis={synthesisWith(disclosed)}
        read={null}
        valuation={valuation}
        periodType="FY"
      />,
    );
  }

  // The reading rests on pe_ratio and price_to_book (fcf_yield is missing).
  const CLEAN_FIGURES = { pe_ratio: series("pe_ratio", []), price_to_book: series("price_to_book", []) };

  describe("figures fully assessed", () => {
    it("clean figures + record absent/null/[] -> clean", () => {
      for (const disclosed of [undefined, null, []]) {
        expectClean(synthesis(CLEAN_FIGURES, disclosed));
      }
    });

    it("flagged figure + record absent -> flagged, named by its label", () => {
      const out = synthesis({ ...CLEAN_FIGURES, pe_ratio: series("pe_ratio", [FLAG]) }, undefined);
      expect(out).toContain(AGGREGATE);
      expect(out).toContain("(P/E)");
      expect(out).not.toContain(UNASSESSED);
    });

    it("flagged figure + record [] -> flagged (the figures' warning is not lost)", () => {
      const out = synthesis({ ...CLEAN_FIGURES, pe_ratio: series("pe_ratio", [FLAG]) }, []);
      expect(out).toContain("(P/E)");
      expect(out).not.toContain(UNASSESSED);
    });

    it("clean figures + record [metric] -> flagged (the record's warning is not lost)", () => {
      // Remediation B: a known warning from EITHER source is kept. The
      // record describes the reading on screen; clean figures from an older
      // valuation.json cannot erase it. (Before the remediation the figures
      // won outright and this rendered as clean.)
      const out = synthesis(CLEAN_FIGURES, ["price_to_book"]);
      expect(out).toContain("(Precio/valor libro)");
      expect(out).not.toContain(UNASSESSED);
    });

    it("warnings from both sources are merged, deduplicated", () => {
      const out = synthesis(
        { ...CLEAN_FIGURES, pe_ratio: series("pe_ratio", [FLAG]) },
        ["pe_ratio", "price_to_book"],
      );
      expect(out).toContain("(P/E, Precio/valor libro)");
    });

    it("a record flag on a NON-contributing metric is not disclosed", () => {
      // fcf_yield is in missing_metrics: it contributed nothing to this
      // reading, so a flag on it is a disclosure about something else.
      expectClean(synthesis(CLEAN_FIGURES, ["fcf_yield"]));
    });
  });

  describe("figures present but unassessed (synthesis.json newer than valuation.json)", () => {
    const LEGACY_PB = { pe_ratio: series("pe_ratio", []), price_to_book: series("price_to_book", "absent") };

    it("+ record [] -> unassessed, never fully assessed (was the KNOWN GAP)", () => {
      const out = synthesis(LEGACY_PB, []);
      expect(out).toContain(READING_UNASSESSED);
      expect(out).not.toContain(AGGREGATE);
    });

    it("+ record absent or null -> unassessed", () => {
      for (const disclosed of [undefined, null]) {
        const out = synthesis(LEGACY_PB, disclosed);
        expect(out).toContain(READING_UNASSESSED);
        expect(out).not.toContain(AGGREGATE);
      }
    });

    it("+ record [metric] -> the known warning AND the gap, both shown", () => {
      const out = synthesis(LEGACY_PB, ["price_to_book"]);
      expect(out).toContain(AGGREGATE);
      expect(out).toContain("(Precio/valor libro)");
      expect(out).toContain(PART_UNASSESSED);
    });

    it("a flag on a stamped figure is kept beside an unassessed one", () => {
      // Remediation B: a missing field never overrides a known warning.
      // (Before the remediation this rendered "unassessed" alone and the
      // P/E warning disappeared.)
      for (const disclosed of [undefined, null, []]) {
        const out = synthesis(
          { pe_ratio: series("pe_ratio", [FLAG]), price_to_book: series("price_to_book", "absent") },
          disclosed,
        );
        expect(out).toContain("(P/E)");
        expect(out).toContain(PART_UNASSESSED);
      }
    });

    it("one legacy row inside an otherwise stamped series is enough", () => {
      const out = synthesis(
        {
          pe_ratio: series("pe_ratio", []),
          price_to_book: [row("price_to_book", "2023-12-31", []), row("price_to_book", "2024-12-31", "absent")],
        },
        [],
      );
      expect(out).toContain(READING_UNASSESSED);
    });
  });

  describe("missing valuation DATA is not missing provenance", () => {
    it("no figures loaded: the record decides -- null/absent unassessed, [] clean, list flagged", () => {
      expect(synthesis(null, null)).toContain(READING_UNASSESSED);
      expect(synthesis(null, undefined)).toContain(READING_UNASSESSED);
      expectClean(synthesis(null, []));
      const out = synthesis(null, ["price_to_book"]);
      expect(out).toContain(AGGREGATE);
      expect(out).toContain("(Precio/valor libro)");
    });

    it("figures loaded but none for this period: the record decides", () => {
      const qOnly = { pe_ratio: series("pe_ratio", [], "Q"), price_to_book: series("price_to_book", [], "Q") };
      expect(synthesis(qOnly, undefined)).toContain(READING_UNASSESSED);
      expectClean(synthesis(qOnly, []));
    });

    it("one contributing metric has figures, the other has none: each resolved on its own", () => {
      const peOnly = { pe_ratio: series("pe_ratio", []) };
      // P/B has no figures -> the record speaks for it.
      expectClean(synthesis(peOnly, []));
      expect(synthesis(peOnly, ["price_to_book"])).toContain("(Precio/valor libro)");
      // ...and with no record, P/B is unassessed even though P/E is clean.
      expect(synthesis(peOnly, undefined)).toContain(READING_UNASSESSED);
    });
  });

  it("option B: the reading itself is unchanged by any disclosure state", () => {
    const cases: [CalculatedByMetric | null, string[] | null | undefined][] = [
      [CLEAN_FIGURES, []],
      [{ ...CLEAN_FIGURES, pe_ratio: series("pe_ratio", [FLAG]) }, undefined],
      [{ pe_ratio: series("pe_ratio", []), price_to_book: series("price_to_book", "absent") }, []],
      [null, null],
    ];
    for (const [valuation, disclosed] of cases) {
      const out = synthesis(valuation, disclosed);
      expect(out).toContain("En línea");
      expect(out).toContain("Basado en 2 de 3 métricas disponibles");
    }
  });
});

describe("5b. CompanyGrid card", () => {
  const GRID_UNASSESSED = 'data-testid="grid-provenance-unassessed"';

  function card(disclosed: string[] | null | undefined) {
    return html(
      <CompanyCard
        company={{ ticker: "TEST", name: "Test Co", cik: 1 }}
        synthesis={synthesisWith(disclosed)}
      />,
    );
  }

  it("flagged: shows the flagged marker only", () => {
    const out = card(["pe_ratio"]);
    expect(out).toContain(GRID_MARKER);
    expect(out).not.toContain(GRID_UNASSESSED);
  });

  it("clean ([]): no marker of either kind", () => {
    const out = card([]);
    expect(out).not.toContain(GRID_MARKER);
    expect(out).not.toContain(GRID_UNASSESSED);
  });

  it("unassessed (absent or null): the unassessed marker, never the flagged one", () => {
    for (const disclosed of [undefined, null]) {
      const out = card(disclosed);
      expect(out).toContain(GRID_UNASSESSED);
      expect(out).toContain("Procedencia no evaluada");
      expect(out).not.toContain(GRID_MARKER);
    }
  });

  it("unassessed renders differently from assessed-clean (was the KNOWN GAP)", () => {
    expect(card(undefined)).not.toBe(card([]));
    expect(card(null)).not.toBe(card([]));
  });

  it("no valuation reading: no provenance marker at all", () => {
    const out = html(
      <CompanyCard
        company={{ ticker: "TEST", name: "Test Co", cik: 1 }}
        synthesis={{ ...synthesisWith(undefined), valuation: null }}
      />,
    );
    expect(out).toContain("Sin evidencia");
    expect(out).not.toContain(GRID_MARKER);
    expect(out).not.toContain(GRID_UNASSESSED);
  });

  it("the reading shown is unchanged by any disclosure state", () => {
    for (const disclosed of [undefined, null, [], ["pe_ratio"]]) {
      expect(card(disclosed)).toContain("En línea");
    }
  });
});

// ---------------------------------------------------------------------------
// Milestone 16.3 (D2): AnalysisModule -- missing figures are not clean, and
// balance-sheet (instant) figures are part of the dimension.
// ---------------------------------------------------------------------------

describe("1b. AnalysisModuleView -- M16.3 D2", () => {
  const bySlug = (slug: string) => MODULES.find((m) => m.slug === slug)!;
  const READING_UNASSESSED = "no tiene registro de la procedencia de las series";

  function vInsight(metric: string): ValuationInsight {
    return {
      topic: `${metric}_vs_history`, metric, period_type: "FY", fiscal_year: 2024,
      end: "2024-12-31", level: "fair", headline: `${metric} reading`, detail: "d",
      evidence: [],
    };
  }

  function renderModule(
    slug: string,
    { calculated = {}, valuation = null, valuationInsights = [] }: {
      calculated?: CalculatedByMetric;
      valuation?: CalculatedByMetric | null;
      valuationInsights?: ValuationInsight[];
    },
  ) {
    return html(
      <AnalysisModuleView
        ticker="TEST"
        module={bySlug(slug)}
        calculated={calculated}
        valuation={valuation}
        insights={[]}
        valuationInsights={valuationInsights}
        periodType="FY" periodEnd="2024-12-31"
      />,
    );
  }

  describe("missing figures", () => {
    it("a dimension that needs figures and has none is NOT clean (was: assessed, nothing shown)", () => {
      const out = renderModule("valuacion", { valuation: null });
      expectUnassessed(out);
      expect(out).toContain(READING_UNASSESSED);
    });

    it("an empty valuation object is the same as none", () => {
      expectUnassessed(renderModule("valuacion", { valuation: {} }));
    });

    it("readings shown without the figures behind them are unassessed", () => {
      // valuation_insights.json present, valuation.json not: the readings
      // render, and nothing that was assessed stands behind them.
      const out = renderModule("valuacion", {
        valuation: null,
        valuationInsights: [vInsight("pe_ratio")],
      });
      expect(out).toContain("pe_ratio reading");
      expectUnassessed(out);
      expect(out).toContain(READING_UNASSESSED);
    });

    it("a reading for one metric with no figures makes the dimension unassessed even when another metric is clean", () => {
      const out = renderModule("valuacion", {
        valuation: { price_to_book: series("price_to_book", []), fcf_yield: series("fcf_yield", []) },
        valuationInsights: [vInsight("pe_ratio")],
      });
      expectUnassessed(out);
    });

    it("a metric with neither figures nor readings is missing DATA: the other figures still decide", () => {
      // Nothing on screen rests on pe_ratio here; the evidence-quality badge
      // reports the gap. The figures that ARE shown were assessed clean.
      expectClean(
        renderModule("valuacion", {
          valuation: { price_to_book: series("price_to_book", []), fcf_yield: series("fcf_yield", []) },
        }),
      );
    });

    it("a dimension that needs no figures (Negocio) discloses nothing", () => {
      const out = renderModule("negocio", {});
      expectClean(out);
      expect(out).not.toContain(READING_UNASSESSED);
    });
  });

  describe("assessed figures keep their states", () => {
    it("explicitly assessed, no flags -> clean", () => {
      expectClean(
        renderModule("valuacion", {
          valuation: {
            pe_ratio: series("pe_ratio", []),
            price_to_book: series("price_to_book", []),
            fcf_yield: series("fcf_yield", []),
          },
          valuationInsights: [vInsight("pe_ratio")],
        }),
      );
    });

    it("flagged -> the warning, unchanged", () => {
      const out = renderModule("valuacion", {
        valuation: {
          pe_ratio: series("pe_ratio", [FLAG]),
          price_to_book: series("price_to_book", []),
          fcf_yield: series("fcf_yield", []),
        },
      });
      expectFlagged(out);
    });

    it("the readings themselves are rendered identically in every provenance state", () => {
      for (const valuation of [
        null,
        { pe_ratio: series("pe_ratio", []) },
        { pe_ratio: series("pe_ratio", [FLAG]) },
        { pe_ratio: series("pe_ratio", "absent") },
      ]) {
        const out = renderModule("valuacion", { valuation, valuationInsights: [vInsight("pe_ratio")] });
        expect(out).toContain("pe_ratio reading");
      }
    });
  });

  describe("balance-sheet (instant) figures belong to the dimension", () => {
    // Riesgo = current_ratio (instant), leverage_ratio (instant), free_cash_flow.
    const fcf = { free_cash_flow: series("free_cash_flow", []) };

    it("an unstamped instant figure makes the dimension unassessed (was: silently ignored)", () => {
      const out = renderModule("riesgo", {
        calculated: {
          ...fcf,
          current_ratio: series("current_ratio", "absent", "instant-FY"),
          leverage_ratio: series("leverage_ratio", [], "instant-FY"),
        },
      });
      expectUnassessed(out);
    });

    it("a flagged instant figure is disclosed (was: silently ignored)", () => {
      const out = renderModule("riesgo", {
        calculated: {
          ...fcf,
          current_ratio: series("current_ratio", [FLAG], "instant-FY"),
          leverage_ratio: series("leverage_ratio", [], "instant-FY"),
        },
      });
      expectFlagged(out);
    });

    it("stamped instant figures are clean", () => {
      expectClean(
        renderModule("riesgo", {
          calculated: {
            ...fcf,
            current_ratio: series("current_ratio", [], "instant-FY"),
            leverage_ratio: series("leverage_ratio", [], "instant-FY"),
          },
        }),
      );
    });

    it("instant figures of the OTHER period are still ignored", () => {
      expectClean(
        renderModule("riesgo", {
          calculated: {
            ...fcf,
            current_ratio: [
              ...series("current_ratio", [], "instant-FY"),
              ...series("current_ratio", "absent", "instant-Q"),
            ],
            leverage_ratio: series("leverage_ratio", [], "instant-FY"),
          },
        }),
      );
    });
  });
});

// ---------------------------------------------------------------------------
// Milestone 16.3 (D1): SynthesisSection meets a reading from an engine whose
// metric list differs from this bundle's.
// ---------------------------------------------------------------------------

describe("5c. SynthesisSection -- M16.3 D1 runtime guard", () => {
  const PART_UNASSESSED = "no tiene registro de la procedencia de parte de las métricas detrás de esta lectura";
  const READING_UNASSESSED = "no tiene registro de la procedencia de las métricas detrás de esta lectura";
  const CLEAN = { pe_ratio: series("pe_ratio", []), price_to_book: series("price_to_book", []) };

  function render(over: Partial<NonNullable<SynthesisResult["valuation"]>>, valuation: CalculatedByMetric | null = CLEAN) {
    const base = synthesisWith([]);
    return html(
      <SynthesisSection
        synthesis={{ ...base, valuation: { ...base.valuation!, ...over } }}
        read={null}
        valuation={valuation}
        periodType="FY"
      />,
    );
  }

  it("matching engine, clean figures, record [] -> clean (the guard does not fire)", () => {
    expectClean(render({}));
  });

  it("a newer engine's warning on a metric this bundle cannot name is SHOWN, with the gap", () => {
    const out = render({ metrics_expected: 4, metrics_available: 3, disclosed_metrics: ["ev_ebitda"] });
    expect(out).toContain(AGGREGATE);
    expect(out).toContain("ev_ebitda");
    expect(out).toContain(PART_UNASSESSED);
  });

  it("a newer engine with clean figures and record [] is never 'fully assessed'", () => {
    const out = render({ metrics_expected: 4 });
    expect(out).toContain(READING_UNASSESSED);
    expect(out).not.toContain(AGGREGATE);
  });

  it("an unknown metric named only as missing also fails verification", () => {
    const out = render({ missing_metrics: ["fcf_yield", "ev_ebitda"] });
    expect(out).toContain(READING_UNASSESSED);
  });

  it("an older engine (fewer metrics) is never 'fully assessed' either", () => {
    expect(render({ metrics_expected: 2 })).toContain(READING_UNASSESSED);
  });

  it("the reading itself is unchanged by the guard", () => {
    const out = render({ metrics_expected: 4 });
    expect(out).toContain("En línea");
  });
});
