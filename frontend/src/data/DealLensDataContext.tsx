import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type {
  CalculatedByMetric,
  CompanyInfo,
  Insight,
  SynthesisByPeriod,
  TakesByPeriod,
  ValuationInsight,
} from "../types";

interface DealLensData {
  company: CompanyInfo;
  takes: TakesByPeriod;
  insights: Insight[];
  calculated: CalculatedByMetric;
  // Milestone 08: Valuation is a separate, optional pipeline stage (needs a
  // market-data API key) -- null means "not generated for this company
  // yet", not an error. Kept out of the strict Promise.all below so a
  // missing valuation.json never blocks the Fundamentals view from
  // loading, consistent with Valuation being architecturally independent.
  valuation: CalculatedByMetric | null;
  valuationInsights: ValuationInsight[] | null;
  // Milestone 09B: synthesis.json is a required backend artifact now (every
  // company that has a Take can produce one -- see sync_data.py), but the
  // frontend fetch still uses the tolerant, optional pattern so a missing
  // or out-of-sync file degrades gracefully instead of crashing the page.
  synthesis: SynthesisByPeriod | null;
}

type LoadState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; data: DealLensData };

interface DealLensDataContextValue {
  state: LoadState;
  period: "FY" | "Q";
  setPeriod: (period: "FY" | "Q") => void;
  availablePeriods: ("FY" | "Q")[];
}

const DealLensDataContext = createContext<DealLensDataContextValue | null>(null);

async function fetchJson<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok) {
    throw new Error(`Failed to load ${path}: ${response.status} ${response.statusText}`);
  }
  return response.json() as Promise<T>;
}

// Never throws -- a missing/failed optional fetch resolves to null rather
// than rejecting, so it can sit outside the strict Promise.all that gates
// the whole app's ready state (see DealLensData.valuation's comment).
async function fetchJsonOptional<T>(path: string): Promise<T | null> {
  try {
    const response = await fetch(path);
    if (!response.ok) return null;
    return (await response.json()) as T;
  } catch {
    return null;
  }
}

export function DealLensDataProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<LoadState>({ status: "loading" });
  const [period, setPeriod] = useState<"FY" | "Q">("FY");

  useEffect(() => {
    let cancelled = false;

    Promise.all([
      fetchJson<CompanyInfo>("/data/company.json"),
      fetchJson<TakesByPeriod>("/data/take.json"),
      fetchJson<Insight[]>("/data/insights.json"),
      fetchJson<CalculatedByMetric>("/data/calculated.json"),
      fetchJsonOptional<CalculatedByMetric>("/data/valuation.json"),
      fetchJsonOptional<ValuationInsight[]>("/data/valuation_insights.json"),
      fetchJsonOptional<SynthesisByPeriod>("/data/synthesis.json"),
    ])
      .then(([company, takes, insights, calculated, valuation, valuationInsights, synthesis]) => {
        if (cancelled) return;
        setState({
          status: "ready",
          data: { company, takes, insights, calculated, valuation, valuationInsights, synthesis },
        });
        // Default to FY if it exists; otherwise fall back to whatever is available.
        if (!takes.FY && takes.Q) {
          setPeriod("Q");
        }
      })
      .catch((err: Error) => {
        if (cancelled) return;
        setState({ status: "error", message: err.message });
      });

    return () => {
      cancelled = true;
    };
  }, []);

  const availablePeriods = useMemo<("FY" | "Q")[]>(() => {
    if (state.status !== "ready") return [];
    return (["FY", "Q"] as const).filter((p) => state.data.takes[p] !== undefined);
  }, [state]);

  const value: DealLensDataContextValue = { state, period, setPeriod, availablePeriods };

  return <DealLensDataContext.Provider value={value}>{children}</DealLensDataContext.Provider>;
}

export function useDealLensData() {
  const ctx = useContext(DealLensDataContext);
  if (!ctx) {
    throw new Error("useDealLensData must be used within a DealLensDataProvider");
  }
  return ctx;
}
