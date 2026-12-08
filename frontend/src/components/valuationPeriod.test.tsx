import { renderToStaticMarkup } from "react-dom/server";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { SynthesisResult, ValuationInsight } from "../types";
import { splitValuationByPeriod } from "../lib/valuationPeriod";
import { MODULES } from "../lib/modules";
import { ValuationSection } from "./ValuationSection";
import { SynthesisSection } from "./SynthesisSection";
import { AnalysisModuleView } from "./analysis/AnalysisModule";

// v0.1 integrity rule: a valuation reading of an earlier period must never
// feed the reading of the period on screen. The motivating case, kept as
// the fixture: AAPL's quarter ending 2026-06-27 read "Cotiza cara" partly
// on a TTM P/E from 2021-06-26.

const CURRENT = "2026-06-27";
const OLD = "2021-06-26";

vi.mock("../data/DealLensDataContext", () => ({
  useDealLensData: () => ({
    state: {
      status: "ready",
      data: { takes: { Q: { end: "2026-06-27" } }, gaps: null },
    },
    period: "Q", setPeriod: () => {}, availablePeriods: ["Q"], ticker: "AAPL",
  }),
}));
vi.mock("../data/AnalysisStoreContext", () => ({
  useAnalysisStore: () => ({
    analyses: [], current: () => null, setAssessment: () => {}, setNotes: () => {},
  }),
}));

function html(el: ReactElement): string {
  return renderToStaticMarkup(<MemoryRouter>{el}</MemoryRouter>);
}

function q(metric: string, level: "high" | "fair" | "low", end: string): ValuationInsight {
  return {
    topic: `${metric}_valuation`, metric, period_type: "Q", fiscal_year: Number(end.slice(0, 4)),
    end, level, headline: `${metric} headline ${end}`,
    detail: `${metric} a ${end}`, evidence: [],
  };
}

const AAPL_Q = [
  q("pe_ratio", "high", OLD), // rich -- but describes 2021
  q("price_to_book", "fair", CURRENT),
  q("fcf_yield", "fair", CURRENT),
];

describe("splitValuationByPeriod", () => {
  it("keeps only readings whose end IS the period's end", () => {
    const { current, outOfPeriod } = splitValuationByPeriod(AAPL_Q, "Q", CURRENT);
    expect(current.map((i) => i.metric)).toEqual(["price_to_book", "fcf_yield"]);
    expect(outOfPeriod.map((i) => [i.metric, i.end])).toEqual([["pe_ratio", OLD]]);
  });

  it("with no period to anchor on, nothing is current -- never 'the latest' by default", () => {
    expect(splitValuationByPeriod(AAPL_Q, "Q", null).current).toEqual([]);
  });

  it("ignores the other period type entirely", () => {
    const fy = { ...q("pe_ratio", "high", "2025-09-27"), period_type: "FY" as const };
    const { current, outOfPeriod } = splitValuationByPeriod([fy, ...AAPL_Q], "Q", CURRENT);
    expect([...current, ...outOfPeriod]).not.toContain(fy);
  });
});

describe("ValuationSection", () => {
  const out = () =>
    html(<ValuationSection insights={AAPL_Q} valuation={null} period={{ type: "Q", end: CURRENT }} />);

  it("an old rich P/E does not make the current quarter read rich", () => {
    expect(out()).not.toContain("Cotiza cara");
    expect(out()).toContain("pe_ratio a ");
  });

  it("says the P/E is unavailable for this period, in the agreed words", () => {
    expect(out()).toContain(
      "P/E TTM no disponible para este período. No hay evidencia suficiente para evaluar este indicador.",
    );
  });

  it("keeps the old reading visible, dated, and marked as not used", () => {
    expect(out()).toContain("Dato histórico, no usado en esta lectura");
    expect(out()).toContain("26/06/2021");
  });

  it("does not render the old reading as a current card", () => {
    expect(out()).not.toContain(`pe_ratio headline ${OLD}`);
  });

  it("other multiples with current evidence are unaffected", () => {
    expect(out()).toContain(`price_to_book headline ${CURRENT}`);
    expect(out()).toContain(`fcf_yield headline ${CURRENT}`);
  });

  it("only old readings: no direction claimed at all", () => {
    const only = html(
      <ValuationSection insights={[q("pe_ratio", "high", OLD)]} valuation={null}
        period={{ type: "Q", end: CURRENT }} />,
    );
    expect(only).toContain("Sin evidencia de valuación para este período");
    expect(only).not.toContain("Cotiza");
  });
});

describe("SynthesisSection", () => {
  it("names the left-out multiple and its date beside the reading", () => {
    const synthesis: SynthesisResult = {
      period_type: "Q", fiscal_year: 2026, end: CURRENT, business_quality: null,
      valuation: {
        period_type: "Q", fiscal_year: 2026, end: CURRENT, direction: "fair",
        metrics_available: 2, metrics_expected: 3, missing_metrics: ["pe_ratio"],
        disclosed_metrics: [],
      },
      label: "x",
      out_of_period_valuation: [{ metric: "pe_ratio", end: OLD }],
    };
    const out = html(
      <SynthesisSection synthesis={synthesis} read={null} valuation={null} periodType="Q" />,
    );
    expect(out).toContain("por describir otro período");
    expect(out).toContain("26/06/2021");
  });
});

describe("AnalysisModule (Valuación)", () => {
  const valuacion = MODULES.find((m) => m.slug === "valuacion")!;
  const out = () =>
    html(
      <AnalysisModuleView
        ticker="AAPL" module={valuacion} calculated={{}} valuation={null}
        insights={[]} valuationInsights={AAPL_Q} periodType="Q" periodEnd={CURRENT}
      />,
    );

  it("does not list the old P/E as a reading of this quarter", () => {
    expect(out()).not.toContain(`pe_ratio headline ${OLD}`);
    expect(out()).toContain(`price_to_book headline ${CURRENT}`);
  });

  it("says it is unavailable for this period and dates the old one", () => {
    expect(out()).toContain("P/E TTM no disponible para este período");
    expect(out()).toContain("26/06/2021");
  });
});
