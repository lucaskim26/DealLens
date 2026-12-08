import type { ModuleSlug } from "./modules";
import { MODULES } from "./modules";
import { readStringList } from "./provenanceFlags";
import type { Assessment } from "../components/analysis/AssessmentPanel";

// Milestone 16.0 step 3: analyses that survive a reload.
//
// One key, one versioned shape, one list. The version is in the key rather
// than inside the payload so a future schema change cannot half-read an old
// record: `dealLens.analyses.v2` simply starts empty and v1 stays on disk,
// recoverable, instead of being silently misparsed.
//
// The record is shaped the way a ROW would be, not the way this screen
// happens to need it. When accounts arrive (M18) this becomes a table and a
// sync, not a migration.
//
// Nothing here is a judgement DealLens made. `assessment`, `notes`,
// `conclusion` and `thesis` are all the reader's; `snapshot` is the only
// engine-produced field, and it exists so a thesis can be re-read six
// months later against the numbers that were true when it was written.

const KEY = "dealLens.analyses.v1";

export interface ModuleEntry {
  assessment: Assessment | null;
  notes: string;
  updatedAt: string;
}

/** One multiple, with the price and period it was actually built from.
 *
 * Milestone 16.1. The previous shape carried ONE price and ONE periodEnd
 * for all three multiples, taken from whichever existed first. That was
 * wrong for two of the sixteen published companies: SBUX would have frozen
 * a 2025 price beside a Price-to-Book computed from a 2018 one, under a
 * card labelled with the 2025 period. INTC the same with a 2023 P/E.
 *
 * Per-multiple provenance is the same rule src/basis.py applies one layer
 * down -- every per-share input on the basis of its OWN price. Collapsing
 * three multiples onto one price is that error repeated at the top of the
 * stack.
 */
export interface MultipleSnapshot {
  value: number | null;
  periodEnd: string | null;
  price: number | null;
  priceDate: string | null;
  /** Named limitations of this figure's provenance, frozen WITH it. A
   * journal entry read six months from now must still disclose what it
   * disclosed the day it was written, so this cannot be looked up live.
   *
   * THREE STATES (Milestone 16.2 remediation A), the same three the
   * published `provenance_flags` field has:
   *
   *     []        assessed, nothing to disclose
   *     [flag..]  assessed, carries these limitations
   *     null      NOT assessed -- the figure was frozen from a row that
   *               carried no provenance record, or the record predates
   *               this field. Never rendered as clean.
   *
   * The 16.1 shape was a plain `string[]` filled with `?? []`, which froze
   * an unassessed figure exactly as a clean one. */
  provenanceFlags: string[] | null;
}

/** The snapshot shape whose `provenanceFlags` is three-valued. Records
 * without it were written by the 16.1 shape, where `[]` is ambiguous. */
export const SNAPSHOT_PROVENANCE_VERSION = 2;

export interface ValuationSnapshot {
  periodType: "FY" | "Q";
  pe: MultipleSnapshot;
  pb: MultipleSnapshot;
  fcfYield: MultipleSnapshot;
  /** True for a record written before per-multiple provenance existed.
   * Its three multiples share one price and period because that is all
   * that was stored -- NOT because they were verified to agree. Such a
   * record is never presented as though its provenance were checked. */
  legacyFlatProvenance?: boolean;
  /** SNAPSHOT_PROVENANCE_VERSION when each multiple's `provenanceFlags`
   * distinguishes `[]` from `null`. Absent on records written before that,
   * whose `[]` cannot be trusted to mean "assessed clean". */
  provenanceVersion?: number;
}

/** A multiple with no figure. Its provenance is `null`: there is nothing
 * assessed to report, and a default of `[]` would make any fixture or
 * caller that fills in a value silently clean. */
export const EMPTY_MULTIPLE: MultipleSnapshot = {
  value: null,
  periodEnd: null,
  price: null,
  priceDate: null,
  provenanceFlags: null,
};

/** Why a conclusion was recorded without freezing the multiples.
 *
 * Milestone 16.1, decision D1. Unverifiable provenance must not block the
 * research workflow -- assessments, notes and the thesis all still save --
 * but it must stop unverified multiples being frozen into a permanent
 * record and presented later as what the reader knew. */
export type SnapshotWithheldReason =
  | "provenance_unknown"
  | "provenance_incomplete"
  | "provenance_incompatible"
  | "provenance_mismatched"
  | "provenance_stale_by_validation";

export interface SnapshotWithheld {
  reason: SnapshotWithheldReason;
  at: string;
  /** What the published data claimed, when it claimed anything. */
  engineCommit: string | null;
}

/** What recording a conclusion does about the multiples: freeze them, or
 * refuse and say why. Exactly one of the two, never both and never
 * neither, so a caller cannot forget to decide. */
export type ConclusionOutcome =
  | { snapshot: ValuationSnapshot }
  | { withheld: SnapshotWithheld };

/** The three prompts, kept as separate fields rather than one blob: on a
 * revisit "what would change my mind" is the paragraph you go looking for,
 * and it should not have to be found inside prose. */
export interface ThesisText {
  convinced: string;
  doubts: string;
  wouldChange: string;
}

export type ThesisField = keyof ThesisText;

export const EMPTY_THESIS: ThesisText = { convinced: "", doubts: "", wouldChange: "" };

export type Conclusion = "comprar" | "seguir" | "descartar";

export interface StoredAnalysis {
  id: string;
  ticker: string;
  startedAt: string;
  updatedAt: string;
  /** Set when the reader writes their thesis (step 4), never by visiting. */
  completedAt: string | null;
  modules: Partial<Record<ModuleSlug, ModuleEntry>>;
  /** The reader's own conclusion. DealLens never sets this. */
  conclusion: Conclusion | null;
  thesis: ThesisText;
  /** Frozen when the conclusion is first recorded, and never recomputed:
   * the point of the journal is what you believed WITH THE NUMBERS YOU HAD.
   *
   * null means one of TWO different things, and they must not be
   * conflated -- see `snapshotWithheld`. */
  snapshot: ValuationSnapshot | null;
  /** Set when the conclusion was recorded but the multiples could not be
   * frozen, because the published artifacts' provenance was not verified.
   *
   * This is the distinction that makes D1 safe. A snapshot whose VALUES are
   * all null is a company with no market-data run -- a pre-existing, honest
   * state. A withheld snapshot is a refusal. Rendering either as "—" would
   * make missing data and untrustworthy data look identical, which is the
   * confusion this whole milestone exists to remove. */
  snapshotWithheld: SnapshotWithheld | null;
  /** When the conclusion was recorded, so the thesis can be dated. */
  concludedAt: string | null;
}

export type ModuleStatus = "vacio" | "en_progreso" | "completado";

/**
 * A dimension is COMPLETE only when the reader recorded an assessment.
 *
 * Visiting a screen is not progress, and neither is reading it: the product
 * asks for a judgement, so only a judgement can close a dimension. Notes
 * alone mean "started" -- somebody was working here and stopped.
 *
 * "Evidencia insuficiente" completes a dimension like any other answer. It
 * IS the conclusion in that case, and treating it as unfinished would quietly
 * push readers toward claiming more than the evidence supports.
 */
export function moduleStatus(entry: ModuleEntry | undefined): ModuleStatus {
  if (!entry) return "vacio";
  if (entry.assessment !== null) return "completado";
  return entry.notes.trim() ? "en_progreso" : "vacio";
}

export function completedCount(analysis: StoredAnalysis | null): number {
  if (!analysis) return 0;
  return MODULES.filter((m) => moduleStatus(analysis.modules[m.slug]) === "completado").length;
}

// --- storage -------------------------------------------------------------
// Every read and write is guarded: localStorage throws in private mode in
// some browsers, and a disabled store must cost the reader persistence, not
// the whole app.
//
// THREE OUTCOMES, NEVER TWO. An earlier version collapsed "nothing saved"
// and "saved but unreadable" into the same empty array, which turned a read
// error into silent data loss: the journal showed nothing, and the next
// assessment overwrote the bytes that could not be parsed. Those are
// opposite situations and the store must not conflate them.

/** The slice of localStorage this module needs, injectable so the read and
 * write rules can be tested without a browser. */
export interface StoreBackend {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

export type UnreadableReason = "parse_error" | "invalid_structure" | "read_error";

export type StoreRead =
  | { status: "empty"; analyses: StoredAnalysis[] }
  | { status: "ready"; analyses: StoredAnalysis[] }
  | { status: "unreadable"; reason: UnreadableReason; detail: string };

function browserBackend(): StoreBackend | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

/** Shape check before anything is trusted. A record that is not an object
 * with the identifying fields is not "a record with some fields missing" --
 * it is evidence that the blob is not what this app wrote. */
function looksLikeAnalysis(raw: unknown): boolean {
  if (typeof raw !== "object" || raw === null) return false;
  const r = raw as Record<string, unknown>;
  const modulesOk =
    r.modules === undefined || (typeof r.modules === "object" && r.modules !== null);
  return typeof r.id === "string" && typeof r.ticker === "string" && modulesOk;
}

export function readStore(backend: StoreBackend | null = browserBackend()): StoreRead {
  if (backend === null) {
    // No storage object at all: nothing was ever saved here, so there is
    // nothing to lose. Writes will fail separately and say so.
    return { status: "empty", analyses: [] };
  }

  let raw: string | null;
  try {
    raw = backend.getItem(KEY);
  } catch (error) {
    return {
      status: "unreadable",
      reason: "read_error",
      detail: error instanceof Error ? error.message : String(error),
    };
  }

  if (raw === null || raw === "") return { status: "empty", analyses: [] };

  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch (error) {
    return {
      status: "unreadable",
      reason: "parse_error",
      detail: error instanceof Error ? error.message : String(error),
    };
  }

  if (!Array.isArray(parsed)) {
    return {
      status: "unreadable",
      reason: "invalid_structure",
      detail: `se esperaba una lista de análisis y se encontró ${typeof parsed}`,
    };
  }

  const bad = parsed.findIndex((row) => !looksLikeAnalysis(row));
  if (bad !== -1) {
    return {
      status: "unreadable",
      reason: "invalid_structure",
      detail: `el registro ${bad + 1} de ${parsed.length} no tiene la forma de un análisis`,
    };
  }

  return { status: "ready", analyses: parsed.map((row) => normalize(row as StoredAnalysis)) };
}

/** Tolerant read of a record written by an earlier build of v1: step 3
 * stored `thesis` as a plain string and had no `concludedAt`. Older records
 * are repaired on read rather than discarded -- losing somebody's notes to a
 * field rename would be unforgivable for a journal. */
function normalize(raw: StoredAnalysis): StoredAnalysis {
  const thesis = raw.thesis as unknown;
  return {
    ...raw,
    // `modules` is optional in the shape check, so give it a value rather
    // than letting every consumer guard a missing key.
    modules: raw.modules ?? {},
    thesis:
      typeof thesis === "string"
        ? { ...EMPTY_THESIS, convinced: thesis }
        : { ...EMPTY_THESIS, ...(thesis as Partial<ThesisText> | null) },
    concludedAt: raw.concludedAt ?? null,
    conclusion: raw.conclusion ?? null,
    snapshot: migrateSnapshot(raw.snapshot as unknown),
    snapshotWithheld: raw.snapshotWithheld ?? null,
  };
}

/** The flat snapshot shape, as records written before Milestone 16.1 hold
 * it. Declared rather than inferred so the migration below reads as the
 * translation it is. */
interface LegacyFlatSnapshot {
  price: number | null;
  priceDate: string | null;
  peRatio: number | null;
  pbRatio: number | null;
  fcfYield: number | null;
  periodEnd: string | null;
  periodType: "FY" | "Q";
}

/**
 * Carry a stored snapshot forward, whatever shape it is in.
 *
 * The journal is the part of DealLens worth keeping, so a shape change may
 * never cost somebody an analysis. The storage key is deliberately NOT
 * bumped for this: `dealLens.analyses.v2` would start empty and strand
 * every existing record, and the comment on KEY reserves that for a shape
 * that cannot be read at all. This one can be read.
 *
 * LEGACY PROVENANCE IS NEVER UPGRADED TO VERIFIED PROVENANCE. A flat
 * record's three multiples shared one price because that is all that was
 * stored, not because anything checked that they agreed -- and for SBUX and
 * INTC they demonstrably did not. The migration therefore sets
 * `legacyFlatProvenance`, and every surface that reads a snapshot says so
 * rather than attributing one price to three figures.
 *
 * NOR IS UNKNOWN PROVENANCE UPGRADED TO CLEAN (Milestone 16.2 remediation
 * A). A per-multiple record written before `provenanceVersion` existed
 * froze `provenance_flags ?? []`, so its `[]` may be a figure nobody
 * assessed -- and for every snapshot taken from the corpus published so
 * far, it was: no published valuation row carried the field. Such an `[]`
 * is read as `null`. A non-empty list is kept, because a flag can only have
 * come from a row that was assessed. Every record this returns is in the
 * three-valued shape, so a re-save cannot re-introduce the ambiguity.
 */
export function migrateSnapshot(raw: unknown): ValuationSnapshot | null {
  if (raw === null || raw === undefined || typeof raw !== "object") return null;

  // Already a per-multiple shape: make sure the three multiples exist so no
  // consumer has to guard them, and resolve what their flags mean.
  if ("pe" in raw || "pb" in raw) {
    const current = raw as Partial<ValuationSnapshot>;
    const trustEmpty = current.provenanceVersion === SNAPSHOT_PROVENANCE_VERSION;
    const multiple = (stored: Partial<MultipleSnapshot> | undefined): MultipleSnapshot => {
      const merged = { ...EMPTY_MULTIPLE, ...(stored ?? {}) };
      // M16.4: the shared reading -- a list with a malformed entry is not
      // a valid record either, so it is null, never partially kept.
      const flags = readStringList(merged.provenanceFlags);
      return {
        ...merged,
        provenanceFlags: flags === null || (flags.length === 0 && !trustEmpty) ? null : flags,
      };
    };
    return {
      periodType: current.periodType === "Q" ? "Q" : "FY",
      pe: multiple(current.pe),
      pb: multiple(current.pb),
      fcfYield: multiple(current.fcfYield),
      ...(current.legacyFlatProvenance ? { legacyFlatProvenance: true } : {}),
      provenanceVersion: SNAPSHOT_PROVENANCE_VERSION,
    };
  }

  const flat = raw as Partial<LegacyFlatSnapshot>;
  const shared = {
    periodEnd: flat.periodEnd ?? null,
    price: flat.price ?? null,
    priceDate: flat.priceDate ?? null,
    // A legacy record carries no flags. That is an absence of information,
    // never evidence that there was nothing to disclose -- so `null`.
    provenanceFlags: null,
  };
  return {
    periodType: flat.periodType === "Q" ? "Q" : "FY",
    pe: { ...shared, value: flat.peRatio ?? null },
    pb: { ...shared, value: flat.pbRatio ?? null },
    fcfYield: { ...shared, value: flat.fcfYield ?? null },
    legacyFlatProvenance: true,
    provenanceVersion: SNAPSHOT_PROVENANCE_VERSION,
  };
}

/** True when this browser will actually keep what we write.
 *
 * Probed rather than assumed: Safari's private mode and a blocked-cookies
 * setting both expose a localStorage object that throws on write, so
 * `"localStorage" in window` proves nothing. */
export function storageAvailable(): boolean {
  try {
    const probe = `${KEY}.probe`;
    // A separate probe key: never write to KEY itself to find out whether
    // writing works, or the test would destroy what it is testing for.
    localStorage.setItem(probe, "1");
    localStorage.removeItem(probe);
    return true;
  } catch {
    return false;
  }
}

/** The storage key, exposed so the UI can name it when it asks somebody to
 * rescue unreadable data by hand. */
export const STORAGE_KEY = KEY;

/** Returns false when the write did not land, so the UI can say so instead
 * of letting the reader believe their thesis is saved. */
export function saveAll(
  analyses: StoredAnalysis[],
  backend: StoreBackend | null = browserBackend(),
): boolean {
  if (backend === null) return false;
  try {
    backend.setItem(KEY, JSON.stringify(analyses));
    return true;
  } catch {
    // Out of quota or storage disabled. The in-memory copy still drives the
    // session; the next write will try again.
    return false;
  }
}

export function newAnalysis(ticker: string): StoredAnalysis {
  const now = new Date().toISOString();
  return {
    id: `${ticker}-${now}`,
    ticker,
    startedAt: now,
    updatedAt: now,
    completedAt: null,
    modules: {},
    conclusion: null,
    thesis: { ...EMPTY_THESIS },
    snapshot: null,
    snapshotWithheld: null,
    concludedAt: null,
  };
}

/** This company's current analysis: the most recent one, concluded or not.
 *
 * Recording a conclusion does NOT lock the record. A thesis you cannot
 * correct is a thesis people stop writing honestly, and more practically:
 * if concluding started a fresh analysis, stepping back into a dimension
 * right afterwards would silently open a second, empty record. Starting a
 * NEW analysis for a company you already judged is a deliberate act ("revisit
 * thesis"), which the journal grows in step 5 -- never a side effect of
 * navigation. */
export function activeAnalysis(analyses: StoredAnalysis[], ticker: string): StoredAnalysis | null {
  const mine = analyses
    .filter((a) => a.ticker === ticker)
    .sort((a, b) => a.startedAt.localeCompare(b.startedAt));
  return mine.length > 0 ? mine[mine.length - 1] : null;
}

export function analysisById(analyses: StoredAnalysis[], id: string): StoredAnalysis | null {
  return analyses.find((a) => a.id === id) ?? null;
}

/** Earlier analyses of the same company, newest first. These are history:
 * nothing in the app may write to them again. */
export function previousAnalyses(analyses: StoredAnalysis[], ticker: string): StoredAnalysis[] {
  const current = activeAnalysis(analyses, ticker);
  return analyses
    .filter((a) => a.ticker === ticker && a.id !== current?.id)
    .sort((a, b) => b.startedAt.localeCompare(a.startedAt));
}

/** One entry of a published valuation series, as much of it as a snapshot
 * needs. Structural rather than imported from types.ts so this module stays
 * testable without the artifact types. */
interface ValuationRow {
  metric: string;
  period_type: string;
  end: string;
  value: number;
  inputs: { metric: string; end: string; value: number }[];
  provenance_flags?: string[];
}

/** The multiples as they stand right now, to be frozen with a conclusion.
 *
 * Reads the already-computed valuation series rather than recomputing
 * anything: the snapshot must be exactly what the reader was looking at.
 *
 * EACH MULTIPLE CARRIES ITS OWN PRICE AND PERIOD. The previous version took
 * the price from whichever of the three existed first and showed it beside
 * all three, while its own comment claimed a snapshot "can never pair a
 * figure with a price it was not built from". That held for the anchor
 * only: measured across the sixteen published companies, SBUX would have
 * shown a 2025 price next to a Price-to-Book built from a 2018 one, and
 * INTC a 2026 price next to a 2023 P/E -- then written that into a
 * permanent journal entry.
 */
export function buildSnapshot(
  valuation: Record<string, ValuationRow[]> | null,
  periodType: "FY" | "Q",
): ValuationSnapshot {
  const multipleOf = (key: string): MultipleSnapshot => {
    const series = (valuation?.[key] ?? [])
      .filter((m) => m.period_type === periodType)
      .sort((a, b) => a.end.localeCompare(b.end));
    const latest = series.length > 0 ? series[series.length - 1] : null;
    if (latest === null) return { ...EMPTY_MULTIPLE };
    const price = latest.inputs.find((i) => i.metric === "market_price") ?? null;
    return {
      value: latest.value,
      periodEnd: latest.end,
      price: price?.value ?? null,
      priceDate: price?.end ?? null,
      // Frozen with the figure, so the disclosure survives a republish.
      // An absent field is frozen as `null` -- NOT assessed -- never as
      // `[]`, which would be the positive claim that nothing was flagged.
      provenanceFlags:
        // M16.4: the same reading every other consumer uses.
        readStringList(latest.provenance_flags),
    };
  };

  return {
    periodType,
    pe: multipleOf("pe_ratio"),
    pb: multipleOf("price_to_book"),
    fcfYield: multipleOf("fcf_yield"),
    provenanceVersion: SNAPSHOT_PROVENANCE_VERSION,
  };
}

/** What a compact surface (the journal list) must say about a frozen
 * snapshot's provenance: whether any FIGURE IT SHOWS carries a flag, and
 * whether any was frozen without an assessment.
 *
 * Final-review fix S1. The journal list printed the frozen multiples with
 * neither, so a flagged or unassessed figure read exactly like a clean
 * one. Only multiples with a value count -- a dash qualifies nothing. Both
 * can be true at once, and then both are said. */
export function snapshotProvenanceSummary(snapshot: ValuationSnapshot): {
  flagged: boolean;
  unassessed: boolean;
} {
  const shown = [snapshot.pe, snapshot.pb, snapshot.fcfYield].filter((m) => m.value !== null);
  return {
    flagged: shown.some((m) => (m.provenanceFlags ?? []).length > 0),
    unassessed: shown.some((m) => m.provenanceFlags === null),
  };
}

/** True when every non-null multiple shares one price and one period.
 *
 * Not used to gate anything -- a disagreement is now rendered honestly
 * rather than hidden -- but the invariant a test can assert over the whole
 * published corpus. */
export function snapshotIsInternallyConsistent(snapshot: ValuationSnapshot): boolean {
  const present = [snapshot.pe, snapshot.pb, snapshot.fcfYield].filter(
    (m) => m.value !== null,
  );
  if (present.length < 2) return true;
  const first = present[0];
  return present.every(
    (m) => m.periodEnd === first.periodEnd && m.priceDate === first.priceDate,
  );
}
