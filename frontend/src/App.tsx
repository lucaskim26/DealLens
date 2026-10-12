import { lazy, Suspense } from "react";
import {
  Navigate,
  Outlet,
  Route,
  Routes,
  useLocation,
  useParams,
} from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { CompaniesProvider, useCompanies } from "./data/CompaniesContext";
import { AnalysisStoreProvider } from "./data/AnalysisStoreContext";
import { DealLensDataProvider } from "./data/DealLensDataContext";
import { MODULES } from "./lib/modules";
import { AnalysisScreen } from "./screens/AnalysisScreen";
import { CompanyScreen } from "./screens/CompanyScreen";
import { HomeScreen } from "./screens/HomeScreen";
import { JournalScreen } from "./screens/JournalScreen";
import { JournalEntryScreen } from "./screens/JournalEntryScreen";
import { NotFoundScreen } from "./screens/NotFoundScreen";
import { ThesisScreen } from "./screens/ThesisScreen";
import { PanelSkeleton } from "./components/Skeleton";

// Milestone 16.0 step 5: the full dashboard is the only screen that needs
// the charting library's full surface, and it is the screen people visit
// least. Loading it on demand keeps Recharts out of the bundle the wizard
// and the journal pay for.
const DataScreen = lazy(() =>
  import("./screens/DataScreen").then((m) => ({ default: m.DataScreen })),
);

// Milestone 16.0: real URLs.
//
// Navigation used to be component state, which M10 chose deliberately
// ("nothing here needs to be linkable yet"). The pivot changes that: an
// analysis you return to in six months, and a journal entry that points at
// one, both need an address. Hence react-router.
//
//     /                       the covered universe, searchable
//     /diario                 saved analyses
//     /:ticker                the company's front door
//     /:ticker/analizar/:paso one dimension of the analysis
//     /:ticker/tesis          your conclusion
//     /:ticker/datos          the full dashboard (the pre-pivot app)
//
// Deep links only survive a page refresh because vercel.json rewrites
// unknown paths to index.html. Without that rule /AAPL/datos would 404 on
// reload -- the kind of half-working link that makes an app feel unfinished.

/** Loads one company's artifacts for every screen nested under /:ticker, so
 * they are already in flight while you read the front door. */
function CompanyLayout() {
  const { ticker = "" } = useParams();
  const { companies, loading } = useCompanies();
  const location = useLocation();

  // Tickers are uppercase everywhere in the data, so /aapl becomes /AAPL
  // rather than a 404 a visitor cannot diagnose. The rest of the path is
  // carried along: /aapl/analizar/fase must land on that step, not drop the
  // reader back on the overview.
  if (ticker !== ticker.toUpperCase()) {
    const rest = location.pathname.split("/").slice(2).join("/");
    return (
      <Navigate
        to={`/${ticker.toUpperCase()}${rest ? `/${rest}` : ""}`}
        replace
      />
    );
  }

  // Only judge an unknown ticker once the list has actually arrived.
  if (
    !loading &&
    companies.length > 0 &&
    !companies.some((c) => c.ticker === ticker)
  ) {
    return (
      <NotFoundScreen
        detail={`DealLens todavía no cubre «${ticker}». Hay ${companies.length} empresas disponibles.`}
      />
    );
  }

  return (
    <DealLensDataProvider ticker={ticker}>
      <Outlet />
    </DealLensDataProvider>
  );
}

export default function App() {
  return (
    <CompaniesProvider>
      <AnalysisStoreProvider>
        <Routes>
          <Route element={<AppShell />}>
            <Route index element={<HomeScreen />} />
            <Route path="diario" element={<JournalScreen />} />
            <Route path="diario/:id" element={<JournalEntryScreen />} />
            <Route path=":ticker" element={<CompanyLayout />}>
              <Route index element={<CompanyScreen />} />
              <Route
                path="datos"
                element={
                  <Suspense
                    fallback={
                      <div className="mx-auto max-w-5xl space-y-4 px-4 pt-8 sm:px-6">
                        <PanelSkeleton />
                        <PanelSkeleton />
                      </div>
                    }
                  >
                    <DataScreen />
                  </Suspense>
                }
              />
              <Route
                path="analizar"
                element={<Navigate to={MODULES[0].slug} replace />}
              />
              <Route path="analizar/:paso" element={<AnalysisScreen />} />
              <Route path="tesis" element={<ThesisScreen />} />
            </Route>
            <Route path="*" element={<NotFoundScreen />} />
          </Route>
        </Routes>
      </AnalysisStoreProvider>
    </CompaniesProvider>
  );
}
