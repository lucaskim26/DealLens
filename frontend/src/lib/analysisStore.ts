import type { ModuleSlug } from "./modules";
import { MODULES } from "./modules";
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

export interface ValuationSnapshot {
  price: number | null;
  priceDate: string | null;
  peRatio: number | null;
  pbRatio: number | null;
  fcfYield: number | null;
  periodEnd: string | null;
  periodType: "FY" | "Q";
}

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
   * the point of the journal is what you believed WITH THE NUMBERS YOU HAD. */
  snapshot: ValuationSnapshot | null;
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
    snapshot: raw.snapshot ?? null,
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

/** The multiples as they stand right now, to be frozen with a conclusion.
 *
 * Reads the already-computed valuation series rather than recomputing
 * anything: the snapshot must be exactly what the reader was looking at. The
 * price comes from the market_price input the engine recorded on the metric
 * itself, so a snapshot can never pair a figure with a price it was not
 * built from. */
export function buildSnapshot(
  valuation: Record<string, { metric: string; period_type: string; end: string; value: number; inputs: { metric: string; end: string; value: number }[] }[]> | null,
  periodType: "FY" | "Q",
): ValuationSnapshot {
  const latestOf = (key: string) => {
    const series = (valuation?.[key] ?? [])
      .filter((m) => m.period_type === periodType)
      .sort((a, b) => a.end.localeCompare(b.end));
    return series.length > 0 ? series[series.length - 1] : null;
  };

  const pe = latestOf("pe_ratio");
  const pb = latestOf("price_to_book");
  const fcf = latestOf("fcf_yield");
  const anchor = pe ?? pb ?? fcf;
  const price = anchor?.inputs.find((i) => i.metric === "market_price") ?? null;

  return {
    price: price?.value ?? null,
    priceDate: price?.end ?? null,
    peRatio: pe?.value ?? null,
    pbRatio: pb?.value ?? null,
    fcfYield: fcf?.value ?? null,
    periodEnd: anchor?.end ?? null,
    periodType,
  };
}
