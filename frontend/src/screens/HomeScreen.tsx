import { useMemo, useState } from "react";
import { CompanyGrid } from "../components/CompanyGrid";
import { CompanyGridSkeleton } from "../components/Skeleton";
import { useCompanies } from "../data/CompaniesContext";

// Milestone 16.0: the landing screen -- search plus the covered universe.
//
// The search box filters what is already loaded rather than calling
// anything, so it answers on every keystroke and cannot hang. It is not a
// promise of a wider database: the count says exactly how many companies
// exist, and a query that matches nothing says so plainly instead of
// rendering an empty grid.

export function HomeScreen() {
  const { companies, loading } = useCompanies();
  const [query, setQuery] = useState("");

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return companies;
    return companies.filter(
      (c) =>
        c.ticker.toLowerCase().includes(q) || c.name.toLowerCase().includes(q),
    );
  }, [companies, query]);

  return (
    <section className="mx-auto max-w-5xl px-4 pt-10 pb-10 sm:px-6 sm:pt-12">
      <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
        ¿Qué empresa querés analizar?
      </h1>
      <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">
        DealLens reconstruye los estados financieros desde los balances que cada
        empresa presentó ante la SEC y te acompaña a recorrer su negocio, su
        fase, su crecimiento, su riesgo y su valuación. La conclusión la
        escribís vos.
      </p>

      <div className="mt-6 max-w-md">
        <label htmlFor="buscador" className="eyebrow">
          Buscar
        </label>
        <input
          id="buscador"
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Ticker o nombre — por ejemplo AAPL o Apple"
          autoComplete="off"
          className="field mt-1.5"
        />
      </div>

      {loading ? (
        <CompanyGridSkeleton />
      ) : companies.length === 0 ? (
        <p className="mt-8 text-sm text-slate-600">
          No se pudo cargar la lista de empresas. Ejecutá{" "}
          <code className="rounded bg-slate-100 px-1 py-0.5 font-mono text-slate-700">
            python3 sync_data.py --all
          </code>{" "}
          desde la raíz del repositorio y recargá la página.
        </p>
      ) : matches.length === 0 ? (
        <p className="mt-8 text-sm text-slate-600">
          Ninguna de las {companies.length} empresas cubiertas coincide con «
          {query.trim()}».
        </p>
      ) : (
        <>
          <p className="mt-6 text-xs text-slate-500">
            {matches.length === companies.length
              ? `${companies.length} empresas cubiertas`
              : `${matches.length} de ${companies.length} empresas`}
          </p>
          <CompanyGrid companies={matches} />
        </>
      )}
    </section>
  );
}
