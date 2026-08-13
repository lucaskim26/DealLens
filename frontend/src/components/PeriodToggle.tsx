import { useDealLensData } from "../data/DealLensDataContext";

const LABELS: Record<"FY" | "Q", string> = { FY: "Annual", Q: "Quarterly" };

export function PeriodToggle() {
  const { period, setPeriod, availablePeriods } = useDealLensData();

  if (availablePeriods.length < 2) return null;

  return (
    <div className="inline-flex rounded-full border border-slate-200 bg-slate-100 p-1">
      {availablePeriods.map((p) => (
        <button
          key={p}
          onClick={() => setPeriod(p)}
          className={`rounded-full px-4 py-1.5 text-sm font-medium transition-colors ${
            period === p
              ? "bg-white text-slate-900 shadow-sm"
              : "text-slate-500 hover:text-slate-700"
          }`}
        >
          {LABELS[p]}
        </button>
      ))}
    </div>
  );
}
