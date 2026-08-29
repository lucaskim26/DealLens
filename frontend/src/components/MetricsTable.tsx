import { formatMetricValue } from "../lib/format";
import { getDefinition } from "../lib/glossary";

export interface MetricsTableRow {
  fiscal_year: number;
  end: string;
  values: Partial<Record<string, number>>;
}

const COLUMNS: { key: string; label: string; unit: "ratio" | "USD" }[] = [
  { key: "revenue_yoy_growth", label: "Ingresos interanual", unit: "ratio" },
  { key: "gross_margin", label: "Margen bruto", unit: "ratio" },
  { key: "operating_margin", label: "Margen operativo", unit: "ratio" },
  { key: "net_income_margin", label: "Margen neto", unit: "ratio" },
  { key: "free_cash_flow", label: "Flujo de caja libre", unit: "USD" },
  { key: "current_ratio", label: "Liquidez corriente", unit: "ratio" },
  { key: "leverage_ratio", label: "Ratio de endeudamiento", unit: "ratio" },
];

function formatCell(key: string, unit: "ratio" | "USD", value: number | undefined): string {
  if (value === undefined) return "—";
  return formatMetricValue(key, unit, value, true);
}

export function MetricsTable({ rows, periodType }: { rows: MetricsTableRow[]; periodType: "FY" | "Q" }) {
  return (
    <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
      <table className="w-full min-w-[640px] text-sm">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-400">
            <th className="px-4 py-3 font-medium">{periodType === "FY" ? "Ejercicio" : "Período"}</th>
            {COLUMNS.map((col) => (
              <th
                key={col.key}
                className="cursor-help px-4 py-3 text-right font-medium decoration-dotted underline-offset-4 hover:underline"
                title={getDefinition(col.key)}
              >
                {col.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((row) => (
            <tr key={row.end} className="hover:bg-slate-50">
              <td className="px-4 py-2.5 font-mono text-slate-600">
                {periodType === "FY" ? row.fiscal_year : row.end}
              </td>
              {COLUMNS.map((col) => (
                <td key={col.key} className="px-4 py-2.5 text-right font-mono text-slate-600">
                  {formatCell(col.key, col.unit, row.values[col.key])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
