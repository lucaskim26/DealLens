import { useLocation, useNavigate, useParams } from "react-router-dom";
import { useCompanies } from "../data/CompaniesContext";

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
//
// Milestone 16.0: switching company is a navigation now, and it keeps you on
// the same screen -- swapping only the ticker segment of the path, so
// comparing two companies' Risk modules does not send you back to an
// overview each time.
export function CompanyPicker() {
  const { ticker } = useParams();
  const { companies } = useCompanies();
  const navigate = useNavigate();
  const location = useLocation();

  if (companies.length < 2 || !ticker) return null;

  const onChange = (next: string) => {
    const rest = location.pathname.split("/").slice(2).join("/");
    navigate(`/${next}${rest ? `/${rest}` : ""}`);
  };

  return (
    <select
      aria-label="Elegir empresa"
      value={ticker}
      onChange={(e) => onChange(e.target.value)}
      // w-full inside a min-w-0 flex child: on a 375px phone the 240px
      // select used to push the header to 510px and scroll the whole page
      // sideways. It truncates instead.
      className="w-full max-w-[9rem] cursor-pointer truncate rounded-control border border-slate-300 bg-white py-1.5 pr-8 pl-3 font-mono text-sm font-medium text-slate-900 transition-colors hover:border-slate-400 sm:max-w-[15rem]"
    >
      {companies.map((company) => (
        <option key={company.ticker} value={company.ticker}>
          {company.ticker} · {company.name}
        </option>
      ))}
    </select>
  );
}
