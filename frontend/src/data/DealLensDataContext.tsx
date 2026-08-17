import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { CalculatedByMetric, CompanyInfo, Insight, TakesByPeriod } from "../types";

interface DealLensData {
  company: CompanyInfo;
  takes: TakesByPeriod;
  insights: Insight[];
  calculated: CalculatedByMetric;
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
    ])
      .then(([company, takes, insights, calculated]) => {
        if (cancelled) return;
        setState({ status: "ready", data: { company, takes, insights, calculated } });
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
