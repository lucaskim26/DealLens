import { CompanyPicker } from "./CompanyPicker";
import { useDealLensData } from "../data/DealLensDataContext";

export function Header() {
  const { setView, view } = useDealLensData();

  return (
    <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/90 backdrop-blur-sm">
      <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-5">
        <div className="flex items-baseline gap-2.5">
          <button
            onClick={() => setView("index")}
            className="text-lg font-semibold tracking-tight text-slate-900 transition-colors hover:text-slate-600"
          >
            DealLens
          </button>
          <span className="hidden text-xs text-slate-400 sm:inline">
            inteligencia financiera para inversores minoristas
          </span>
        </div>
        {/* Only the picker lives here now. VerdictHero titles the page with
            the company's name and carries its ticker and CIK, so repeating
            any of that in the header was pure duplication. */}
        {/* On the index the grid itself is the chooser, and showing one
            company as "selected" there would imply a focus the screen
            doesn't have. The picker belongs to the detail view only. */}
        {view === "company" && <CompanyPicker />}
      </div>
    </header>
  );
}
