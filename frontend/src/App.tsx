import { DealLensDataProvider, useDealLensData } from "./data/DealLensDataContext";
import { Header } from "./components/Header";
import { PeriodToggle } from "./components/PeriodToggle";
import { VerdictHero } from "./components/VerdictHero";
import { VerdictBasis } from "./components/VerdictBasis";
import { SignalColumns } from "./components/SignalColumns";
import { NeutralNotes } from "./components/NeutralNotes";
import { InsightDetails } from "./components/InsightDetails";
import { SynthesisSection } from "./components/SynthesisSection";
import { WhatChangedSection } from "./components/WhatChangedSection";
import { CrossMetricSection } from "./components/CrossMetricSection";
import { ValuationSection } from "./components/ValuationSection";
import { MetricsExplorer } from "./components/MetricsExplorer";
import { CompanyIndex } from "./components/CompanyIndex";
import { Footer } from "./components/Footer";

function Dashboard() {
  const { state, period, setView } = useDealLensData();

  if (state.status === "loading") {
    return (
      <div className="flex min-h-[60vh] items-center justify-center text-slate-400">
        Cargando datos de DealLens&hellip;
      </div>
    );
  }

  if (state.status === "error") {
    return (
      <div className="mx-auto max-w-5xl px-6 py-16 text-center">
        <p className="font-medium text-rose-600">No se pudieron cargar los datos de DealLens</p>
        <p className="mt-2 text-sm text-slate-500">{state.message}</p>
        <p className="mt-4 text-xs text-slate-400">
          Ejecutá <code className="rounded bg-slate-100 px-1 py-0.5 text-slate-500">python3 sync_data.py</code> desde la
          raíz del repositorio y recargá la página.
        </p>
      </div>
    );
  }

  const { takes, insights, calculated, valuationInsights, synthesis, read, crossContext, diff } = state.data;
  const take = takes[period];
  const periodInsights = insights.filter((i) => i.period_type === period);
  const periodValuationInsights = (valuationInsights ?? []).filter((i) => i.period_type === period);
  const periodSynthesis = synthesis?.[period] ?? null;
  const periodRead = read?.[period] ?? null;
  const periodCrossMetricInsights = crossContext?.[period] ?? [];
  const periodDiff = diff?.[period] ?? null;

  if (!take) {
    return (
      <div className="mx-auto max-w-5xl px-6 py-16 text-center text-slate-400">
        No hay datos disponibles para este período.
      </div>
    );
  }

  return (
    <>
      <div className="mx-auto flex max-w-5xl items-center justify-between px-6 pt-6">
        <button
          onClick={() => setView("index")}
          className="text-sm font-medium text-slate-400 transition-colors hover:text-slate-600"
        >
          &larr; Todas las empresas
        </button>
        <PeriodToggle />
      </div>
      <VerdictHero take={take} />
      <SynthesisSection synthesis={periodSynthesis} read={periodRead} />
      <WhatChangedSection diff={periodDiff} />
      <CrossMetricSection insights={periodCrossMetricInsights} />
      <SignalColumns bullCase={take.bull_case} bearCase={take.bear_case} />
      <ValuationSection insights={periodValuationInsights} />
      <NeutralNotes signals={take.neutral_notes} />
      <VerdictBasis basis={take.basis} />
      <InsightDetails insights={periodInsights} />
      <MetricsExplorer calculated={calculated} periodType={period} />
    </>
  );
}

function Router() {
  const { view } = useDealLensData();
  return view === "index" ? <CompanyIndex /> : <Dashboard />;
}

export default function App() {
  return (
    <DealLensDataProvider>
      <div className="min-h-screen bg-slate-50 text-slate-700 antialiased">
        <Header />
        <main className="pb-8">
          <Router />
        </main>
        <Footer />
      </div>
    </DealLensDataProvider>
  );
}
