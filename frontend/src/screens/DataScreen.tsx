import { Link, useParams } from "react-router-dom";
import { useDealLensData } from "../data/DealLensDataContext";
import { PeriodToggle } from "../components/PeriodToggle";
import { VerdictHero } from "../components/VerdictHero";
import { VerdictBasis } from "../components/VerdictBasis";
import { SignalColumns } from "../components/SignalColumns";
import { NeutralNotes } from "../components/NeutralNotes";
import { InsightDetails } from "../components/InsightDetails";
import { SynthesisSection } from "../components/SynthesisSection";
import { WhatChangedSection } from "../components/WhatChangedSection";
import { CrossMetricSection } from "../components/CrossMetricSection";
import { ValuationSection } from "../components/ValuationSection";
import { MetricsExplorer } from "../components/MetricsExplorer";
import { PanelSkeleton } from "../components/Skeleton";

// Milestone 16.0: the dashboard that WAS the whole app, kept intact at
// /:ticker/datos as "Datos completos".
//
// It is not legacy and it is not scaffolding. It is the only view that shows
// everything the engine produces, and the analysis modules will borrow their
// evidence blocks from it as M16.1-M16.5 land. Deleting it to make room for
// the wizard would have thrown away fifteen milestones of working UI on the
// first day of the pivot.

export function DataScreen() {
  const { ticker = "" } = useParams();
  const { state, period } = useDealLensData();

  const header = (
    <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 pt-6 sm:px-6">
      <Link to={`/${ticker}`} className="btn btn-quiet text-sm">
        ← {ticker}
      </Link>
      {state.status === "ready" && <PeriodToggle />}
    </div>
  );

  if (state.status === "loading") {
    return (
      <>
        {header}
        <div className="mx-auto max-w-5xl space-y-4 px-4 pt-8 sm:px-6">
          <PanelSkeleton />
          <PanelSkeleton />
        </div>
      </>
    );
  }

  if (state.status === "error") {
    return (
      <>
        {header}
        <div className="mx-auto max-w-3xl px-4 py-16 text-center sm:px-6">
          <p className="font-medium text-rose-600">
            No se pudieron cargar los datos de DealLens
          </p>
          <p className="mt-2 text-sm text-slate-600">{state.message}</p>
          <p className="mt-4 text-xs text-slate-500">
            Ejecutá{" "}
            <code className="rounded bg-slate-100 px-1 py-0.5 font-mono text-slate-700">
              python3 sync_data.py
            </code>{" "}
            desde la raíz del repositorio y recargá la página.
          </p>
        </div>
      </>
    );
  }

  const {
    takes,
    insights,
    calculated,
    valuation,
    valuationInsights,
    synthesis,
    read,
    crossContext,
    diff,
  } = state.data;
  const take = takes[period];

  if (!take) {
    return (
      <>
        {header}
        <p className="mx-auto max-w-3xl px-4 py-16 text-center text-sm text-slate-600 sm:px-6">
          No hay datos disponibles para este período.
        </p>
      </>
    );
  }

  return (
    <>
      {header}
      <VerdictHero take={take} />
      <SynthesisSection
        synthesis={synthesis?.[period] ?? null}
        read={read?.[period] ?? null}
        valuation={valuation}
        periodType={period}
      />
      <WhatChangedSection diff={diff?.[period] ?? null} />
      <CrossMetricSection insights={crossContext?.[period] ?? []} />
      <SignalColumns bullCase={take.bull_case} bearCase={take.bear_case} />
      <ValuationSection
        insights={(valuationInsights ?? []).filter(
          (i) => i.period_type === period,
        )}
        valuation={valuation}
      />
      <NeutralNotes signals={take.neutral_notes} />
      <VerdictBasis basis={take.basis} />
      <InsightDetails
        insights={insights.filter((i) => i.period_type === period)}
      />
      <MetricsExplorer calculated={calculated} periodType={period} />
    </>
  );
}
