import { useDealLensData } from "../data/DealLensDataContext";

// Milestone 15.6: a native <select>, not the button group this started as.
// The original design (one pill per company, modeled on PeriodToggle) was
// explicitly scoped to "the current 4-company scale unless the UI makes
// that clearly unsuitable" -- at 16 companies it became unsuitable: the
// pills measured 822px, overflowing the 1024px header container on
// desktop and pushing the page 576px wide on a 375px phone.
//
// A native select scales to any number of companies, costs no JS state,
// is keyboard- and screen-reader-accessible for free, and on iOS/Android
// opens the platform's own picker -- a better mobile experience than a
// horizontally-scrolling pill strip would have been.
export function CompanyPicker() {
  const { ticker, setTicker, companies } = useDealLensData();

  if (companies.length < 2) return null;

  return (
    <select
      aria-label="Elegir empresa"
      value={ticker}
      onChange={(e) => setTicker(e.target.value)}
      className="max-w-[15rem] cursor-pointer truncate rounded-full border border-slate-200 bg-slate-100 py-1.5 pr-8 pl-3 font-mono text-sm font-medium text-slate-900 transition-colors hover:border-slate-300 focus:ring-2 focus:ring-slate-300 focus:outline-none"
    >
      {companies.map((company) => (
        <option key={company.ticker} value={company.ticker}>
          {company.ticker} · {company.name}
        </option>
      ))}
    </select>
  );
}
