import { Link, useParams } from "react-router-dom";
import { MODULES } from "../lib/modules";
import { useCompanies } from "../data/CompaniesContext";
import { useAnalysisStore } from "../data/AnalysisStoreContext";
import { completedCount, previousAnalyses } from "../lib/analysisStore";
import { formatDate } from "../lib/format";

// Milestone 16.0: a company's front door.
//
// Step 5 makes it state-aware. "Empezar" and "continuar" are different
// invitations, and showing the first to somebody who is five dimensions deep
// reads as if the app forgot them.

const CONCLUSION_LABEL: Record<string, string> = {
  comprar: "Comprar",
  seguir: "Seguir",
  descartar: "Descartar",
};

function ActionCard({
  to,
  title,
  description,
  action,
  primary = false,
}: {
  to: string;
  title: string;
  description: string;
  action: string;
  primary?: boolean;
}) {
  return (
    <Link to={to} className="card card-interactive flex flex-col p-5">
      <span className="text-base font-semibold text-slate-900">{title}</span>
      <span className="mt-1.5 text-sm leading-6 text-slate-600">
        {description}
      </span>
      <span
        className={`btn mt-5 self-start ${primary ? "btn-primary" : "btn-secondary"}`}
        aria-hidden="true"
      >
        {action}
      </span>
    </Link>
  );
}

export function CompanyScreen() {
  const { ticker = "" } = useParams();
  const { companies } = useCompanies();
  const { current, analyses, startNewAnalysis } = useAnalysisStore();
  const company = companies.find((c) => c.ticker === ticker) ?? null;

  const analysis = current(ticker);
  const done = completedCount(analysis);
  const started = analysis !== null;
  const concluded = analysis?.conclusion ?? null;
  const history = previousAnalyses(analyses, ticker);

  // Continue where you stopped: the first dimension without an assessment.
  const nextModule =
    MODULES.find((m) => !analysis?.modules[m.slug]?.assessment) ?? MODULES[0];

  return (
    <section className="mx-auto max-w-5xl px-4 pt-10 pb-10 sm:px-6">
      <p className="figure text-sm font-semibold">{ticker}</p>
      <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">
        {company ? company.name : ticker}
      </h1>
      {company && (
        <p className="mt-1.5 text-xs text-slate-500">
          CIK <span className="figure text-slate-600">{company.cik}</span> ·
          datos de SEC EDGAR
        </p>
      )}

      <h2 className="eyebrow mt-10">Qué querés hacer</h2>
      <div className="mt-3 grid gap-4 sm:grid-cols-2">
        {started ? (
          <ActionCard
            to={`/${ticker}/analizar/${nextModule.slug}`}
            title="Continuar tu análisis"
            description={
              concluded
                ? `Ya registraste tu conclusión: ${CONCLUSION_LABEL[concluded]}. Podés seguir revisando las dimensiones o volver a tu tesis.`
                : `Llevás ${done} de ${MODULES.length} dimensiones evaluadas. Seguís en ${nextModule.label}.`
            }
            action={`Seguir en ${nextModule.label}`}
            primary
          />
        ) : (
          <ActionCard
            to={`/${ticker}/analizar/${MODULES[0].slug}`}
            title="Analizar la empresa"
            description={`Recorré ${MODULES.length} dimensiones con la evidencia de cada una, dejá tu evaluación y escribí tu tesis.`}
            action="Empezar análisis"
            primary
          />
        )}

        <ActionCard
          to={`/${ticker}/datos`}
          title="Datos completos"
          description="El tablero completo: métricas, tendencias, valuación y la trazabilidad de cada cifra hasta su balance."
          action="Ver datos"
        />
      </div>

      {started && (
        <div className="card mt-4 p-5">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <h2 className="text-base font-semibold text-slate-900">
              Tu análisis en curso
            </h2>
            <span className="text-xs text-slate-500">
              empezado el {formatDate(analysis.startedAt.slice(0, 10))}
            </span>
          </div>
          <p className="mt-1.5 text-sm leading-6 text-slate-600">
            <span className="figure">{done}</span> de{" "}
            <span className="figure">{MODULES.length}</span> dimensiones
            evaluadas
            {concluded
              ? ` · conclusión registrada: ${CONCLUSION_LABEL[concluded]}`
              : ""}
            .
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link to={`/${ticker}/tesis`} className="btn btn-secondary">
              Ver tu tesis
            </Link>
            {concluded && (
              // Only offered once a conclusion exists: a second analysis is
              // for re-judging a company later, not for abandoning one you
              // are in the middle of.
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => startNewAnalysis(ticker)}
              >
                Empezar un análisis nuevo
              </button>
            )}
          </div>
        </div>
      )}

      {history.length > 0 && (
        <div className="mt-8">
          <h2 className="eyebrow">Análisis anteriores</h2>
          <ul className="mt-3 space-y-2">
            {history.map((past) => (
              <li key={past.id}>
                <Link
                  to={`/diario/${encodeURIComponent(past.id)}`}
                  className="card card-interactive flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 p-4 text-sm"
                >
                  <span className="text-slate-700">
                    {past.conclusion
                      ? CONCLUSION_LABEL[past.conclusion]
                      : "Sin conclusión"}{" "}
                    · <span className="figure">{completedCount(past)}</span>/
                    {MODULES.length}
                  </span>
                  <span className="text-xs text-slate-500">
                    {formatDate(
                      (past.concludedAt ?? past.startedAt).slice(0, 10),
                    )}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
