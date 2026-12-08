import { renderToStaticMarkup } from "react-dom/server";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type {
  CalculatedByMetric,
  CalculatedMetric,
  DealLensRead,
  SynthesisResult,
  ValuationInsight,
} from "../types";
import {
  PROVENANCE_FLAG_COPY,
  RESTATED_VALUE_PRE_RESTATEMENT_PRICE,
  RESTATEMENT_BASIS_UNDETERMINED,
  UNASSESSED_REASON_COPY,
  combineProvenance,
  figureProvenance,
  flagsOf,
  knownFlags,
  notAssessed,
  resolveValuationDisclosure,
  rowProvenance,
  seriesProvenance,
} from "../lib/provenanceFlags";
import {
  UNREADABLE_CAVEATS_COPY,
  UNREADABLE_EVIDENCE_COPY,
  UNREADABLE_MARK,
  readCoverage,
  readEvidence,
  readPeriodLabel,
} from "../lib/readingGuards";
import { MODULES } from "../lib/modules";
import { ProvenanceNote } from "./ProvenanceNote";
import { AnalysisModuleView } from "./analysis/AnalysisModule";
import { ValuationSection } from "./ValuationSection";
import { ValuationInsightCard } from "./ValuationInsightCard";
import { MetricsExplorer } from "./MetricsExplorer";
import { SynthesisSection } from "./SynthesisSection";
import { CompanyCard } from "./CompanyGrid";

const FY_2024 = { type: "FY" as const, end: "2024-12-31" };

// Milestone 16.5.
//
//   H1  a known warning combined with an unassessed figure was DROPPED --
//       combineProvenance's not-assessed state had no field for it, so
//       AnalysisModule and ValuationSection showed only the gap.
//   G1  a missing fiscal_year printed "FYundefined" on the index.
//   G2  a missing/malformed read.caveats crashed SynthesisSection.
//   G3  a missing/malformed insight.evidence crashed ValuationInsightCard
//       (and ValuationSection's derived legend before it).
//
// Every rendered assertion below is on what a reader sees: the state's
// test id, the exact cause sentence, the exact flag copy, or the exact
// label text.

vi.mock("../data/DealLensDataContext", () => ({
  useDealLensData: () => ({
    state: { status: "loading" }, period: "FY", setPeriod: () => {},
    availablePeriods: ["FY"], ticker: "TEST",
  }),
}));
vi.mock("../data/AnalysisStoreContext", () => ({
  useAnalysisStore: () => ({ current: () => null, setAssessment: () => {}, setNotes: () => {} }),
}));

const A = RESTATED_VALUE_PRE_RESTATEMENT_PRICE;
const B = RESTATEMENT_BASIS_UNDETERMINED;
const A_SHORT = PROVENANCE_FLAG_COPY[A].short;
const B_SHORT = PROVENANCE_FLAG_COPY[B].short;
const UNASSESSED = 'data-testid="provenance-unassessed"';
const FLAGGED = 'data-testid="provenance-flags"';
const COPY = UNASSESSED_REASON_COPY;

function html(el: ReactElement): string {
  return renderToStaticMarkup(<MemoryRouter>{el}</MemoryRouter>);
}
function count(haystack: string, needle: string): number {
  return haystack.split(needle).length - 1;
}

function row(metric: string, end: string, flags: unknown, periodType: CalculatedMetric["period_type"] = "FY"): CalculatedMetric {
  const base = {
    metric, label: metric, period_type: periodType, fiscal_year: Number(end.slice(0, 4)),
    end, value: 1, unit: "ratio" as const, inputs: [],
  };
  return (flags === "absent" ? base : { ...base, provenance_flags: flags }) as CalculatedMetric;
}

function ev(metric: string, end: string, value = 20) {
  return { metric, period_type: "FY", fiscal_year: Number(end.slice(0, 4)), end, value, derived: false };
}

function insight(metric: string, over: Record<string, unknown> = {}): ValuationInsight {
  return {
    topic: `${metric}_vs_history`, metric, period_type: "FY", fiscal_year: 2024, end: "2024-12-31",
    level: "fair", headline: `${metric} headline`, detail: "detail",
    evidence: [ev(metric, "2023-12-31"), ev(metric, "2024-12-31", 21)],
    ...over,
  } as ValuationInsight;
}

function reading(over: Record<string, unknown> = {}, top: Record<string, unknown> = {}): SynthesisResult {
  return {
    period_type: "FY", fiscal_year: 2024, end: "2024-12-31", business_quality: null, label: "label",
    valuation: {
      period_type: "FY", fiscal_year: 2024, end: "2024-12-31", direction: "fair",
      metrics_available: 2, metrics_expected: 3, missing_metrics: ["fcf_yield"], disclosed_metrics: [],
      ...over,
    },
    ...top,
  } as SynthesisResult;
}

// ===========================================================================
// H1 -- the model
// ===========================================================================

describe("H1: combineProvenance keeps known warnings AND causes", () => {
  const clean = rowProvenance([]);
  const flaggedA = rowProvenance([A]);
  const flaggedB = rowProvenance([B]);
  const unstamped = rowProvenance(undefined);
  const unreadable = rowProvenance(null);

  it("clean + clean -> clean", () => {
    expect(combineProvenance([clean, clean])).toEqual({ assessed: true, flags: [] });
  });

  it("flagged + clean -> flagged", () => {
    expect(combineProvenance([flaggedA, clean])).toEqual({ assessed: true, flags: [A] });
  });

  it("unassessed + clean -> unassessed, no known flags", () => {
    const p = combineProvenance([unstamped, clean]);
    expect(p).toEqual({ assessed: false, reasons: ["unstamped"] });
    expect(flagsOf(p)).toEqual([]);
  });

  it("flagged + unassessed -> unassessed, the flag KEPT, the cause kept", () => {
    expect(combineProvenance([flaggedA, unstamped])).toEqual({
      assessed: false, reasons: ["unstamped"], knownFlags: [A],
    });
  });

  it("several flagged + several unassessed causes -> every distinct flag and every cause", () => {
    const p = combineProvenance([flaggedA, unstamped, flaggedB, unreadable, rowProvenance([A, B])]);
    expect(p).toEqual({
      assessed: false,
      reasons: ["unstamped", "unreadable_figures"],
      knownFlags: [A, B],
    });
  });

  it("the order of parts does not lose anything", () => {
    const p = combineProvenance([unreadable, flaggedB, unstamped, flaggedA]);
    expect(p.assessed).toBe(false);
    expect(flagsOf(p).sort()).toEqual([A, B].sort());
    expect(p.assessed ? [] : [...(p.reasons ?? [])].sort()).toEqual(["unreadable_figures", "unstamped"]);
  });

  it("nesting preserves known flags: combine(combine(flagged, gap), clean)", () => {
    const inner = combineProvenance([flaggedA, unstamped]);
    expect(combineProvenance([inner, clean])).toEqual({
      assessed: false, reasons: ["unstamped"], knownFlags: [A],
    });
    expect(combineProvenance([inner, notAssessed("missing_figures")])).toEqual({
      assessed: false, reasons: ["unstamped", "missing_figures"], knownFlags: [A],
    });
  });

  it("malformed provenance is never clean, alone or combined", () => {
    for (const value of [null, 7, "x", {}, [1], [A, 2]]) {
      expect(combineProvenance([rowProvenance(value), clean]).assessed).toBe(false);
    }
  });

  it("knownFlags reads flags from assessed AND unassessed-with-known parts", () => {
    expect(knownFlags([flaggedA, combineProvenance([flaggedB, unstamped])])).toEqual([A, B]);
  });

  it("seriesProvenance and figureProvenance use the same model", () => {
    expect(seriesProvenance([row("pe_ratio", "2023-12-31", [A]), row("pe_ratio", "2024-12-31", "absent")]))
      .toEqual({ assessed: false, reasons: ["unstamped"], knownFlags: [A] });
    expect(figureProvenance([row("pe_ratio", "2024-12-31", [A])], "FY", "2024-12-31"))
      .toEqual({ assessed: true, flags: [A] });
  });

  it("resolveValuationDisclosure agrees: the metric with a known flag is flagged beside the gap", () => {
    const d = resolveValuationDisclosure({
      contributing: ["pe_ratio"], periodType: "FY", recorded: [],
      valuation: { pe_ratio: [row("pe_ratio", "2023-12-31", [A]), row("pe_ratio", "2024-12-31", "absent")] },
    });
    expect(d).toEqual({ flagged: ["pe_ratio"], complete: false, reasons: ["unstamped"] });
  });
});

describe("H1: ProvenanceNote renders both the gap and the known warning", () => {
  const p = combineProvenance([rowProvenance([A]), rowProvenance(undefined)]);

  it("block tone: the cause sentence AND the flag's short and long copy", () => {
    const out = html(<ProvenanceNote provenance={p} subject="estos múltiplos" />);
    expect(out).toContain(UNASSESSED);
    expect(out).toContain(COPY.unstamped);
    expect(out).toContain(FLAGGED);
    expect(out).toContain(A_SHORT);
    expect(out).toContain(PROVENANCE_FLAG_COPY[A].long);
  });

  it("inline tone: the cause sentence AND the flag's short copy", () => {
    const out = html(<ProvenanceNote provenance={p} subject="estos múltiplos" tone="inline" />);
    expect(out).toContain(COPY.unstamped);
    expect(out).toContain(A_SHORT);
  });

  it("without known flags the markup is exactly the plain not-assessed note", () => {
    const plain = html(<ProvenanceNote provenance={notAssessed("unstamped")} subject="estos múltiplos" />);
    expect(plain).toContain(UNASSESSED);
    expect(plain).not.toContain(FLAGGED);
    expect(plain).toContain("no tiene registro de la procedencia de estos múltiplos.");
    expect(plain).not.toContain("parte de");
  });

  it("with known flags the gap is stated for PART of the subject, in both tones", () => {
    for (const tone of ["block", "inline"] as const) {
      const out = html(<ProvenanceNote provenance={p} subject="estos múltiplos" tone={tone} />);
      expect(out).toContain("no tiene registro de la procedencia de parte de estos múltiplos.");
      expect(out).not.toContain("no tiene registro de la procedencia de estos múltiplos.");
    }
  });
});

// ===========================================================================
// H1 -- every consumer
// ===========================================================================

describe("H1: AnalysisModule shows the gap and the known warning", () => {
  const valuacion = MODULES.find((m) => m.slug === "valuacion")!;
  const render = (valuation: CalculatedByMetric | null, valuationInsights: ValuationInsight[] = []) =>
    html(
      <AnalysisModuleView ticker="T" module={valuacion} calculated={{}} valuation={valuation}
        insights={[]} valuationInsights={valuationInsights} periodType="FY" periodEnd="2024-12-31" />,
    );
  const INTERP_FLAGGED = "Al menos una de las series que sostienen esta lectura";
  const INTERP_PART = "no tiene registro de la procedencia de parte de las series";

  it("flagged P/E + unstamped P/B: the dimension is not assessed AND the P/E warning shows", () => {
    const out = render({
      pe_ratio: [row("pe_ratio", "2024-12-31", [A])],
      price_to_book: [row("price_to_book", "2024-12-31", "absent")],
      fcf_yield: [row("fcf_yield", "2024-12-31", [])],
    });
    expect(out).toContain(UNASSESSED);
    expect(out).toContain(COPY.unstamped);
    expect(out).toContain(FLAGGED);
    expect(count(out, A_SHORT)).toBe(1);
    expect(out).toContain(INTERP_FLAGGED);
    expect(out).toContain(INTERP_PART);
    // Evidencia says "parte de" too, consistent with Interpretación.
    expect(out).toContain("no tiene registro de la procedencia de parte de las cifras de esta dimensión.");
  });

  it("two warnings + an unreadable figure: both flags and the unreadable cause are shown", () => {
    const out = render({
      pe_ratio: [row("pe_ratio", "2024-12-31", [A])],
      price_to_book: [row("price_to_book", "2024-12-31", [B])],
      fcf_yield: [row("fcf_yield", "2024-12-31", null)],
    }, [insight("pe_ratio"), { ...insight("pe_ratio"), metric: "fcf_yield" }]);
    expect(out).toContain(A_SHORT);
    expect(out).toContain(B_SHORT);
    expect(out).toContain(COPY.unreadable_figures);
  });

  it("missing figures beside a flagged figure: the missing cause AND the flag", () => {
    // fcf_yield has a reading but no figures; pe_ratio is flagged.
    const out = render(
      { pe_ratio: [row("pe_ratio", "2024-12-31", [A])], price_to_book: [row("price_to_book", "2024-12-31", [])] },
      [insight("fcf_yield")],
    );
    expect(out).toContain(COPY.missing_figures);
    expect(out).toContain(A_SHORT);
  });

  it("a fully assessed flagged dimension is unchanged: flags, no gap", () => {
    const out = render({
      pe_ratio: [row("pe_ratio", "2024-12-31", [A])],
      price_to_book: [row("price_to_book", "2024-12-31", [])],
      fcf_yield: [row("fcf_yield", "2024-12-31", [])],
    });
    expect(out).toContain(FLAGGED);
    expect(out).not.toContain(UNASSESSED);
    expect(out).not.toContain(INTERP_PART);
  });
});

describe("H1: ValuationSection shows the gap and the known warning", () => {
  const SECTION_UNASSESSED = "no tiene registro de la procedencia de estos múltiplos";
  const CARD_UNASSESSED = "no tiene registro de la procedencia de los múltiplos de esta tarjeta";
  // Mixed states (a known warning beside a gap) say "parte de": the full
  // sentence would deny the warning shown right below it.
  const SECTION_PARTIAL = "no tiene registro de la procedencia de parte de estos múltiplos";
  const CARD_PARTIAL = "no tiene registro de la procedencia de parte de los múltiplos de esta tarjeta";

  it("a P/E series mixing a flagged row and an unstamped row: card AND section show both", () => {
    const out = html(
      <ValuationSection period={FY_2024}
        insights={[insight("pe_ratio"), insight("price_to_book")]}
        valuation={{
          pe_ratio: [row("pe_ratio", "2023-12-31", [A]), row("pe_ratio", "2024-12-31", "absent")],
          price_to_book: [row("price_to_book", "2024-12-31", [])],
        }}
      />,
    );
    expect(count(out, SECTION_PARTIAL)).toBe(1);
    expect(count(out, SECTION_UNASSESSED)).toBe(0);
    expect(count(out, CARD_PARTIAL)).toBe(1); // the P/E card only
    expect(count(out, CARD_UNASSESSED)).toBe(0);
    // Section block + P/E card inline. (Before M16.5: zero -- the warning
    // vanished from the whole section.)
    expect(count(out, A_SHORT)).toBe(2);
    expect(out).toContain(PROVENANCE_FLAG_COPY[A].long); // the section's block copy
  });

  it("two warnings on two cards + a gap on a third: the section shows both warnings and the gap", () => {
    const out = html(
      <ValuationSection period={FY_2024}
        insights={[insight("pe_ratio"), insight("price_to_book"), insight("fcf_yield")]}
        valuation={{
          pe_ratio: [row("pe_ratio", "2024-12-31", [A])],
          price_to_book: [row("price_to_book", "2024-12-31", [B])],
          fcf_yield: [row("fcf_yield", "2024-12-31", "absent")],
        }}
      />,
    );
    expect(count(out, SECTION_PARTIAL)).toBe(1);
    expect(count(out, SECTION_UNASSESSED)).toBe(0);
    // The FCF-yield card has no known warning, so it keeps the full sentence.
    expect(count(out, CARD_UNASSESSED)).toBe(1);
    expect(count(out, A_SHORT)).toBe(2); // section + P/E card
    expect(count(out, B_SHORT)).toBe(2); // section + P/B card
  });
});

describe("H1: MetricsExplorer and SynthesisSection stay consistent", () => {
  it("MetricsExplorer: section shows the gap AND the warning; the cell marker stays", () => {
    const out = html(
      <MetricsExplorer
        calculated={{
          gross_margin: [row("gross_margin", "2024-12-31", [A])],
          operating_margin: [row("operating_margin", "2024-12-31", "absent")],
        }}
        periodType="FY"
      />,
    );
    expect(out).toContain(UNASSESSED);
    expect(out).toContain(COPY.unstamped);
    expect(out).toContain(FLAGGED);
    expect(out).toContain(A_SHORT);
    expect(count(out, 'data-testid="provenance-cell-marker"')).toBe(1);
  });

  it("SynthesisSection, same figures: the P/E warning AND the partial gap (unchanged behaviour)", () => {
    const out = html(
      <SynthesisSection
        synthesis={reading()} read={null} periodType="FY"
        valuation={{
          pe_ratio: [row("pe_ratio", "2024-12-31", [A])],
          price_to_book: [row("price_to_book", "2024-12-31", "absent")],
        }}
      />,
    );
    expect(out).toContain('data-testid="provenance-aggregate"');
    expect(out).toContain("(P/E)");
    expect(out).toContain("parte de las métricas detrás de esta lectura");
    expect(out).toContain(COPY.unstamped);
  });
});

// ===========================================================================
// G1 -- fiscal year
// ===========================================================================

describe("G1: CompanyGrid period label", () => {
  const card = (top: Record<string, unknown>) =>
    html(<CompanyCard company={{ ticker: "T", name: "T", cik: 1 }} synthesis={reading({}, top)} />);

  it("a valid FY reading shows FY<year>", () => {
    expect(card({ fiscal_year: 2025 })).toContain(">FY2025<");
  });

  it("a quarterly reading shows Trim.", () => {
    expect(card({ period_type: "Q" })).toContain(">Trim.<");
  });

  for (const [label, year] of [
    ["missing", undefined], ["null", null], ["a string", "2025"], ["NaN", Number.NaN],
    ["Infinity", Number.POSITIVE_INFINITY], ["a fraction", 2025.5], ["two digits", 25],
  ] as [string, unknown][]) {
    it(`fiscal_year ${label}: no period label at all`, () => {
      const out = card({ fiscal_year: year });
      expect(out).not.toMatch(/FY(undefined|null|NaN|Infinity|2025\.5|25<)/);
      expect(out).not.toContain(">FY");
    });
  }

  it("an unknown period_type shows no label (it used to show 'Trim.')", () => {
    expect(card({ period_type: "H1" })).not.toContain(">Trim.<");
    expect(readPeriodLabel("H1", 2025)).toBeNull();
  });
});

// ===========================================================================
// G2 -- caveats
// ===========================================================================

describe("G2: SynthesisSection caveats", () => {
  const withRead = (caveats: unknown, omit = false) => {
    const read = (omit ? { headline: "h" } : { headline: "h", caveats }) as unknown as DealLensRead;
    return html(<SynthesisSection synthesis={reading()} read={read} valuation={null} periodType="FY" />);
  };
  const UNREADABLE = 'data-testid="caveats-unreadable"';

  it("valid caveats are shown exactly, with their count", () => {
    const out = withRead(["Primera salvedad.", "Segunda salvedad."]);
    expect(out).toContain("Salvedades sobre la evidencia (2)");
    expect(out).toContain(">Primera salvedad.<");
    expect(out).toContain(">Segunda salvedad.<");
    expect(out).not.toContain(UNREADABLE);
  });

  it("an empty list renders nothing (a fully covered period, unchanged)", () => {
    const out = withRead([]);
    expect(out).not.toContain("Salvedades sobre la evidencia");
    expect(out).not.toContain(UNREADABLE);
  });

  it("no read.json at all renders nothing", () => {
    const out = html(<SynthesisSection synthesis={reading()} read={null} valuation={null} periodType="FY" />);
    expect(out).not.toContain(UNREADABLE);
  });

  for (const [label, caveats, omit] of [
    ["missing", undefined, true], ["null", null, false], ["a string", "salvedad", false],
    ["a number", 3, false], ["an object", { a: "x" }, false], ["a list of numbers", [1, 2], false],
    ["a valid entry beside a bad one", ["Salvedad válida.", null], false], ["an empty-string entry", [""], false],
  ] as [string, unknown, boolean][]) {
    it(`${label}: no crash, says the caveats could not be read, invents none`, () => {
      let out = "";
      expect(() => {
        out = withRead(caveats, omit);
      }).not.toThrow();
      expect(out).toContain(UNREADABLE);
      expect(out).toContain(UNREADABLE_CAVEATS_COPY);
      expect(out).not.toContain("Salvedades sobre la evidencia (");
      expect(out).not.toContain(">Salvedad válida.<");
    });
  }
});

// ===========================================================================
// G3 -- evidence
// ===========================================================================

describe("G3: ValuationInsightCard evidence", () => {
  const card = (over: Record<string, unknown>) =>
    html(<ValuationInsightCard insight={insight("pe_ratio", over)} series={[row("pe_ratio", "2024-12-31", [])]} />);
  const UNREADABLE = 'data-testid="evidence-unreadable"';

  it("valid evidence: the sparkline, no unreadable note, headline intact", () => {
    const out = card({});
    expect(out).not.toContain(UNREADABLE);
    expect(out).toContain('class="h-16 w-full"'); // TrendSparkline's container
    expect(out).toContain(">pe_ratio headline<");
  });

  it("a valid EMPTY series is not reported as unreadable", () => {
    expect(card({ evidence: [] })).not.toContain(UNREADABLE);
    expect(readEvidence([])).toEqual([]);
  });

  for (const [label, evidence] of [
    ["missing", undefined], ["null", null], ["a string", "series"], ["an object", { a: 1 }],
    ["a list of numbers", [1, 2]],
    ["a valid point beside a bad one", [ev("pe_ratio", "2024-12-31"), { metric: "pe_ratio" }]],
    ["a non-finite value", [{ ...ev("pe_ratio", "2024-12-31"), value: Number.NaN }]],
    ["a non-boolean derived", [{ ...ev("pe_ratio", "2024-12-31"), derived: "no" }]],
  ] as [string, unknown][]) {
    it(`${label}: no crash, the series is said to be unreadable, not drawn`, () => {
      let out = "";
      expect(() => {
        out = card({ evidence });
      }).not.toThrow();
      expect(out).toContain(UNREADABLE);
      expect(out).toContain(UNREADABLE_EVIDENCE_COPY);
      expect(out).not.toContain('class="h-16 w-full"');
      // The rest of the card is intact.
      expect(out).toContain(">pe_ratio headline<");
    });
  }

  it("ValuationSection does not crash on a card with malformed evidence", () => {
    expect(() =>
      html(<ValuationSection period={FY_2024} insights={[insight("pe_ratio", { evidence: null })]} valuation={null} />),
    ).not.toThrow();
  });

  it("a missing topic does not crash the heading (falls back to the metric)", () => {
    let out = "";
    expect(() => {
      out = card({ topic: undefined });
    }).not.toThrow();
    expect(out).toContain("Pe Ratio");
  });
});

// ===========================================================================
// Coverage pairs and the unreadable presentation
// ===========================================================================

describe("readCoverage and the 'No interpretable' presentation", () => {
  it("rejects available > expected", () => {
    expect(readCoverage(5, 3)).toBeNull();
    expect(readCoverage(3, 3)).toEqual({ available: 3, expected: 3 });
    expect(readCoverage(2, 3)).toEqual({ available: 2, expected: 3 });
  });

  it("SynthesisSection never prints '5 de 3'", () => {
    const out = html(
      <SynthesisSection synthesis={reading({ metrics_available: 5, metrics_expected: 3 })} read={null} valuation={null} periodType="FY" />,
    );
    expect(out).not.toContain("5 de 3");
    expect(out).not.toContain("Basado en");
  });

  it("CompanyGrid never prints '6 de 5 dimensiones'", () => {
    const bq = { period_type: "FY", fiscal_year: 2024, end: "2024-12-31", quality: "mixed", dimensions_available: 6, dimensions_expected: 5 };
    const out = html(<CompanyCard company={{ ticker: "T", name: "T", cik: 1 }} synthesis={reading({}, { business_quality: bq })} />);
    expect(out).not.toContain("6 de 5");
  });

  it("'No interpretable' carries a non-colour mark, italics and a dashed outline; 'En línea' carries none", () => {
    const unreadable = html(
      <SynthesisSection synthesis={reading({ direction: "bullish" })} read={null} valuation={null} periodType="FY" />,
    );
    const el = unreadable.match(/<p[^>]*data-testid="valuation-direction-unreadable"[^>]*>.*?<\/p>/)?.[0] ?? "";
    expect(el).toContain("No interpretable");
    expect(el).toContain(`>${UNREADABLE_MARK}<`);
    expect(el).toContain("italic");
    expect(el).toContain("border-dashed");

    const valid = html(<SynthesisSection synthesis={reading()} read={null} valuation={null} periodType="FY" />);
    expect(valid).toContain(">En línea<");
    expect(valid).not.toContain("No interpretable");
    expect(valid).not.toContain(`>${UNREADABLE_MARK}<`);
  });

  it("the grid and insight-card unreadable states carry the same mark", () => {
    const grid = html(<CompanyCard company={{ ticker: "T", name: "T", cik: 1 }} synthesis={reading({ direction: 7 })} />);
    expect(grid).toContain(`>${UNREADABLE_MARK}<`);
    const ic = html(<ValuationInsightCard insight={insight("pe_ratio", { level: "sky-high" })} series={[]} />);
    expect(ic).toContain(`>${UNREADABLE_MARK}<`);
    expect(ic).toContain("No interpretable");
  });
});
