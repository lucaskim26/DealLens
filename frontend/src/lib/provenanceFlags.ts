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

// ---------------------------------------------------------------------------
// Milestone 16.4 (F1/F2): ONE runtime reading of a published string list.
//
// `provenance_flags` and `disclosed_metrics` arrive in published JSON, and
// the type annotations describe what a correct engine writes, not what a
// file can contain. Every consumer used to apply its own slightly different
// check (`=== undefined`, `?? []`, `Array.isArray`, `.length > 0`), and the
// differences decided whether a malformed value read as clean or not. This
// is now the only reading:
//
//     a list of non-empty strings   valid (`[]` included)
//     anything else                 null -- NOT a valid record
//
// A list with even one malformed entry is rejected whole: keeping the good
// entries and dropping the bad one would turn an unreadable record into a
// shorter, cleaner-looking one.

/** The value as a valid string list, or null when it is not one. */
export function readStringList(value: unknown): string[] | null {
  return Array.isArray(value) &&
    value.every((entry) => typeof entry === "string" && entry.length > 0)
    ? [...(value as string[])]
    : null;
}

/** Flags present on any of a set of figures, in a stable order, without
 * duplicates -- for a section-level note above several series. Groups that
 * are not valid flag lists contribute nothing here; whether they make the
 * set unassessed is decided by rowProvenance/combineProvenance, never by
 * this function. */
export function collectFlags(groups: readonly unknown[]): string[] {
  const seen: string[] = [];
  for (const group of groups) {
    for (const flag of readStringList(group) ?? []) {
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
//
// Final-review fix C1. "Not assessed" has several causes, and the copy used
// to attribute every one of them to old published data -- true for an
// unstamped row, false for a missing valuation.json or an engine mismatch.
// A not-assessed state may now carry the causes that were identified; the
// note states exactly those, and states none when none was identified.
export type UnassessedReason =
  /** Figures are published, but carry no provenance record. */
  | "unstamped"
  /** Figures needed to assess are not published or not loaded. */
  | "missing_figures"
  /** A reading's own record does not say whether its metrics were
   * assessed (`disclosed_metrics` absent or null). */
  | "no_record"
  /** The reading's engine knew a different set of valuation metrics. */
  | "engine_mismatch"
  /** The reading's record is present but could not be read (a field of
   * the wrong shape). */
  | "unreadable_record"
  /** Milestone 16.4 (F2). A figure's `provenance_flags` is present but is
   * not a valid flag list (null, not an array, or a malformed entry). */
  | "unreadable_figures";

//
// Milestone 16.5 (H1). The not-assessed state may also carry the flags that
// ARE known -- from the parts that were assessed. A set mixing a flagged
// figure with an unassessed one is "not assessed" as a whole, but its known
// warning is still a fact, and dropping it because something else is
// unknown was the defect: the warning vanished from AnalysisModule and
// ValuationSection. `knownFlags` is omitted (never `[]`) when nothing is
// known, so a not-assessed state without it says exactly what it did before.
export type FigureProvenance =
  | { assessed: true; flags: string[] }
  | { assessed: false; reasons?: UnassessedReason[]; knownFlags?: string[] };

/** Not assessed, cause not identified. Its note states no cause. */
export const NOT_ASSESSED: FigureProvenance = { assessed: false };

/** Not assessed, for these identified causes (deduplicated, in order). */
export function notAssessed(...reasons: UnassessedReason[]): FigureProvenance {
  return { assessed: false, reasons: [...new Set(reasons)] };
}

/** One sentence per cause, for the not-assessed note. Each says only what
 * is known: none of them claims the figures are wrong. */
export const UNASSESSED_REASON_COPY: Record<UnassessedReason, string> = {
  unstamped:
    "Las cifras publicadas son anteriores a que el motor registrara su procedencia.",
  missing_figures:
    "Faltan cifras publicadas que harían falta para evaluarla.",
  no_record:
    "El registro publicado de esta lectura no indica si sus métricas fueron evaluadas.",
  engine_mismatch:
    "La lectura viene de una versión del motor que considera métricas de valuación " +
    "distintas a las que esta app conoce.",
  unreadable_record:
    "El registro publicado de esta lectura tiene un formato que esta app no pudo interpretar.",
  unreadable_figures:
    "El registro de procedencia de algunas cifras publicadas tiene un formato que esta " +
    "app no pudo interpretar.",
};

/** Milestone 16.4 (F2). The provenance of ONE published row, from its raw
 * `provenance_flags` value -- the single rule every consumer uses:
 *
 *     []                        assessed, clean
 *     [flag, ...]               assessed, flagged
 *     absent (undefined)        not assessed: the row predates the field
 *     null / non-array / a
 *     list with a bad entry     not assessed: the record is unreadable
 */
export function rowProvenance(value: unknown): FigureProvenance {
  if (value === undefined) return notAssessed("unstamped");
  const flags = readStringList(value);
  return flags === null ? notAssessed("unreadable_figures") : { assessed: true, flags };
}

/** Several provenances as one: assessed only when EVERY part is (the
 * weaker answer wins), with every cause of every unassessed part, and the
 * flags of every assessed part. */
export function combineProvenance(parts: readonly FigureProvenance[]): FigureProvenance {
  // Every known flag, from assessed parts AND from the known flags an
  // unassessed part already carries (M16.5, H1).
  const flags = knownFlags(parts);
  const unassessed = parts.filter((p) => !p.assessed);
  if (unassessed.length > 0) {
    const reasons = [...new Set(unassessed.flatMap((p) => (p.assessed ? [] : (p.reasons ?? []))))];
    return {
      assessed: false,
      reasons,
      ...(flags.length > 0 ? { knownFlags: flags } : {}),
    };
  }
  return { assessed: true, flags };
}

/** The flags a provenance is KNOWN to carry, whatever its state: an
 * assessed one's flags, or a not-assessed one's known flags. */
export function flagsOf(p: FigureProvenance): string[] {
  return p.assessed ? p.flags : (p.knownFlags ?? []);
}

/** Flags known from any of several provenances, even when some are not
 * assessed -- for a disclosure that must never hide a known warning
 * behind a gap. */
export function knownFlags(parts: readonly FigureProvenance[]): string[] {
  return collectFlags(parts.map(flagsOf));
}

/** Final-review fix C1. States only the causes that were identified -- it
 * used to attribute every gap to old published data, which is false for a
 * missing valuation.json or an engine mismatch -- and none when none was.
 * Subjects are plural ("estos múltiplos", "las cifras de esta
 * dimensión"), so the closing clause is too. */
export function unassessedCopy(subject: string, reasons: readonly UnassessedReason[] = []): string {
  const causes = reasons.map((r) => UNASSESSED_REASON_COPY[r]).join(" ");
  return `DealLens no tiene registro de la procedencia de ${subject}.` +
    (causes ? ` ${causes}` : "") +
    ` No se puede afirmar que estén libres de las limitaciones que hoy sí se informan.`;
}

/** The provenance of one figure, found by (period_type, end) within a
 * metric's own published series. */
export function figureProvenance(
  series: { period_type: string; end: string; provenance_flags?: unknown }[] | undefined,
  periodType: string,
  end: string,
): FigureProvenance {
  const row = (series ?? []).find(
    (m) => m.period_type === periodType && m.end === end,
  );
  if (row === undefined) return notAssessed("missing_figures");
  return rowProvenance(row.provenance_flags);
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
  valuation: Record<string, { period_type: string; provenance_flags?: unknown }[]>,
  periodType: string,
): string[] | undefined {
  const flagged: string[] = [];
  let sawAny = false;
  for (const [metric, series] of Object.entries(valuation)) {
    const forPeriod = series.filter((m) => m.period_type === periodType);
    if (forPeriod.length === 0) continue;
    sawAny = true;
    const p = combineProvenance(forPeriod.map((m) => rowProvenance(m.provenance_flags)));
    if (!p.assessed) return undefined;
    if (p.flags.length > 0) flagged.push(metric);
  }
  return sawAny ? flagged.sort() : undefined;
}

/** The provenance of a whole series: assessed only when EVERY figure in it
 * was, so a series that mixes stamped and legacy rows reports the weaker
 * answer rather than the flattering one. */
export function seriesProvenance(
  series: { provenance_flags?: unknown }[] | undefined,
): FigureProvenance {
  const rows = series ?? [];
  if (rows.length === 0) return notAssessed("missing_figures");
  return combineProvenance(rows.map((m) => rowProvenance(m.provenance_flags)));
}

// ---------------------------------------------------------------------------
// Milestone 16.2 remediation B: the disclosure for an AGGREGATE valuation
// reading, resolved PER CONTRIBUTING METRIC from two sources.
//
// The screen can hold two records of the same thing: the published figures
// (valuation.json) and the reading's own `disclosed_metrics`
// (synthesis.json). They are produced by the same run, but nothing prevents
// one being newer than the other. The previous resolution was
// `fromFigures ?? recorded`, and `undefined` from the figures meant BOTH "no
// figures for this period" and "a figure here was never assessed" -- so in
// the second case a recorded `[]` won and the reading was shown as fully
// assessed beside a figure nobody checked.
//
// The rules, per metric the reading actually rests on:
//
//   figures present, all stamped     assessed by the figures
//   figures present, any unstamped   NOT assessed -- a recorded [] cannot
//                                    vouch for figures it was not built from
//   no figures for the period        missing DATA, not missing provenance:
//                                    the record decides, and an absent or
//                                    null record means not assessed
//
// and a warning known from EITHER source is always kept: an absent or null
// field, or a less complete source, never overrides a known flag.
//
// The aggregate calculation is untouched (option B): this decides only what
// is disclosed about the reading, never which metrics count in it.

/** What is known about a reading's contributing metrics. `complete` is
 * true only when every one of them was assessed. `flagged` lists the
 * metrics known to carry a limitation, even when `complete` is false.
 * `reasons` names why it is incomplete (empty when complete). */
export interface AggregateDisclosure {
  flagged: string[];
  complete: boolean;
  reasons: UnassessedReason[];
}

/** The valuation metrics an aggregate reading can rest on, in the
 * backend's fixed order (src/synthesis.py `_ALL_VALUATION_METRICS`).
 *
 * Milestone 16.3 (D1). This is a mirror of a backend constant, and the two
 * are held together by tests rather than by hand: lib/valuationMetrics
 * .test.ts parses the Python tuple and tests/test_valuation_metrics_parity
 * .py parses this line, so a metric added, removed or reordered on either side
 * fails BOTH suites. Keep this a single-line array literal -- the Python
 * test reads it with a regular expression and fails loudly if it cannot.
 *
 * A shared JSON file was considered and rejected: the backend would have to
 * load a file at import time, and Vite's dev server refuses imports from
 * outside frontend/ unless `server.fs.allow` is widened. Parity tests give
 * the same guarantee at zero build cost. */
export const VALUATION_METRICS = ["pe_ratio", "price_to_book", "fcf_yield"] as const;

/** Which metrics a valuation reading rests on, and whether this bundle's
 * metric list provably matches the one that produced the reading.
 *
 * Milestone 16.3 (D1), the runtime half. The parity tests stop the lists
 * diverging in this repository, but a deployed bundle can still meet data
 * from a newer engine. The reading itself says how many metrics its engine
 * knew (`metrics_expected`) and names some of them (`missing_metrics`,
 * `disclosed_metrics`), so a divergence is detectable from the data alone:
 *
 *   - every metric the reading NAMES as flagged is treated as contributing,
 *     known to this list or not -- a warning is never hidden for want of a
 *     list entry;
 *   - if the reading's engine knew a different number of metrics, or names
 *     one this list lacks, `listVerified` is false and the caller must not
 *     claim the reading was fully assessed, because a metric it cannot name
 *     may have gone unchecked.
 *
 * Final-review fix R1. The reading is published JSON, so every field is
 * treated as untrusted: a missing, null or malformed `missing_metrics` or
 * `disclosed_metrics` used to throw (it was spread directly). It now makes
 * the list unverified -- never complete -- with the cause named in
 * `issues`, and every known metric is kept as contributing, since which
 * ones are missing cannot be known. */
export function contributingValuationMetrics(reading: {
  missing_metrics?: unknown;
  metrics_expected?: unknown;
  disclosed_metrics?: unknown;
}): { metrics: string[]; listVerified: boolean; issues: UnassessedReason[] } {
  const known = new Set<string>(VALUATION_METRICS);
  const missingList = readStringList(reading.missing_metrics);
  // An absent or null disclosure is a legitimate state (not assessed),
  // handled by the caller; only a present-but-malformed one is a problem.
  const disclosedList =
    reading.disclosed_metrics === undefined || reading.disclosed_metrics === null
      ? []
      : readStringList(reading.disclosed_metrics);

  const missing = new Set(missingList ?? []);
  const metrics = [
    ...new Set([...VALUATION_METRICS, ...(disclosedList ?? [])]),
  ].filter((m) => !missing.has(m));

  const issues: UnassessedReason[] = [];
  if (missingList === null || disclosedList === null) {
    issues.push("unreadable_record");
  } else if (
    reading.metrics_expected !== VALUATION_METRICS.length ||
    ![...missingList, ...disclosedList].every((m) => known.has(m))
  ) {
    issues.push("engine_mismatch");
  }

  return { metrics, listVerified: issues.length === 0, issues };
}

export function resolveValuationDisclosure({
  contributing,
  listVerified = true,
  listIssues,
  valuation,
  periodType,
  recorded,
}: {
  /** The metrics the reading rests on -- see contributingValuationMetrics. */
  contributing: readonly string[];
  /** False when the reading's engine may know metrics this bundle cannot
   * name, or its record could not be read. Never complete then. */
  listVerified?: boolean;
  /** Why the list is unverified; defaults to an engine mismatch. */
  listIssues?: UnassessedReason[];
  /** The published figures, or null when none were loaded. */
  valuation: Record<string, { period_type: string; provenance_flags?: unknown }[]> | null | undefined;
  periodType: string | undefined;
  /** The reading's own `disclosed_metrics`; absent/null = not assessed. */
  recorded: unknown;
}): AggregateDisclosure {
  // Milestone 16.4: the record and every figure are read with the shared
  // rules (readStringList / rowProvenance), never with local checks.
  const record = readStringList(recorded);
  const recordGap: UnassessedReason =
    recorded === undefined || recorded === null ? "no_record" : "unreadable_record";
  const flagged = new Set<string>();
  const reasons = new Set<UnassessedReason>();
  if (!listVerified) {
    for (const r of listIssues && listIssues.length > 0 ? listIssues : ["engine_mismatch" as const]) {
      reasons.add(r);
    }
  }

  for (const metric of contributing) {
    // A warning the record already knows about is kept whatever the
    // figures say -- the record describes the reading on screen.
    if (record !== null && record.includes(metric)) flagged.add(metric);

    const figures =
      valuation && periodType
        ? (valuation[metric] ?? []).filter((m) => m.period_type === periodType)
        : [];

    if (figures.length === 0) {
      // Missing data: only the record can speak for this metric, and here
      // it does not -- both causes are true, so both are named.
      if (record === null) {
        reasons.add("missing_figures");
        reasons.add(recordGap);
      }
      continue;
    }

    const parts = figures.map((m) => rowProvenance(m.provenance_flags));
    // A known warning on an assessed figure is never hidden by a gap beside it.
    if (knownFlags(parts).length > 0) flagged.add(metric);
    const combined = combineProvenance(parts);
    if (!combined.assessed) {
      // Unassessed or unreadable figures on screen. Never clean, whatever
      // the record says.
      for (const r of combined.reasons ?? []) reasons.add(r);
    }
  }

  return {
    flagged: [...flagged].sort(),
    complete: reasons.size === 0,
    reasons: [...reasons],
  };
}

/** Milestone 16.4 (F1). The disclosure for a reading shown WITHOUT its
 * figures -- the company index card, which loads only synthesis.json.
 * The same rules as resolveValuationDisclosure with no figures, except that
 * a missing record is not also called "missing figures": the card never
 * loads figures, so their absence is not a finding.
 *
 *     disclosed_metrics []                    clean
 *     disclosed_metrics [metric, ...]         flagged
 *     absent or null                          not assessed (no record)
 *     number / boolean / object / bad entry   not assessed (unreadable)
 *
 * plus the runtime guard: an engine whose metric list differs, or a
 * malformed `missing_metrics`, is never shown as fully assessed. */
export function recordOnlyDisclosure(reading: {
  missing_metrics?: unknown;
  metrics_expected?: unknown;
  disclosed_metrics?: unknown;
}): AggregateDisclosure {
  const { metrics, listVerified, issues } = contributingValuationMetrics(reading);
  const record = readStringList(reading.disclosed_metrics);
  const reasons = new Set<UnassessedReason>(listVerified ? [] : issues);
  if (record === null) {
    reasons.add(
      reading.disclosed_metrics === undefined || reading.disclosed_metrics === null
        ? "no_record"
        : "unreadable_record",
    );
  }
  return {
    flagged: (record ?? []).filter((m) => metrics.includes(m)).sort(),
    complete: reasons.size === 0,
    reasons: [...reasons],
  };
}
