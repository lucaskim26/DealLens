// Milestone 16.1: the wording for a named limitation of a figure's
// provenance, in one place.
//
// Same role derivedStyles.ts plays for reconstructed quarters: the copy for
// a marker lives beside the vocabulary rather than at each of the five
// places that render it, so the five cannot drift apart.
//
// THE WORDING MUST NOT IMPLY A CORRECTION. Nothing was adjusted. The number,
// the price and the arithmetic are exactly what they would have been without
// this milestone; what is disclosed is that the value and its price come
// from different states of the world. Copy like "corregido" or "ajustado"
// would be false, and copy like "dato poco confiable" would overclaim --
// the figure is arithmetically sound.
//
// Mirrors src/models.py's PROVENANCE_FLAGS. A flag the backend emits and
// this map does not know is rendered as its raw key rather than dropped: an
// unexplained marker is a prompt to come and add the copy, a silently
// missing one is a disclosure that never happened.

export interface ProvenanceFlagCopy {
  /** One clause, for use directly under a figure. */
  short: string;
  /** The full explanation, for a popover or a details block. */
  long: string;
}

export const RESTATED_VALUE_PRE_RESTATEMENT_PRICE =
  "restated_value_pre_restatement_price";

// Milestone 16.2. The same situation, except the engine could not determine
// whether a corporate action explains it. Separate copy, because "we cannot
// tell" is a different statement from "nothing explains this" and a reader
// deserves to know which one they are being given.
export const RESTATEMENT_BASIS_UNDETERMINED = "restatement_basis_undetermined";

export const PROVENANCE_FLAG_COPY: Record<string, ProvenanceFlagCopy> = {
  [RESTATED_VALUE_PRE_RESTATEMENT_PRICE]: {
    short: "Cifra corregida después, precio anterior a esa corrección.",
    long:
      "El precio de este período es el primero disponible después de que las " +
      "cifras se hicieron públicas por primera vez, que es lo correcto para no " +
      "usar información que el mercado todavía no tenía. Pero el valor que se " +
      "usa viene de una presentación posterior que corrigió el período, y en la " +
      "fecha de ese precio ese número todavía no existía. El cálculo es válido; " +
      "el valor y su precio describen momentos distintos. DealLens lo informa en " +
      "lugar de ajustarlo, porque ajustarlo exigiría decidir cuál de los dos " +
      "reemplazar, y eso cambiaría la metodología sin más evidencia que la que ya hay.",
  },
  [RESTATEMENT_BASIS_UNDETERMINED]: {
    short: "No se pudo determinar si una acción societaria explica la corrección.",
    long:
      "Las cifras de este período cambiaron entre dos presentaciones, y el precio " +
      "que se usa es anterior a la segunda. Un split explicaría ese cambio sin " +
      "alterar lo que la cifra significa, pero en este caso la evidencia no " +
      "alcanza para determinarlo: con un cero en uno de los dos lados no hay " +
      "proporción que comparar contra la de una acción societaria confirmada. " +
      "DealLens informa que no lo pudo establecer en lugar de suponer que está bien.",
  },
};

/** Flags present on any of a set of figures, in a stable order, without
 * duplicates -- for a section-level note above several series. */
export function collectFlags(groups: (string[] | undefined)[]): string[] {
  const seen: string[] = [];
  for (const group of groups) {
    for (const flag of group ?? []) {
      if (!seen.includes(flag)) seen.push(flag);
    }
  }
  return seen;
}

// Milestone 16.2. What is known about ONE figure's provenance.
//
// Three states, not two, and for the reason the backend's own field is
// three-valued: a figure whose row carries `provenance_flags: []` has been
// assessed and is clean, while a figure whose row predates the field, or
// whose row is not published at all, has not been assessed. Rendering the
// second as the first would be the app asserting something no run checked.
export type FigureProvenance =
  | { assessed: true; flags: string[] }
  | { assessed: false };

export const NOT_ASSESSED: FigureProvenance = { assessed: false };

/** The provenance of one figure, found by (period_type, end) within a
 * metric's own published series. */
export function figureProvenance(
  series: { period_type: string; end: string; provenance_flags?: string[] }[] | undefined,
  periodType: string,
  end: string,
): FigureProvenance {
  const row = (series ?? []).find(
    (m) => m.period_type === periodType && m.end === end,
  );
  // `undefined` is the field never having been written; `[]` is a run that
  // looked and found nothing.
  if (row === undefined || row.provenance_flags === undefined) return NOT_ASSESSED;
  return { assessed: true, flags: row.provenance_flags };
}

/** The valuation metrics with a flagged figure for this period, for the
 * aggregate disclosure.
 *
 * Returns `undefined` -- NOT an empty list -- when any figure in play was
 * never assessed. The two must not collapse: an empty list is the positive
 * claim that nothing is flagged, and making that claim from unstamped data
 * is the exact error this milestone exists to stop.
 *
 * The frontend mirror of `synthesis.flagged_valuation_metrics`. It considers
 * the metrics that have figures for the period, which is what the reading
 * is built from -- the insights behind it are generated from those figures. */
export function flaggedValuationMetrics(
  valuation: Record<string, { period_type: string; provenance_flags?: string[] }[]>,
  periodType: string,
): string[] | undefined {
  const flagged: string[] = [];
  let sawAny = false;
  for (const [metric, series] of Object.entries(valuation)) {
    const forPeriod = series.filter((m) => m.period_type === periodType);
    if (forPeriod.length === 0) continue;
    sawAny = true;
    if (forPeriod.some((m) => m.provenance_flags === undefined)) return undefined;
    if (forPeriod.some((m) => (m.provenance_flags ?? []).length > 0)) {
      flagged.push(metric);
    }
  }
  return sawAny ? flagged.sort() : undefined;
}

/** The provenance of a whole series: assessed only when EVERY figure in it
 * was, so a series that mixes stamped and legacy rows reports the weaker
 * answer rather than the flattering one. */
export function seriesProvenance(
  series: { provenance_flags?: string[] }[] | undefined,
): FigureProvenance {
  const rows = series ?? [];
  if (rows.length === 0) return NOT_ASSESSED;
  if (rows.some((m) => m.provenance_flags === undefined)) return NOT_ASSESSED;
  return {
    assessed: true,
    flags: collectFlags(rows.map((m) => m.provenance_flags)),
  };
}
