import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import type { CompanyInfo } from "../types";

// Milestone 16.0: the covered universe, split out of DealLensDataContext.
//
// Two providers now, because they answer different questions and have
// different lifetimes: this one is mounted once at the root and every screen
// needs it (the search box, the ticker picker, validating a ticker in the
// URL), while DealLensDataContext loads ONE company's ten artifacts and
// remounts whenever the route's ticker changes.
//
// Keeping them together would have meant either fetching a company's
// artifacts on the journal screen, which needs none of them, or teaching one
// provider two loading states.

interface CompaniesValue {
  companies: CompanyInfo[];
  /** Distinguishes "still fetching" from "fetched, and there are none" --
   * the second is a broken deploy and must not render as a spinner. */
  loading: boolean;
}

const CompaniesContext = createContext<CompaniesValue | null>(null);

export function CompaniesProvider({ children }: { children: ReactNode }) {
  const [companies, setCompanies] = useState<CompanyInfo[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    fetch("/data/companies.json")
      .then((r) => (r.ok ? r.json() : []))
      .catch(() => [])
      .then((result: CompanyInfo[]) => {
        if (cancelled) return;
        setCompanies(result);
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <CompaniesContext.Provider value={{ companies, loading }}>
      {children}
    </CompaniesContext.Provider>
  );
}

export function useCompanies(): CompaniesValue {
  const ctx = useContext(CompaniesContext);
  if (!ctx)
    throw new Error("useCompanies must be used within a CompaniesProvider");
  return ctx;
}
