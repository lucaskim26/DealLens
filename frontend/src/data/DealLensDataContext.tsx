import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import type {
  CalculatedByMetric,
  CompanyInfo,
  CrossContextByPeriod,
  DerivationIndex,
  DiffByPeriod,
  Insight,
  ReadByPeriod,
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
  // Milestone 14: read.json/cross_context.json are required backend
  // artifacts too (same reasoning as synthesis.json above), fetched with
  // the same tolerant pattern for the same reason.
  read: ReadByPeriod | null;
  crossContext: CrossContextByPeriod | null;
  // Milestone 15: same required-artifact, tolerant-fetch reasoning as
  // read/crossContext above.
  diff: DiffByPeriod | null;
  // Milestone 15.8: the arithmetic behind derived quarters, for provenance
  // popovers. Fetched with the same tolerant pattern as everything above --
  // and here that tolerance is load-bearing rather than merely consistent.
  //
  // Whether a number is derived is carried by the `derived` booleans inside
  // calculated.json and insights.json, which are always present. This file
  // only supplies the EXPLANATION. So a missing derivations.json costs the
  // popover, not the marker: derived figures stay correctly distinguished
  // from filed ones either way, and lib/derivations.ts reports the
  // explanation as unavailable instead of quietly dropping it.
  //
  // Making this a hard failure would trade that graceful, honest degradation
  // for a blank page, and would also mean any deploy of data synced before
  // this milestone takes the whole app down.
  derivations: DerivationIndex | null;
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
  // Which company these artifacts belong to. Read-only now: Milestone 16.0
  // moved it to the URL, so it is a route parameter passed in as a prop
  // rather than state this provider owns. Switching companies is a
  // navigation, which is why there is no setter here any more.
  ticker: string;
}

const DealLensDataContext = createContext<DealLensDataContextValue | null>(
  null,
);

async function fetchJson<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok) {
    throw new Error(
      `Failed to load ${path}: ${response.status} ${response.statusText}`,
    );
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

export function DealLensDataProvider({
  ticker,
  children,
}: {
  ticker: string;
  children: ReactNode;
}) {
  const [state, setState] = useState<LoadState>({ status: "loading" });
  const [period, setPeriod] = useState<"FY" | "Q">("FY");

  useEffect(() => {
    let cancelled = false;

    // Reset to loading immediately on ticker change so the previous
    // company's data is never shown while the new company's is in flight.
    setState({ status: "loading" });

    Promise.all([
      fetchJson<CompanyInfo>(`/data/${ticker}/company.json`),
      fetchJson<TakesByPeriod>(`/data/${ticker}/take.json`),
      fetchJson<Insight[]>(`/data/${ticker}/insights.json`),
      fetchJson<CalculatedByMetric>(`/data/${ticker}/calculated.json`),
      fetchJsonOptional<CalculatedByMetric>(`/data/${ticker}/valuation.json`),
      fetchJsonOptional<ValuationInsight[]>(
        `/data/${ticker}/valuation_insights.json`,
      ),
      fetchJsonOptional<SynthesisByPeriod>(`/data/${ticker}/synthesis.json`),
      fetchJsonOptional<ReadByPeriod>(`/data/${ticker}/read.json`),
      fetchJsonOptional<CrossContextByPeriod>(
        `/data/${ticker}/cross_context.json`,
      ),
      fetchJsonOptional<DiffByPeriod>(`/data/${ticker}/diff.json`),
      fetchJsonOptional<DerivationIndex>(`/data/${ticker}/derivations.json`),
    ])
      .then(
        ([
          company,
          takes,
          insights,
          calculated,
          valuation,
          valuationInsights,
          synthesis,
          read,
          crossContext,
          diff,
          derivations,
        ]) => {
          if (cancelled) return;
          setState({
            status: "ready",
            data: {
              company,
              takes,
              insights,
              calculated,
              valuation,
              valuationInsights,
              synthesis,
              read,
              crossContext,
              diff,
              derivations,
            },
          });
          // Keep the current period if the new company has data for it
          // (preserves the user's FY/Q choice across a company switch);
          // otherwise fall back to FY, or Q if that's all this company has.
          setPeriod((prev) => (takes[prev] ? prev : takes.FY ? "FY" : "Q"));
        },
      )
      .catch((err: Error) => {
        if (cancelled) return;
        setState({ status: "error", message: err.message });
      });

    return () => {
      cancelled = true;
    };
  }, [ticker]);

  const availablePeriods = useMemo<("FY" | "Q")[]>(() => {
    if (state.status !== "ready") return [];
    return (["FY", "Q"] as const).filter(
      (p) => state.data.takes[p] !== undefined,
    );
  }, [state]);

  const value: DealLensDataContextValue = {
    state,
    period,
    setPeriod,
    availablePeriods,
    ticker,
  };

  return (
    <DealLensDataContext.Provider value={value}>
      {children}
    </DealLensDataContext.Provider>
  );
}

export function useDealLensData() {
  const ctx = useContext(DealLensDataContext);
  if (!ctx) {
    throw new Error(
      "useDealLensData must be used within a DealLensDataProvider",
    );
  }
  return ctx;
}
