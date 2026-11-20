import { formatMetricValue } from "../lib/format";
import { getDefinition } from "../lib/glossary";
import { derivedTextClasses } from "../lib/derivedStyles";
import { PROVENANCE_FLAG_COPY } from "../lib/provenanceFlags";

export interface MetricsTableRow {
  fiscal_year: number;
  end: string;
  values: Partial<Record<string, number>>;
  // Milestone 15.8. Per cell, because one row can mix a derived Free Cash
  // Flow with a reported balance-sheet ratio -- marking the whole row would
  // claim more than the evidence does.
  derived: Partial<Record<string, boolean>>;
  // The arithmetic as plain text, built upstream where the derivation index
  // lives. Absent when the explanation could not be resolved; the cell is
  // still marked, because whether a number is derived does not depend on
  // whether its explanation loaded.
  derivationTitles: Partial<Record<string, string>>;
  // Milestone 16.2. Per cell, for the same reason `derived` is: one row can
  // mix a figure carrying a provenance limitation with figures that do not,
  // and marking the row would claim more than the evidence does.
  //
  // WHY THIS IS HERE WHILE NO CELL USES IT. The columns this table shows are
  // all fundamental metrics -- margins, growth, cash flow, balance-sheet
  // ratios -- and a provenance flag describes a value paired with a MARKET
  // PRICE, which only a valuation metric has. So the current population is
  // zero, and a test asserts that rather than leaving it to be assumed. The
  // wiring exists so that the day a flagged figure does reach this table it
  // is disclosed, instead of appearing here as a clean number while the
  // same figure is qualified two screens away. That asymmetry is exactly
  // what the audit of Milestone 16.1 found.
  provenanceFlags: Partial<Record<string, string[]>>;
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
              {COLUMNS.map((col) => {
                const flags = row.provenanceFlags[col.key] ?? [];
                const flagTitle = flags
                  .map((f) => PROVENANCE_FLAG_COPY[f]?.long ?? f)
                  .join("\n\n");
                return (
                <td key={col.key} className="px-4 py-2.5 text-right font-mono text-slate-600">
                  {flags.length > 0 && (
                    // A marker, not a panel: this wrapper is
                    // `overflow-x-auto` and clips positioned children, so
                    // the table keeps the `title` idiom its headers and
                    // derived cells already use. The full copy still
                    // reaches the reader through the section note above.
                    <span
                      className="mr-1 cursor-help text-amber-600"
                      title={flagTitle}
                      data-testid="provenance-cell-marker"
                      aria-label="limitación de procedencia informada"
                    >
                      !
                    </span>
                  )}
                  {row.derived[col.key] ? (
                    // A `title` rather than the positioned popover the cards
                    // use. This table's wrapper is `overflow-x-auto`, which
                    // clips any absolutely-positioned child -- a panel opening
                    // above a top row, or beside a right-hand column, would be
                    // cut off or would force the table to scroll. `title` also
                    // matches what the column headers already do for glossary
                    // definitions, so the table keeps one tooltip idiom.
                    // The trade is the SEC links, which the cards carry.
                    <span className={derivedTextClasses} title={row.derivationTitles[col.key]}>
                      {formatCell(col.key, col.unit, row.values[col.key])}
                    </span>
                  ) : (
                    formatCell(col.key, col.unit, row.values[col.key])
                  )}
                </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
