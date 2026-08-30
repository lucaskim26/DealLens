import { useDealLensData } from "../data/DealLensDataContext";
import { CompanyPicker } from "./CompanyPicker";

export function Header() {
  const { state } = useDealLensData();
  const company = state.status === "ready" ? state.data.company : null;

  return (
    <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/90 backdrop-blur-sm">
      <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-5">
        <div className="flex items-baseline gap-2.5">
          <span className="text-lg font-semibold tracking-tight text-slate-900">DealLens</span>
          <span className="hidden text-xs text-slate-400 sm:inline">
            inteligencia financiera para inversores minoristas
          </span>
        </div>
        <div className="flex min-w-0 items-center gap-3">
          <CompanyPicker />
          {/* The picker itself now shows the ticker, so repeating it here
              would be redundant -- this carries the company's full name and
              CIK instead, and is dropped entirely on narrow screens where
              there is no room for it. `truncate` keeps a long entity name
              from widening the header the way 16 pills once did. */}
          <span className="hidden truncate text-sm text-slate-400 lg:inline">
            {company ? `${company.name} · CIK ${company.cik}` : "Cargando…"}
          </span>
        </div>
      </div>
    </header>
  );
}
