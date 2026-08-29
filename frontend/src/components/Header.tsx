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
        <div className="flex items-center gap-3">
          <CompanyPicker />
          <div className="flex items-baseline gap-2 text-sm">
            <span className="font-mono font-semibold text-slate-700">{company?.ticker ?? "—"}</span>
            <span className="hidden text-slate-400 sm:inline">
              {company ? `${company.name} · CIK ${company.cik}` : "Cargando…"}
            </span>
          </div>
        </div>
      </div>
    </header>
  );
}
