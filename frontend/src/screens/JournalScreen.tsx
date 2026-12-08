import { Link } from "react-router-dom";
import { MODULES } from "../lib/modules";
import { completedCount, snapshotProvenanceSummary } from "../lib/analysisStore";
import { useAnalysisStore } from "../data/AnalysisStoreContext";
import { useCompanies } from "../data/CompaniesContext";
import {
  formatDate,
  formatRatioAsMultiple,
  formatRatioAsPercent,
} from "../lib/format";
import type { Conclusion } from "../lib/analysisStore";

// Milestone 16.0: the journal.
//
// Step 4 makes an entry worth opening: your conclusion, how far you got, and
// the multiples you froze when you decided. The multiples come from the
// stored snapshot -- NEVER recomputed here, or the journal would quietly
// rewrite history every time the engine regenerates.
//
// The conclusion is shown as the reader's own, with no colour that would
// rank the three against each other: "Comprar" is not a better answer than
// "Descartar", it is a different one.

const CONCLUSION_LABEL: Record<Conclusion, string> = {
  comprar: "Comprar",
  seguir: "Seguir",
  descartar: "Descartar",
};

export function JournalScreen() {
  const { analyses } = useAnalysisStore();
  const { companies } = useCompanies();

  const ordered = [...analyses].sort((a, b) =>
    b.updatedAt.localeCompare(a.updatedAt),
  );
  const nameOf = (ticker: string) =>
    companies.find((c) => c.ticker === ticker)?.name ?? ticker;

  return (
    <section className="mx-auto max-w-3xl px-4 pt-10 pb-10 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
        Diario
      </h1>
      <p className="mt-2 text-sm leading-6 text-slate-600">
        Tus análisis guardados, con la tesis que escribiste y el precio y los
        múltiplos de ese día.
      </p>

      {ordered.length === 0 ? (
        <div className="card mt-6 p-5">
          <p className="text-sm leading-6 text-slate-600">
            Todavía no hay análisis guardados. Empezá por una empresa y recorré
            sus dimensiones.
          </p>
          <Link to="/" className="btn btn-secondary mt-4">
            Ver empresas
          </Link>
        </div>
      ) : (
        <ul className="mt-6 space-y-3">
          {ordered.map((analysis) => {
            const done = completedCount(analysis);
            return (
              <li key={analysis.id}>
                <Link
                  to={
                    analysis.conclusion
                      ? // A concluded analysis opens as a RECORD, not as an
                        // editable thesis: revisiting must not be able to
                        // rewrite what you believed then.
                        `/diario/${encodeURIComponent(analysis.id)}`
                      : `/${analysis.ticker}/analizar/${MODULES[0].slug}`
                  }
                  className="card card-interactive block p-5"
                >
                  <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                    <span>
                      <span className="figure text-sm font-semibold">
                        {analysis.ticker}
                      </span>
                      <span className="ml-2 text-sm text-slate-600">
                        {nameOf(analysis.ticker)}
                      </span>
                    </span>
                    <span className="text-sm font-medium text-slate-900">
                      {analysis.conclusion
                        ? CONCLUSION_LABEL[analysis.conclusion]
                        : "Sin conclusión"}
                    </span>
                  </div>

                  <p className="mt-1 text-xs text-slate-500">
                    <span className="figure">{done}</span> de{" "}
                    <span className="figure">{MODULES.length}</span> dimensiones
                    evaluadas · última edición{" "}
                    {formatDate(analysis.updatedAt.slice(0, 10))}
                  </p>

                  {/* Milestone 16.1. A withheld snapshot is reported as a
                      refusal, never as absence: leaving the line out would
                      make it indistinguishable from an analysis that was
                      never concluded. */}
                  {analysis.snapshotWithheld && (
                    <p className="mt-2 border-t border-slate-200 pt-2 text-xs text-amber-700">
                      Múltiplos no congelados: no se pudo verificar la
                      procedencia de los datos publicados.
                    </p>
                  )}
                  {analysis.snapshot && (
                    <p className="mt-2 border-t border-slate-200 pt-2 text-xs text-slate-500">
                      Al decidir:{" "}
                      <span className="figure text-slate-600">
                        {[
                          analysis.snapshot.pe.value !== null &&
                            `P/E ${formatRatioAsMultiple(analysis.snapshot.pe.value)}`,
                          analysis.snapshot.pb.value !== null &&
                            `P/VL ${formatRatioAsMultiple(analysis.snapshot.pb.value)}`,
                          analysis.snapshot.fcfYield.value !== null &&
                            `FCF ${formatRatioAsPercent(analysis.snapshot.fcfYield.value)}`,
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </p>
                  )}
                  {/* Final-review fix S1. The frozen figures above are
                      qualified here as they are on the entry itself; a
                      marker, not the full copy, because the entry it links
                      to (SnapshotCard) says which figure and why. */}
                  {analysis.snapshot &&
                    (() => {
                      const p = snapshotProvenanceSummary(analysis.snapshot);
                      return (
                        <>
                          {p.flagged && (
                            <p
                              className="mt-0.5 text-[11px] text-amber-700"
                              data-testid="journal-provenance-flagged"
                            >
                              Con limitación de procedencia informada
                            </p>
                          )}
                          {p.unassessed && (
                            <p
                              className="mt-0.5 text-[11px] text-slate-500"
                              data-testid="journal-provenance-unassessed"
                            >
                              Procedencia no evaluada al congelar
                            </p>
                          )}
                        </>
                      );
                    })()}
                </Link>
              </li>
            );
          })}
        </ul>
      )}

      <p className="mt-6 text-xs leading-5 text-slate-500">
        Los análisis se guardan en este navegador. Todavía no hay cuentas, así
        que no viajan a otro dispositivo ni sobreviven si borrás los datos del
        sitio.
      </p>
    </section>
  );
}
