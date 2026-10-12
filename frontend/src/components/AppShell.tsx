import { Link, NavLink, Outlet, useParams } from "react-router-dom";
import { CompanyPicker } from "./CompanyPicker";
import { Footer } from "./Footer";
import { useAnalysisStore } from "../data/AnalysisStoreContext";
import { STORAGE_KEY } from "../lib/analysisStore";

// Milestone 16.0: the frame every screen sits in.
//
// The header is SOLID, not translucent-with-blur. A semi-transparent bar
// over scrolling charts and tables puts moving content behind small text,
// which costs legibility for an effect nobody asked for.

function NavTab({
  to,
  children,
  end,
}: {
  to: string;
  children: string;
  end?: boolean;
}) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) =>
        `rounded-control px-3 py-1.5 text-sm font-medium transition-colors ${
          isActive
            ? "bg-slate-100 text-slate-900"
            : "text-slate-500 hover:text-slate-900"
        }`
      }
    >
      {children}
    </NavLink>
  );
}

// Milestone 16.0 step 5. When the browser refuses to persist (private mode,
// blocked site data, a full quota), the reader has to learn that BEFORE
// writing a thesis into nothing -- so this sits above the content on every
// screen rather than appearing as a toast at the moment work is lost.
// Two different failures, two different messages. Conflating them is what
// made the first version dangerous: "no pude guardar" invites you to carry
// on, while "no pude LEER lo que ya habías guardado" means your earlier work
// may still be in there and must not be written over.
function StorageWarning() {
  const { persistent, unreadable } = useAnalysisStore();

  if (unreadable) {
    return (
      <div className="border-b border-rose-200 bg-rose-50">
        <div className="mx-auto max-w-5xl px-4 py-3 text-xs leading-5 text-rose-900 sm:px-6">
          <p className="font-semibold">
            Hay análisis guardados en este navegador que DealLens no puede leer.
          </p>
          <p className="mt-1">
            Para no pisarlos, se desactivó el guardado: podés seguir navegando y
            mirando la evidencia, pero las evaluaciones y las tesis no se van a
            registrar hasta resolverlo. Los datos originales siguen intactos en{" "}
            <code className="rounded bg-rose-100 px-1 py-0.5 font-mono">
              {STORAGE_KEY}
            </code>
            , en el almacenamiento local del sitio, y desde ahí podés copiarlos
            antes de hacer nada.
          </p>
          <p className="mt-1 text-rose-800">Detalle técnico: {unreadable.detail}.</p>
        </div>
      </div>
    );
  }

  if (persistent) return null;

  return (
    <div className="border-b border-amber-200 bg-amber-50">
      <p className="mx-auto max-w-5xl px-4 py-2.5 text-xs leading-5 text-amber-900 sm:px-6">
        Este navegador no está guardando datos (puede ser una ventana privada o
        los datos del sitio bloqueados). Podés seguir analizando y todo
        funciona, pero lo que escribas se pierde al cerrar la pestaña.
      </p>
    </div>
  );
}

export function AppShell() {
  // The picker only belongs on a company's own screens; on the index the
  // grid is the chooser, and showing one company as "selected" there would
  // imply a focus the screen does not have.
  const { ticker } = useParams();

  return (
    <div className="min-h-screen bg-slate-50 font-sans text-slate-700 antialiased">
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center gap-4 px-4 py-3 sm:px-6">
          <Link
            to="/"
            className="text-base font-semibold tracking-tight text-slate-900 transition-colors hover:text-slate-600"
          >
            DealLens
          </Link>
          <nav className="flex items-center gap-1" aria-label="Secciones">
            <NavTab to="/" end>
              Empresas
            </NavTab>
            <NavTab to="/diario">Diario</NavTab>
          </nav>
          {ticker && (
            <div className="ml-auto min-w-0">
              <CompanyPicker />
            </div>
          )}
        </div>
      </header>

      <StorageWarning />

      <main className="pb-12">
        <Outlet />
      </main>

      <Footer />
    </div>
  );
}
