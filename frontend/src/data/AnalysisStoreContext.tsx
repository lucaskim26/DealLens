import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import type { Assessment } from "../components/analysis/AssessmentPanel";
import type { ModuleSlug } from "../lib/modules";
import {
  activeAnalysis,
  newAnalysis,
  readStore,
  saveAll,
  storageAvailable,
  type Conclusion,
  type StoredAnalysis,
  type ThesisField,
  type UnreadableReason,
  type ConclusionOutcome,
} from "../lib/analysisStore";
import { PendingWrites } from "../lib/pendingWrites";

// Milestone 16.0 step 3: one in-memory copy of the saved analyses, written
// through to localStorage.
//
// THERE IS NO SAVE BUTTON, on purpose. A button makes the reader responsible
// for not losing their own work, and the first time it is missed the product
// has taught them not to trust it. Choosing an assessment writes
// immediately; notes are debounced, because a keystroke is not a decision
// and serialising the whole list on every character is wasteful.
//
// An analysis is created LAZILY -- on the first assessment or note, never on
// a visit. Otherwise the journal fills with empty records for every company
// somebody merely looked at.
//
// WRITES ARE REFUSED WHILE EXISTING DATA IS UNREADABLE (fix F1). If the
// stored blob cannot be parsed, somebody's analyses are probably still
// inside it: carrying on as though the store were empty would overwrite them
// on the very next click. Refusing to write keeps the original bytes intact
// for a manual rescue, and the banner says so rather than pretending the
// work is saved.
//
// `store.current` is the authoritative array, not React state (fix F2). The
// pending-note flush has to run while the app is being torn down, when a
// state updater is no longer guaranteed to execute -- so every write applies
// to the ref, persists, and then tells React. The ref is the source of
// truth; `analyses` is its rendering shadow.

const NOTES_DEBOUNCE_MS = 400;

interface AnalysisStoreValue {
  analyses: StoredAnalysis[];
  /** The open analysis for a company, or null if none has been started. */
  current: (ticker: string) => StoredAnalysis | null;
  setAssessment: (
    ticker: string,
    module: ModuleSlug,
    assessment: Assessment,
  ) => void;
  setNotes: (ticker: string, module: ModuleSlug, notes: string) => void;
  /** Records the reader's own conclusion.
   *
   * Milestone 16.1, decision D1. The multiples are frozen only when the
   * published artifacts' provenance was verified. When it was not, the
   * conclusion is still recorded -- research is not blocked by a
   * publication problem -- and the refusal is recorded with it, so the
   * entry can never be read later as though the numbers had been checked. */
  setConclusion: (
    ticker: string,
    conclusion: Conclusion,
    outcome: ConclusionOutcome,
  ) => void;
  setThesis: (ticker: string, field: ThesisField, value: string) => void;
  /** Deliberately opens a SECOND analysis of a company already judged. Only
   * ever called from an explicit action -- never as a side effect of
   * navigating back into a dimension. */
  startNewAnalysis: (ticker: string) => void;
  /** False when this browser refuses to persist: the UI must say so rather
   * than let somebody write a thesis into nothing. */
  persistent: boolean;
  /** Set when saved analyses exist but cannot be read. Writes are blocked
   * while this is non-null, so the unreadable bytes survive untouched. */
  unreadable: { reason: UnreadableReason; detail: string } | null;
}

const AnalysisStoreContext = createContext<AnalysisStoreValue | null>(null);

export function AnalysisStoreProvider({ children }: { children: ReactNode }) {
  const [initial] = useState(() => readStore());

  const [analyses, setAnalyses] = useState<StoredAnalysis[]>(() =>
    initial.status === "unreadable" ? [] : initial.analyses,
  );
  const [unreadable, setUnreadable] = useState(() =>
    initial.status === "unreadable"
      ? { reason: initial.reason, detail: initial.detail }
      : null,
  );
  const [persistent, setPersistent] = useState<boolean>(() =>
    storageAvailable(),
  );

  const store = useRef<StoredAnalysis[]>(analyses);
  const blocked = useRef(unreadable !== null);
  const pending = useRef(new PendingWrites(NOTES_DEBOUNCE_MS));

  /** Apply `change` to this company's open analysis, creating it if needed.
   *
   * Refuses while the stored data is unreadable: see the header note. */
  const edit = useCallback(
    (ticker: string, change: (analysis: StoredAnalysis) => StoredAnalysis) => {
      if (blocked.current) return;

      const previous = store.current;
      const existing = activeAnalysis(previous, ticker);
      const base = existing ?? newAnalysis(ticker);
      const updated = { ...change(base), updatedAt: new Date().toISOString() };
      const next = existing
        ? previous.map((a) => (a.id === existing.id ? updated : a))
        : [...previous, updated];

      store.current = next;
      // A failed write is reported, not swallowed: the session keeps working
      // from memory and the banner tells the reader why it will not survive
      // a reload.
      const saved = saveAll(next);
      setAnalyses(next);
      setPersistent(saved);
    },
    [],
  );

  // Another tab editing the same analyses must not be silently overwritten
  // by this one's stale copy -- but an unreadable store stays unreadable
  // rather than being quietly replaced with an empty one.
  useEffect(() => {
    const onStorage = () => {
      const next = readStore();
      if (next.status === "unreadable") {
        blocked.current = true;
        setUnreadable({ reason: next.reason, detail: next.detail });
        return;
      }
      blocked.current = false;
      store.current = next.analyses;
      setUnreadable(null);
      setAnalyses(next.analyses);
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  // Fix F2: a note typed inside the debounce window and then abandoned --
  // tab closed, page reloaded, app unmounted -- used to be DISCARDED, while
  // the comment here claimed it was flushed. Now every waiting edit RUNS.
  //
  // Route changes never reach this cleanup (the provider sits above the
  // router and does not unmount), so what this closes is the window React
  // cannot see: the page going away. `pagehide` is the event that still
  // fires on mobile Safari, where `beforeunload` does not. The flush writes
  // through `edit`, which goes to the ref and to storage without needing a
  // render -- which is why it works during teardown.
  useEffect(() => {
    const writes = pending.current;
    const flush = () => writes.flush();
    window.addEventListener("pagehide", flush);
    return () => {
      window.removeEventListener("pagehide", flush);
      flush();
    };
  }, []);

  const setAssessment = useCallback(
    (ticker: string, module: ModuleSlug, assessment: Assessment) => {
      edit(ticker, (analysis) => ({
        ...analysis,
        modules: {
          ...analysis.modules,
          [module]: {
            assessment,
            notes: analysis.modules[module]?.notes ?? "",
            updatedAt: new Date().toISOString(),
          },
        },
      }));
    },
    [edit],
  );

  const setNotes = useCallback(
    (ticker: string, module: ModuleSlug, notes: string) => {
      pending.current.schedule(`${ticker}:${module}`, () =>
        edit(ticker, (analysis) => ({
          ...analysis,
          modules: {
            ...analysis.modules,
            [module]: {
              assessment: analysis.modules[module]?.assessment ?? null,
              notes,
              updatedAt: new Date().toISOString(),
            },
          },
        })),
      );
    },
    [edit],
  );

  const setThesis = useCallback(
    (ticker: string, field: ThesisField, value: string) => {
      pending.current.schedule(`${ticker}:thesis:${field}`, () =>
        edit(ticker, (analysis) => ({
          ...analysis,
          thesis: { ...analysis.thesis, [field]: value },
        })),
      );
    },
    [edit],
  );

  const setConclusion = useCallback(
    (ticker: string, conclusion: Conclusion, outcome: ConclusionOutcome) => {
      edit(ticker, (analysis) => ({
        ...analysis,
        conclusion,
        // The snapshot belongs to the MOMENT OF THE FIRST conclusion and is
        // never refreshed: changing your mind in March must not silently
        // restate what the multiples were in October. The same holds for a
        // refusal -- re-concluding later does not retro-fill numbers that
        // were never verified.
        snapshot:
          analysis.snapshot ?? ("snapshot" in outcome ? outcome.snapshot : null),
        snapshotWithheld:
          analysis.snapshot !== null
            ? analysis.snapshotWithheld
            : (analysis.snapshotWithheld ??
              ("withheld" in outcome ? outcome.withheld : null)),
        concludedAt: analysis.concludedAt ?? new Date().toISOString(),
        completedAt: analysis.completedAt ?? new Date().toISOString(),
      }));
    },
    [edit],
  );

  const startNewAnalysis = useCallback((ticker: string) => {
    if (blocked.current) return;
    const next = [...store.current, newAnalysis(ticker)];
    store.current = next;
    const saved = saveAll(next);
    setAnalyses(next);
    setPersistent(saved);
  }, []);

  const value = useMemo<AnalysisStoreValue>(
    () => ({
      analyses,
      current: (ticker: string) => activeAnalysis(analyses, ticker),
      setAssessment,
      setNotes,
      setConclusion,
      setThesis,
      startNewAnalysis,
      persistent,
      unreadable,
    }),
    [
      analyses,
      setAssessment,
      setNotes,
      setConclusion,
      setThesis,
      startNewAnalysis,
      persistent,
      unreadable,
    ],
  );

  return (
    <AnalysisStoreContext.Provider value={value}>
      {children}
    </AnalysisStoreContext.Provider>
  );
}

export function useAnalysisStore(): AnalysisStoreValue {
  const ctx = useContext(AnalysisStoreContext);
  if (!ctx)
    throw new Error(
      "useAnalysisStore must be used within an AnalysisStoreProvider",
    );
  return ctx;
}
