import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { MODULES } from "../lib/modules";
import { ASSESSMENTS } from "../components/analysis/AssessmentPanel";
import { useAnalysisStore } from "../data/AnalysisStoreContext";
import { useDealLensData } from "../data/DealLensDataContext";
import {
  buildSnapshot,
  completedCount,
  type Conclusion,
  type ThesisField,
} from "../lib/analysisStore";
import { SnapshotCard } from "../components/analysis/SnapshotCard";
import { withheldReasonFor } from "../lib/provenance";
import { formatDate } from "../lib/format";

// Milestone 16.0 step 4: where an analysis ends -- in YOUR conclusion.
//
// Nothing on this screen is suggested, ranked or pre-selected. DealLens has
// spent seven dimensions showing what the filings support; the one thing it
// must not do at the end is answer the question itself. That is why the
// conclusion is dated and attributed in plain words ("registrada por vos el
// ..."): six months later it has to be unmistakable that the call was the
// reader's.

const ASSESSMENT_LABEL = new Map(ASSESSMENTS.map((a) => [a.value, a.label]));

const CONCLUSIONS: { value: Conclusion; label: string; help: string }[] = [
  {
    value: "comprar",
    label: "Comprar",
    help: "La evidencia sostiene tomar una posición.",
  },
  {
    value: "seguir",
    label: "Seguir",
    help: "Vale la pena mirarla, todavía no comprarla.",
  },
  { value: "descartar", label: "Descartar", help: "No sigue en tu lista." },
];

const PROMPTS: { field: ThesisField; label: string; placeholder: string }[] = [
  {
    field: "convinced",
    label: "¿Qué te convenció?",
    placeholder: "La evidencia que más pesó en tu conclusión.",
  },
  {
    field: "doubts",
    label: "¿Qué evidencia te genera dudas?",
    placeholder: "Lo que no termina de cerrar, o lo que no pudiste verificar.",
  },
  {
    field: "wouldChange",
    label: "¿Qué tendría que cambiar para modificar tu conclusión?",
    placeholder: "El dato concreto que te haría cambiar de opinión.",
  },
];

export function ThesisScreen() {
  const { ticker = "" } = useParams();
  const store = useAnalysisStore();
  const { state, period, provenance } = useDealLensData();
  const analysis = store.current(ticker);
  const done = completedCount(analysis);
  const last = MODULES[MODULES.length - 1];

  // Typing stays local and is written through on a debounce, so the cursor
  // never jumps while the store round-trips.
  const [draft, setDraft] = useState(
    analysis?.thesis ?? { convinced: "", doubts: "", wouldChange: "" },
  );
  useEffect(() => {
    if (analysis?.thesis) setDraft(analysis.thesis);
    // Only when switching to another company's analysis -- not on every
    // keystroke's write-back, which would fight the input.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [analysis?.id]);

  const valuation = state.status === "ready" ? state.data.valuation : null;

  // Milestone 16.1, decision D1. The conclusion is ALWAYS recorded. The
  // multiples are frozen only when the published artifacts' provenance was
  // verified; otherwise the refusal is recorded in their place, so this
  // entry can never be read later as though the numbers had been checked.
  //
  // Nothing else on this screen is gated. Writing and saving a thesis is
  // the reader's work and does not depend on whether a publication record
  // was stamped.
  const recordConclusion = (conclusion: Conclusion) => {
    // `mayFreezeSnapshot` is true for exactly one status, but narrowing on
    // the status itself is what lets withheldReasonFor stay total -- it has
    // no "ok" case to invent a reason for.
    if (provenance.status === "ok") {
      store.setConclusion(ticker, conclusion, {
        snapshot: buildSnapshot(valuation, period),
      });
      return;
    }
    store.setConclusion(ticker, conclusion, {
      withheld: {
        reason: withheldReasonFor(provenance.status),
        at: new Date().toISOString(),
        engineCommit: provenance.publishedCommit,
      },
    });
  };

  const writeThesis = (field: ThesisField, value: string) => {
    setDraft((previous) => ({ ...previous, [field]: value }));
    store.setThesis(ticker, field, value);
  };

  return (
    <section className="mx-auto max-w-3xl px-4 pt-10 pb-10 sm:px-6">
      <Link
        to={`/${ticker}/analizar/${last.slug}`}
        className="btn btn-quiet text-sm"
      >
        ← {last.label}
      </Link>
      <h1 className="mt-4 text-2xl font-semibold tracking-tight text-slate-900">
        Tu tesis
      </h1>
      <p className="mt-2 text-sm leading-6 text-slate-600">
        Lo que encontraste en cada dimensión, tu conclusión y los múltiplos del
        día en que la escribiste, para que puedas volver dentro de seis meses y
        ver qué cambió.
      </p>

      {/* 1. What you found ------------------------------------------------ */}
      <div className="card mt-6 p-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-base font-semibold text-slate-900">
            Lo que encontraste
          </h2>
          <span className="text-xs text-slate-500">
            <span className="figure">{done}</span> de{" "}
            <span className="figure">{MODULES.length}</span> dimensiones
            evaluadas
          </span>
        </div>

        <ul className="mt-4">
          {MODULES.map((m) => {
            const entry = analysis?.modules[m.slug];
            const label = entry?.assessment
              ? ASSESSMENT_LABEL.get(entry.assessment)
              : null;
            return (
              <li
                key={m.slug}
                className="flex items-baseline justify-between gap-4 border-t border-slate-200 py-2.5 text-sm first:border-t-0 first:pt-0"
              >
                <Link
                  to={`/${ticker}/analizar/${m.slug}`}
                  className="text-slate-700 underline decoration-slate-300 underline-offset-2 hover:decoration-slate-500"
                >
                  {m.label}
                </Link>
                <span
                  className={
                    label ? "font-medium text-slate-900" : "text-slate-500"
                  }
                >
                  {label ?? "—"}
                </span>
              </li>
            );
          })}
        </ul>
      </div>

      {/* 2. Your conclusion ----------------------------------------------- */}
      <div className="card mt-4 p-5">
        <h2 className="text-base font-semibold text-slate-900">
          Tu conclusión
        </h2>
        <p className="mt-1.5 text-sm leading-6 text-slate-600">
          La decisión es tuya. DealLens no sugiere ninguna de estas tres.
        </p>

        <div className="mt-4 grid gap-2 sm:grid-cols-3">
          {CONCLUSIONS.map((option) => {
            const selected = analysis?.conclusion === option.value;
            return (
              <button
                key={option.value}
                type="button"
                onClick={() => recordConclusion(option.value)}
                aria-pressed={selected}
                className={`rounded-control border p-3 text-left transition-colors ${
                  selected
                    ? "border-slate-900 bg-slate-900 text-white"
                    : "border-slate-200 bg-white hover:border-slate-400"
                }`}
              >
                <span className="block text-sm font-medium">
                  {option.label}
                </span>
                <span
                  className={`mt-0.5 block text-xs leading-5 ${
                    selected ? "text-slate-300" : "text-slate-500"
                  }`}
                >
                  {option.help}
                </span>
              </button>
            );
          })}
        </div>

        {analysis?.conclusion && analysis.concludedAt && (
          <p className="mt-3 text-xs text-slate-500">
            Esta conclusión fue registrada por vos el{" "}
            {formatDate(analysis.concludedAt.slice(0, 10))}.
          </p>
        )}
      </div>

      {/* 3. The argument -------------------------------------------------- */}
      <div className="card mt-4 p-5">
        <h2 className="text-base font-semibold text-slate-900">Tu argumento</h2>
        <p className="mt-1.5 text-sm leading-6 text-slate-600">
          Tres preguntas. La tercera es la que más vale dentro de seis meses.
        </p>

        <div className="mt-4 space-y-4">
          {PROMPTS.map((prompt) => (
            <div key={prompt.field}>
              <label
                htmlFor={`tesis-${prompt.field}`}
                className="text-sm font-medium text-slate-900"
              >
                {prompt.label}
              </label>
              <textarea
                id={`tesis-${prompt.field}`}
                value={draft[prompt.field]}
                onChange={(e) => writeThesis(prompt.field, e.target.value)}
                rows={3}
                placeholder={prompt.placeholder}
                className="field mt-1.5 resize-y"
              />
            </div>
          ))}
        </div>
      </div>

      {/* 4. The frozen numbers -------------------------------------------- */}
      <div className="mt-4">
        <SnapshotCard
          snapshot={analysis?.snapshot ?? null}
          withheld={analysis?.snapshotWithheld ?? null}
        />
      </div>

      <p className="mt-4 text-xs leading-5 text-slate-500">
        Todo esto se guarda solo, en este navegador, y queda listado en el{" "}
        <Link
          to="/diario"
          className="font-medium text-slate-600 underline decoration-slate-300 underline-offset-2 hover:decoration-slate-500"
        >
          Diario
        </Link>
        .
      </p>
    </section>
  );
}
