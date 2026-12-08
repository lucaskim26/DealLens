import { renderToStaticMarkup } from "react-dom/server";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type {
  CalculatedByMetric,
  CalculatedMetric,
  CompanyInfo,
  SynthesisByPeriod,
  SynthesisResult,
  ValuationInsight,
} from "../types";
import { DataScreen } from "./DataScreen";
import { AnalysisScreen } from "./AnalysisScreen";
import { HomeScreen } from "./HomeScreen";
import { CompanyCard } from "../components/CompanyGrid";
import { loadSynthesisByTicker, pickPeriod } from "../lib/companySynthesis";

// Milestone 16.2 remediation D: the DATA-TO-COMPONENT contract at the three
// screens that feed the provenance consumers.
//
// components/provenanceIntegration.test.tsx proves each consumer turns the
// props it is given into the right disclosure. This file proves each
// screen GIVES it the right props: the published records, by reference,
// with `provenance_flags` and `disclosed_metrics` exactly as parsed --
// an absent field still absent, an explicit [] still [] -- and the period
// the reader is on. A screen that copied, defaulted or re-shaped those
// records could undo every consumer-level guarantee without any consumer
// test noticing.
//
// The consumers themselves are replaced with probes that record their
// props and render nothing, so no screen is rendered in full; the few
// cases that also run a real consumer on the captured props say so.

const h = vi.hoisted(() => ({
  props: {} as Record<string, unknown[]>,
  data: { current: null as unknown },
  companies: { current: [] as unknown[] },
}));

function probe(name: string) {
  return (props: unknown) => {
    (h.props[name] ??= []).push(props);
    return null;
  };
}

function last<T>(name: string): T {
  const seen = h.props[name] ?? [];
  if (seen.length === 0) throw new Error(`${name} was never rendered`);
  return seen[seen.length - 1] as T;
}

vi.mock("../data/DealLensDataContext", () => ({
  useDealLensData: () => h.data.current,
}));
vi.mock("../data/AnalysisStoreContext", () => ({
  useAnalysisStore: () => ({ current: () => null }),
}));
vi.mock("../data/CompaniesContext", () => ({
  useCompanies: () => ({ companies: h.companies.current, loading: false }),
}));

// The five consumers under test, as probes.
vi.mock("../components/SynthesisSection", () => ({ SynthesisSection: probe("SynthesisSection") }));
vi.mock("../components/ValuationSection", () => ({ ValuationSection: probe("ValuationSection") }));
vi.mock("../components/MetricsExplorer", () => ({ MetricsExplorer: probe("MetricsExplorer") }));
vi.mock("../components/analysis/AnalysisModule", () => ({ AnalysisModuleView: probe("AnalysisModuleView") }));
vi.mock("../components/CompanyGrid", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../components/CompanyGrid")>()),
  CompanyGrid: probe("CompanyGrid"),
}));

// Everything else DataScreen renders, silenced: not part of this contract.
vi.mock("../components/VerdictHero", () => ({ VerdictHero: () => null }));
vi.mock("../components/VerdictBasis", () => ({ VerdictBasis: () => null }));
vi.mock("../components/SignalColumns", () => ({ SignalColumns: () => null }));
vi.mock("../components/NeutralNotes", () => ({ NeutralNotes: () => null }));
vi.mock("../components/InsightDetails", () => ({ InsightDetails: () => null }));
vi.mock("../components/WhatChangedSection", () => ({ WhatChangedSection: () => null }));
vi.mock("../components/CrossMetricSection", () => ({ CrossMetricSection: () => null }));
vi.mock("../components/PeriodToggle", () => ({ PeriodToggle: () => null }));

// ---------------------------------------------------------------------------
// Fixture: one company's published artifacts, carrying all three states.
// ---------------------------------------------------------------------------

const FLAG = "restated_value_pre_restatement_price";

function row(metric: string, periodType: "FY" | "Q", flags: string[] | "absent"): CalculatedMetric {
  return {
    metric, label: metric, period_type: periodType, fiscal_year: 2024,
    end: "2024-12-31", value: 1, unit: "ratio", inputs: [],
    ...(flags === "absent" ? {} : { provenance_flags: flags }),
  };
}

function valuationInsight(metric: string, periodType: "FY" | "Q"): ValuationInsight {
  return {
    topic: `${metric}_${periodType}`, metric, period_type: periodType,
    fiscal_year: 2024, end: "2024-12-31", level: "fair",
    headline: "h", detail: "d", evidence: [],
  };
}

function reading(periodType: "FY" | "Q", disclosed: string[] | null | "absent"): SynthesisResult {
  return {
    period_type: periodType, fiscal_year: 2024, end: "2024-12-31",
    business_quality: null, label: "label",
    valuation: {
      period_type: periodType, fiscal_year: 2024, end: "2024-12-31",
      direction: "fair", metrics_available: 2, metrics_expected: 3,
      missing_metrics: ["fcf_yield"],
      ...(disclosed === "absent" ? {} : { disclosed_metrics: disclosed }),
    },
  };
}

interface Fixture {
  calculated: CalculatedByMetric;
  valuation: CalculatedByMetric | null;
  valuationInsights: ValuationInsight[] | null;
  synthesis: SynthesisByPeriod | null;
}

function fixture(): Fixture {
  return {
    calculated: {
      gross_margin: [row("gross_margin", "FY", []), row("gross_margin", "Q", "absent")],
    },
    valuation: {
      pe_ratio: [row("pe_ratio", "FY", [FLAG]), row("pe_ratio", "Q", [])],
      price_to_book: [row("price_to_book", "FY", "absent"), row("price_to_book", "Q", [])],
    },
    valuationInsights: [
      valuationInsight("pe_ratio", "FY"),
      valuationInsight("pe_ratio", "Q"),
      valuationInsight("price_to_book", "FY"),
    ],
    synthesis: { FY: reading("FY", "absent"), Q: reading("Q", []) },
  };
}

function setData(f: Fixture, period: "FY" | "Q") {
  h.data.current = {
    state: {
      status: "ready",
      data: {
        company: { ticker: "TEST", name: "Test", cik: 1 },
        takes: { FY: { end: "2024-12-31" }, Q: { end: "2024-09-30" } },
        insights: [],
        calculated: f.calculated,
        valuation: f.valuation,
        valuationInsights: f.valuationInsights,
        synthesis: f.synthesis,
        read: null,
        crossContext: null,
        diff: null,
        derivations: null,
        publication: null,
        manifest: null,
        gaps: null,
      },
    },
    period,
    setPeriod: () => {},
    availablePeriods: ["FY", "Q"],
    ticker: "TEST",
  };
}

function at(path: string, routePath: string, element: ReactElement): string {
  return renderToStaticMarkup(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path={routePath} element={element} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  for (const key of Object.keys(h.props)) delete h.props[key];
});

// ---------------------------------------------------------------------------
// DataScreen -> SynthesisSection, ValuationSection, MetricsExplorer
// ---------------------------------------------------------------------------

describe("DataScreen", () => {
  const renderData = () => at("/TEST/datos", "/:ticker/datos", <DataScreen />);

  type SynthesisProps = {
    synthesis: SynthesisResult | null;
    valuation: CalculatedByMetric | null;
    periodType: "FY" | "Q";
  };
  type ValuationProps = {
    insights: ValuationInsight[];
    valuation: CalculatedByMetric | null;
    period: { type: "FY" | "Q"; end: string | null };
  };
  type ExplorerProps = { calculated: CalculatedByMetric; periodType: "FY" | "Q" };

  it("passes SynthesisSection the period's reading and the published figures, by reference", () => {
    const f = fixture();
    setData(f, "FY");
    renderData();
    const p = last<SynthesisProps>("SynthesisSection");
    expect(p.synthesis).toBe(f.synthesis!.FY);
    expect(p.valuation).toBe(f.valuation);
    expect(p.periodType).toBe("FY");
  });

  it("keeps an absent disclosed_metrics absent and an explicit [] explicit", () => {
    const f = fixture();
    setData(f, "FY");
    renderData();
    expect("disclosed_metrics" in last<SynthesisProps>("SynthesisSection").synthesis!.valuation!).toBe(false);

    setData(f, "Q");
    renderData();
    expect(last<SynthesisProps>("SynthesisSection").synthesis!.valuation!.disclosed_metrics).toEqual([]);
  });

  it("keeps an absent provenance_flags absent in the figures it hands on", () => {
    const f = fixture();
    setData(f, "FY");
    renderData();
    const pb = last<SynthesisProps>("SynthesisSection").valuation!.price_to_book[0];
    expect("provenance_flags" in pb).toBe(false);
    const pe = last<ValuationProps>("ValuationSection").valuation!.pe_ratio[0];
    expect(pe.provenance_flags).toEqual([FLAG]);
  });

  it("passes a missing valuation.json as null -- missing data, never an empty object", () => {
    const f = { ...fixture(), valuation: null };
    setData(f, "FY");
    renderData();
    expect(last<SynthesisProps>("SynthesisSection").valuation).toBeNull();
    expect(last<ValuationProps>("ValuationSection").valuation).toBeNull();
  });

  it("passes a missing synthesis.json as a null reading", () => {
    setData({ ...fixture(), synthesis: null }, "FY");
    renderData();
    expect(last<SynthesisProps>("SynthesisSection").synthesis).toBeNull();
  });

  it("passes ValuationSection the insights unmodified and the period it must read", () => {
    // v0.1: the period filter lives in ValuationSection (lib/valuationPeriod),
    // which needs the period's END, not only its type, to keep a reading of
    // an earlier period from speaking for this one.
    const f = fixture();
    setData(f, "Q");
    renderData();
    const p = last<ValuationProps>("ValuationSection");
    expect(p.insights).toBe(f.valuationInsights);
    expect(p.period).toEqual({ type: "Q", end: "2024-09-30" });
    expect(p.valuation).toBe(f.valuation);
  });

  it("passes MetricsExplorer the published calculated figures and the period", () => {
    const f = fixture();
    setData(f, "Q");
    renderData();
    const p = last<ExplorerProps>("MetricsExplorer");
    expect(p.calculated).toBe(f.calculated);
    expect(p.periodType).toBe("Q");
    expect("provenance_flags" in p.calculated.gross_margin[1]).toBe(false);
  });

  it("end to end: what DataScreen hands SynthesisSection discloses the unassessed P/B", async () => {
    // The probe's captured props, rendered by the REAL component.
    const f = fixture();
    setData(f, "FY");
    renderData();
    const { SynthesisSection } = await vi.importActual<typeof import("../components/SynthesisSection")>(
      "../components/SynthesisSection",
    );
    const out = renderToStaticMarkup(
      <SynthesisSection {...last<SynthesisProps>("SynthesisSection")} read={null} />,
    );
    // P/E is flagged in the figures and kept; P/B's figure is unstamped.
    expect(out).toContain('data-testid="provenance-aggregate"');
    expect(out).toContain("(P/E)");
    expect(out).toContain("parte de las métricas detrás de esta lectura");
  });
});

// ---------------------------------------------------------------------------
// AnalysisScreen -> AnalysisModuleView
// ---------------------------------------------------------------------------

describe("AnalysisScreen", () => {
  type ModuleProps = {
    ticker: string;
    module: { slug: string };
    calculated: CalculatedByMetric;
    valuation: CalculatedByMetric | null;
    valuationInsights: ValuationInsight[];
    periodType: "FY" | "Q";
  };
  const renderStep = (slug: string) =>
    at(`/TEST/analizar/${slug}`, "/:ticker/analizar/:paso", <AnalysisScreen />);

  it("passes the module the published figures by reference and the current period", () => {
    const f = fixture();
    setData(f, "Q");
    renderStep("valuacion");
    const p = last<ModuleProps>("AnalysisModuleView");
    expect(p.module.slug).toBe("valuacion");
    expect(p.ticker).toBe("TEST");
    expect(p.calculated).toBe(f.calculated);
    expect(p.valuation).toBe(f.valuation);
    expect(p.valuationInsights).toBe(f.valuationInsights);
    expect(p.periodType).toBe("Q");
  });

  it("keeps provenance_flags exactly as published in both sources", () => {
    const f = fixture();
    setData(f, "FY");
    renderStep("valuacion");
    const p = last<ModuleProps>("AnalysisModuleView");
    expect("provenance_flags" in p.valuation!.price_to_book[0]).toBe(false);
    expect(p.valuation!.pe_ratio[0].provenance_flags).toEqual([FLAG]);
    expect("provenance_flags" in p.calculated.gross_margin[1]).toBe(false);
  });

  it("passes a missing valuation.json as null, and missing insights as []", () => {
    setData({ ...fixture(), valuation: null, valuationInsights: null }, "FY");
    renderStep("valuacion");
    const p = last<ModuleProps>("AnalysisModuleView");
    expect(p.valuation).toBeNull();
    expect(p.valuationInsights).toEqual([]);
  });

  it("does not render the module at all while data is loading", () => {
    h.data.current = { state: { status: "loading" }, period: "FY", availablePeriods: [], ticker: "TEST" };
    renderStep("valuacion");
    expect(h.props.AnalysisModuleView).toBeUndefined();
  });
});

// ---------------------------------------------------------------------------
// HomeScreen -> CompanyGrid -> (fetch) -> CompanyCard
// ---------------------------------------------------------------------------

describe("HomeScreen + CompanyGrid data path", () => {
  const COMPANIES: CompanyInfo[] = [
    { ticker: "AAA", name: "Absent", cik: 1 },
    { ticker: "NUL", name: "Null", cik: 2 },
    { ticker: "CLN", name: "Clean", cik: 3 },
    { ticker: "FLG", name: "Flagged", cik: 4 },
    { ticker: "QON", name: "Quarterly only", cik: 5 },
    { ticker: "404", name: "Missing file", cik: 6 },
    { ticker: "ERR", name: "Network error", cik: 7 },
  ];

  /** The JSON text each synthesis.json would serve. Parsed by the loader
   * exactly as the browser would, so an absent key stays absent. */
  const SERVED: Record<string, string> = {
    AAA: JSON.stringify({ FY: reading("FY", "absent") }),
    NUL: JSON.stringify({ FY: reading("FY", null) }),
    CLN: JSON.stringify({ FY: reading("FY", []) }),
    FLG: JSON.stringify({ FY: reading("FY", ["pe_ratio"]) }),
    QON: JSON.stringify({ Q: reading("Q", "absent") }),
  };

  async function fakeFetch(url: string) {
    const ticker = url.split("/")[2];
    if (ticker === "ERR") throw new TypeError("network");
    const body = SERVED[ticker];
    return { ok: body !== undefined, json: async () => JSON.parse(body) };
  }

  it("HomeScreen hands CompanyGrid the loaded companies", () => {
    h.companies.current = COMPANIES;
    renderToStaticMarkup(
      <MemoryRouter>
        <HomeScreen />
      </MemoryRouter>,
    );
    expect(last<{ companies: CompanyInfo[] }>("CompanyGrid").companies).toBe(COMPANIES);
  });

  it("the loader keeps disclosed_metrics exactly as served", async () => {
    const byTicker = await loadSynthesisByTicker(COMPANIES, fakeFetch);
    expect("disclosed_metrics" in byTicker.AAA.FY!.valuation!).toBe(false);
    expect(byTicker.NUL.FY!.valuation!.disclosed_metrics).toBeNull();
    expect(byTicker.CLN.FY!.valuation!.disclosed_metrics).toEqual([]);
    expect(byTicker.FLG.FY!.valuation!.disclosed_metrics).toEqual(["pe_ratio"]);
  });

  it("a missing or unreadable file yields no reading, not a defaulted one", async () => {
    const byTicker = await loadSynthesisByTicker(COMPANIES, fakeFetch);
    expect(byTicker["404"]).toBeUndefined();
    expect(byTicker.ERR).toBeUndefined();
  });

  it("each card discloses its own state, end to end from the served JSON", async () => {
    const byTicker = await loadSynthesisByTicker(COMPANIES, fakeFetch);
    const card = (c: CompanyInfo) =>
      renderToStaticMarkup(
        <MemoryRouter>
          <CompanyCard company={c} synthesis={pickPeriod(byTicker[c.ticker] ?? null)} />
        </MemoryRouter>,
      );
    const UNASSESSED = 'data-testid="grid-provenance-unassessed"';
    const FLAGGED = 'data-testid="grid-provenance-marker"';
    const [aaa, nul, cln, flg, qon, missing, err] = COMPANIES.map(card);

    expect(aaa).toContain(UNASSESSED); // absent field
    expect(nul).toContain(UNASSESSED); // null field
    expect(qon).toContain(UNASSESSED); // Q fallback keeps the absence
    expect(cln).not.toContain(UNASSESSED);
    expect(cln).not.toContain(FLAGGED);
    expect(flg).toContain(FLAGGED);
    expect(flg).not.toContain(UNASSESSED);
    // No synthesis at all: "Sin evidencia", and no provenance claim either way.
    for (const out of [missing, err]) {
      expect(out).toContain("Sin evidencia");
      expect(out).not.toContain(UNASSESSED);
      expect(out).not.toContain(FLAGGED);
    }
  });

  it("pickPeriod prefers FY and falls back to Q without touching the record", () => {
    const fy = reading("FY", "absent");
    const q = reading("Q", []);
    expect(pickPeriod({ FY: fy, Q: q })).toBe(fy);
    expect(pickPeriod({ Q: q })).toBe(q);
    expect(pickPeriod(null)).toBeNull();
  });
});
