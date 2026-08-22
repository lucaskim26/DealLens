import { useDealLensData } from "../data/DealLensDataContext";

// Modeled directly on PeriodToggle.tsx's pattern: same button-group shell,
// same active/inactive styling, same "hide if there's nothing to choose
// between" rule.
export function CompanyPicker() {
  const { ticker, setTicker, companies } = useDealLensData();

  if (companies.length < 2) return null;

  return (
    <div className="inline-flex rounded-full border border-slate-200 bg-slate-100 p-1">
      {companies.map((company) => (
        <button
          key={company.ticker}
          onClick={() => setTicker(company.ticker)}
          className={`rounded-full px-3 py-1.5 font-mono text-sm font-medium transition-colors ${
            ticker === company.ticker
              ? "bg-white text-slate-900 shadow-sm"
              : "text-slate-500 hover:text-slate-700"
          }`}
        >
          {company.ticker}
        </button>
      ))}
    </div>
  );
}
