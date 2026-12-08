import { Link, Navigate, useParams } from "react-router-dom";
import { MODULES, findModule, moduleIndex } from "../lib/modules";
import { useDealLensData } from "../data/DealLensDataContext";
import { useAnalysisStore } from "../data/AnalysisStoreContext";
import {
  completedCount,
  moduleStatus,
  type ModuleStatus,
} from "../lib/analysisStore";
import { AnalysisModuleView } from "../components/analysis/AnalysisModule";
import { PanelSkeleton } from "../components/Skeleton";

// Milestone 16.0: the analysis workspace -- navigation and frame only.
//
// Every module renders the same three-part shape, which is the product's
// argument expressed as a layout:
//
//     Evidencia        what the filings say, with its gaps visible
//     Interpretación   what that means, stated deterministically
//     Tu evaluación    your call -- never pre-filled, never suggested
//
// Step 1 built the frame; step 2 filled it with the real template
// (components/analysis/AnalysisModule.tsx), driven by configuration so all
// seven dimensions share one implementation. M16.1-M16.5 deepen individual
// dimensions by extending that configuration, not by adding screens.

// Three states, drawn rather than written, with the word kept for screen
// readers. A ring is empty, a half-filled ring is started, a check is
// answered -- and "answered" means the reader recorded an assessment, never
// that they visited the screen.
const STATUS_LABEL: Record<ModuleStatus, string> = {
  vacio: "sin evaluar",
  en_progreso: "en progreso",
  completado: "evaluada",
};

function StatusMark({
  status,
  active,
}: {
  status: ModuleStatus;
  active: boolean;
}) {
  const stroke = active ? "currentColor" : "var(--color-slate-400)";
  if (status === "completado") {
    return (
      <svg viewBox="0 0 16 16" className="h-4 w-4 shrink-0" aria-hidden="true">
        <circle
          cx="8"
          cy="8"
          r="7"
          fill={active ? "currentColor" : "var(--color-emerald-500)"}
        />
        <path
          d="M4.8 8.2l2.1 2.1 4.3-4.3"
          fill="none"
          stroke={active ? "var(--color-slate-900)" : "#fff"}
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 16 16" className="h-4 w-4 shrink-0" aria-hidden="true">
      <circle
        cx="8"
        cy="8"
        r="6.4"
        fill="none"
        stroke={stroke}
        strokeWidth="1.6"
      />
      {status === "en_progreso" && (
        <path d="M8 1.6a6.4 6.4 0 0 1 0 12.8z" fill={stroke} />
      )}
    </svg>
  );
}

function StepRail({
  ticker,
  current,
  statusOf,
}: {
  ticker: string;
  current: string;
  statusOf: (slug: (typeof MODULES)[number]["slug"]) => ModuleStatus;
}) {
  return (
    <nav
      aria-label="Dimensiones del análisis"
      className="min-w-0 lg:sticky lg:top-20"
    >
      {/* Phones get a horizontal strip, desktops the column. Same markup,
          same statuses: on a 375px screen the stacked list pushed the
          dimension's own evidence an entire screen below the fold. The strip
          scrolls inside itself, so the PAGE never scrolls sideways. */}
      <ol className="-mx-4 flex snap-x gap-1 overflow-x-auto px-4 pb-1 lg:mx-0 lg:block lg:space-y-1 lg:overflow-visible lg:px-0">
        {MODULES.map((m) => {
          const active = m.slug === current;
          const status = statusOf(m.slug);
          return (
            <li key={m.slug}>
              <Link
                to={`/${ticker}/analizar/${m.slug}`}
                aria-current={active ? "step" : undefined}
                className={`flex shrink-0 snap-start items-center gap-2 rounded-control border px-3 py-2 text-sm whitespace-nowrap transition-colors lg:w-full lg:gap-2.5 lg:border-0 ${
                  active
                    ? "border-slate-900 bg-slate-900 font-medium text-white"
                    : "border-slate-200 bg-white text-slate-600 hover:border-slate-400 lg:bg-transparent lg:hover:bg-slate-100 lg:hover:text-slate-900"
                }`}
              >
                <StatusMark status={status} active={active} />
                {m.label}
                <span className="sr-only"> — {STATUS_LABEL[status]}</span>
              </Link>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

export function AnalysisScreen() {
  const { ticker = "", paso } = useParams();
  const { state, period } = useDealLensData();
  const store = useAnalysisStore();
  const module = findModule(paso);

  // An unknown step is a typo in a URL, not an error worth a screen: send it
  // to the first module.
  if (!module)
    return <Navigate to={`/${ticker}/analizar/${MODULES[0].slug}`} replace />;

  const analysis = store.current(ticker);
  const done = completedCount(analysis);
  const index = moduleIndex(module.slug);
  const previous = index > 0 ? MODULES[index - 1] : null;
  const next = index < MODULES.length - 1 ? MODULES[index + 1] : null;

  return (
    <div className="mx-auto max-w-5xl px-4 pt-6 pb-10 sm:px-6">
      <div className="flex items-center justify-between gap-4">
        <Link to={`/${ticker}`} className="btn btn-quiet text-sm">
          ← {ticker}
        </Link>
        <p className="text-xs text-slate-500">
          Paso <span className="figure">{index + 1}</span> de{" "}
          <span className="figure">{MODULES.length}</span> ·{" "}
          <span className="figure">{done}</span>{" "}
          {done === 1 ? "evaluada" : "evaluadas"}
        </p>
      </div>

      {/* Step 3: the bar measures ANSWERED dimensions, not the step you are
          standing on. Position is already in the line above it, and a bar
          that fills just by paging through would be claiming work nobody
          did. */}
      <div className="mt-3 h-1 w-full rounded-full bg-slate-200">
        <div
          className="h-1 rounded-full bg-slate-900 transition-[width] duration-200"
          style={{ width: `${(done / MODULES.length) * 100}%` }}
          role="progressbar"
          aria-valuenow={done}
          aria-valuemin={0}
          aria-valuemax={MODULES.length}
          aria-label="Dimensiones evaluadas"
        />
      </div>

      <div className="mt-8 grid min-w-0 gap-8 lg:grid-cols-[13rem_1fr]">
        <StepRail
          ticker={ticker}
          current={module.slug}
          statusOf={(slug) => moduleStatus(analysis?.modules[slug])}
        />

        <div className="min-w-0">
          {state.status === "loading" ? (
            <div className="space-y-4">
              <PanelSkeleton />
              <PanelSkeleton />
            </div>
          ) : state.status === "error" ? (
            <div className="card p-5">
              <p className="font-medium text-rose-600">
                No se pudieron cargar los datos
              </p>
              <p className="mt-2 text-sm leading-6 text-slate-600">
                {state.message}
              </p>
            </div>
          ) : (
            <AnalysisModuleView
              ticker={ticker}
              module={module}
              calculated={state.data.calculated}
              valuation={state.data.valuation}
              insights={state.data.insights}
              valuationInsights={state.data.valuationInsights ?? []}
              periodType={period}
              periodEnd={state.data.takes[period]?.end ?? null}
            />
          )}

          <div className="mt-8 flex items-center justify-between gap-3">
            {previous ? (
              <Link
                to={`/${ticker}/analizar/${previous.slug}`}
                className="btn btn-secondary"
              >
                ← {previous.label}
              </Link>
            ) : (
              <span />
            )}
            {next ? (
              <Link
                to={`/${ticker}/analizar/${next.slug}`}
                className="btn btn-primary"
              >
                {next.label} →
              </Link>
            ) : (
              <Link to={`/${ticker}/tesis`} className="btn btn-primary">
                Escribir tu tesis →
              </Link>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
