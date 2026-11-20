import { Link, useParams } from "react-router-dom";
import { MODULES } from "../lib/modules";
import { ASSESSMENTS } from "../components/analysis/AssessmentPanel";
import { SnapshotCard } from "../components/analysis/SnapshotCard";
import { useAnalysisStore } from "../data/AnalysisStoreContext";
import { useCompanies } from "../data/CompaniesContext";
import {
  analysisById,
  completedCount,
  type Conclusion,
} from "../lib/analysisStore";
import { formatDate } from "../lib/format";
import { NotFoundScreen } from "./NotFoundScreen";

// Milestone 16.0 step 5: one saved analysis, exactly as it was written.
//
// READ-ONLY, deliberately. Revisiting a thesis must not be able to edit it,
// because the only thing that makes the journal worth keeping is that it
// records what you believed THEN. There is no control on this screen that
// writes to the record, and no path from here that touches its snapshot --
// re-judging a company starts a new analysis from the company's own page.

const ASSESSMENT_LABEL = new Map(ASSESSMENTS.map((a) => [a.value, a.label]));

const CONCLUSION_LABEL: Record<Conclusion, string> = {
  comprar: "Comprar",
  seguir: "Seguir",
  descartar: "Descartar",
};

const PROMPT_LABEL: {
  field: "convinced" | "doubts" | "wouldChange";
  label: string;
}[] = [
  { field: "convinced", label: "¿Qué te convenció?" },
  { field: "doubts", label: "¿Qué evidencia te generaba dudas?" },
  {
    field: "wouldChange",
    label: "¿Qué tendría que cambiar para modificar tu conclusión?",
  },
];

export function JournalEntryScreen() {
  const { id = "" } = useParams();
  const { analyses } = useAnalysisStore();
  const { companies } = useCompanies();

  const analysis = analysisById(analyses, decodeURIComponent(id));
  if (!analysis) {
    return (
      <NotFoundScreen detail="Este análisis no está guardado en este navegador." />
    );
  }

  const company = companies.find((c) => c.ticker === analysis.ticker) ?? null;
  const done = completedCount(analysis);
  const written = PROMPT_LABEL.filter((p) => analysis.thesis[p.field].trim());

  return (
    <section className="mx-auto max-w-3xl px-4 pt-10 pb-10 sm:px-6">
      <Link to="/diario" className="btn btn-quiet text-sm">
        ← Diario
      </Link>

      <p className="figure mt-4 text-sm font-semibold">{analysis.ticker}</p>
      <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">
        {company?.name ?? analysis.ticker}
      </h1>
      <p className="mt-1.5 text-xs text-slate-500">
        Análisis empezado el {formatDate(analysis.startedAt.slice(0, 10))}
        {analysis.concludedAt &&
          ` · conclusión registrada el ${formatDate(analysis.concludedAt.slice(0, 10))}`}
      </p>

      <div className="card mt-6 p-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-base font-semibold text-slate-900">
            Tu conclusión
          </h2>
          <span className="text-sm font-medium text-slate-900">
            {analysis.conclusion
              ? CONCLUSION_LABEL[analysis.conclusion]
              : "Sin conclusión"}
          </span>
        </div>
        {written.length > 0 ? (
          <dl className="mt-4 space-y-4">
            {written.map((prompt) => (
              <div key={prompt.field}>
                <dt className="text-sm font-medium text-slate-900">
                  {prompt.label}
                </dt>
                <dd className="mt-1 text-sm leading-6 whitespace-pre-wrap text-slate-600">
                  {analysis.thesis[prompt.field]}
                </dd>
              </div>
            ))}
          </dl>
        ) : (
          <p className="mt-3 text-sm text-slate-600">
            No escribiste el argumento en este análisis.
          </p>
        )}
      </div>

      <div className="card mt-4 p-5">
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
            const entry = analysis.modules[m.slug];
            const label = entry?.assessment
              ? ASSESSMENT_LABEL.get(entry.assessment)
              : null;
            return (
              <li
                key={m.slug}
                className="border-t border-slate-200 py-2.5 text-sm first:border-t-0 first:pt-0"
              >
                <div className="flex items-baseline justify-between gap-4">
                  <span className="text-slate-700">{m.label}</span>
                  <span
                    className={
                      label ? "font-medium text-slate-900" : "text-slate-500"
                    }
                  >
                    {label ?? "—"}
                  </span>
                </div>
                {entry?.notes.trim() && (
                  <p className="mt-1 text-xs leading-5 whitespace-pre-wrap text-slate-500">
                    {entry.notes}
                  </p>
                )}
              </li>
            );
          })}
        </ul>
      </div>

      <div className="mt-4">
        <SnapshotCard
          snapshot={analysis.snapshot}
          withheld={analysis.snapshotWithheld}
        />
      </div>

      <p className="mt-4 text-xs leading-5 text-slate-500">
        Este registro no se edita: es lo que pensabas y lo que sabías en ese
        momento. Para volver a juzgar a {company?.name ?? analysis.ticker},
        empezá un análisis nuevo desde{" "}
        <Link
          to={`/${analysis.ticker}`}
          className="font-medium text-slate-600 underline decoration-slate-300 underline-offset-2 hover:decoration-slate-500"
        >
          su página
        </Link>
        .
      </p>
    </section>
  );
}
