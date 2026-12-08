import type { BusinessQuality, InsightEvidence, ValuationDirection, ValuationLevel } from "../types";

// Milestone 16.4 (F3): runtime reading of the categorical fields a reading
// carries.
//
// Every style and label table in the app is keyed by these values, and a
// lookup with a value the table does not know returns undefined -- which
// crashed SynthesisSection (`style.text`) on an unknown or missing
// `direction`, and made other surfaces print a blank label or a fallback
// colour that implies an answer. These functions return the value only
// when it is one the tables know, and null otherwise, so a caller renders
// an explicit "no interpretable" state instead of guessing.
//
// The neutral fallback is deliberately NOT "fair"/"mixed"/"Neutral": each of
// those is a real reading with a meaning, and borrowing one for a value
// that could not be read would fabricate an interpretation.

const DIRECTIONS: readonly ValuationDirection[] = ["cheap", "rich", "fair", "mixed"];
const QUALITIES: readonly BusinessQuality[] = ["strong", "mixed", "weak"];
const LEVELS: readonly ValuationLevel[] = ["high", "fair", "low"];

function oneOf<T extends string>(allowed: readonly T[], value: unknown): T | null {
  return typeof value === "string" && (allowed as readonly string[]).includes(value)
    ? (value as T)
    : null;
}

export const readValuationDirection = (v: unknown) => oneOf(DIRECTIONS, v);
export const readBusinessQuality = (v: unknown) => oneOf(QUALITIES, v);
export const readValuationLevel = (v: unknown) => oneOf(LEVELS, v);

/** A coverage count ("3 de 3 métricas"): a finite, non-negative integer. */
export function readCount(v: unknown): number | null {
  return typeof v === "number" && Number.isInteger(v) && v >= 0 ? v : null;
}

/** Milestone 16.5. A coverage PAIR ("N de M"): both valid counts, and N
 * never above M -- "5 de 3" is not a coverage, it is a malformed record. */
export function readCoverage(
  available: unknown,
  expected: unknown,
): { available: number; expected: number } | null {
  const a = readCount(available);
  const e = readCount(expected);
  return a !== null && e !== null && a <= e ? { available: a, expected: e } : null;
}

/** Milestone 16.5 (G1). A fiscal year as a four-digit integer, or null --
 * so a missing year can never print as "FYundefined" or "FYnull". */
export function readFiscalYear(v: unknown): number | null {
  return typeof v === "number" && Number.isInteger(v) && v >= 1000 && v <= 9999 ? v : null;
}

/** Milestone 16.5 (G1). The short period label a reading is shown with:
 * "FY2025" or "Trim.", or null (omit it) when the period cannot be read.
 * Omitting is the existing convention -- a card with no reading shows no
 * period label either. */
export function readPeriodLabel(periodType: unknown, fiscalYear: unknown): string | null {
  if (periodType === "Q") return "Trim.";
  if (periodType !== "FY") return null;
  const year = readFiscalYear(fiscalYear);
  return year === null ? null : `FY${year}`;
}

/** Milestone 16.5 (G3). An insight's evidence series, or null when it is
 * not one: every entry must carry the fields the sparkline and the derived
 * note read (`metric`, `period_type`, `end`, a finite `value`, a
 * numeric `fiscal_year`, a boolean `derived`). One bad entry rejects the
 * series -- drawing the remaining points would show a shorter series as if
 * it were the whole one. A valid EMPTY list is returned as [] and is
 * distinct from null. */
export function readEvidence(v: unknown): InsightEvidence[] | null {
  if (!Array.isArray(v)) return null;
  const ok = v.every(
    (e) =>
      typeof e === "object" && e !== null &&
      typeof e.metric === "string" &&
      typeof e.period_type === "string" &&
      typeof e.end === "string" &&
      typeof e.value === "number" && Number.isFinite(e.value) &&
      typeof e.fiscal_year === "number" && Number.isFinite(e.fiscal_year) &&
      typeof e.derived === "boolean",
  );
  return ok ? (v as InsightEvidence[]) : null;
}

/** Copy for an evidence series that could not be read (G3). */
export const UNREADABLE_EVIDENCE_COPY =
  "La serie publicada detrás de esta lectura tiene un formato que esta app no pudo " +
  "interpretar, así que no se grafica.";

/** Copy for caveats that could not be read (G2). Says the caveats exist
 * but could not be shown -- never that there are none. */
export const UNREADABLE_CAVEATS_COPY =
  "Las salvedades publicadas sobre esta evidencia tienen un formato que esta app no " +
  "pudo interpretar, así que no se muestran. Que no se muestren no significa que no existan.";

/** The label shown in place of a value that could not be read. Says what
 * happened, and nothing about what the reading would have been. */
export const UNREADABLE_READING_LABEL = "No interpretable";

/** One sentence for a reading whose categorical field could not be read. */
export const UNREADABLE_READING_COPY =
  "El registro publicado de esta lectura tiene un formato que esta app no pudo " +
  "interpretar, así que no se muestra ninguna conclusión.";

/** Neutral styling for an unreadable value: muted, and visibly not one of
 * the real readings' colours. Milestone 16.5: italic and a dashed border,
 * plus the "?" mark below, so it is told apart from the valid slate "En
 * línea" by shape and wording, not by a shade of grey alone. */
export const UNREADABLE_STYLE = {
  text: "italic text-slate-500",
  bg: "bg-slate-50",
  border: "border-dashed border-slate-300",
  dot: "bg-slate-300",
  label: UNREADABLE_READING_LABEL,
} as const;

/** A visible, non-colour marker shown before "No interpretable". */
export const UNREADABLE_MARK = "?";

/** Recharts needs a colour value for the sparkline. */
export const UNREADABLE_HEX = "#94a3b8"; // slate-400
