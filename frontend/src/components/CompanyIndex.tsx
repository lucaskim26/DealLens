import { useEffect, useState } from "react";
import type { CompanyInfo, SynthesisByPeriod, SynthesisResult } from "../types";
import { useDealLensData } from "../data/DealLensDataContext";
import { businessQualityStyle, VALUATION_DIRECTION_STYLES } from "../lib/signalStyles";
import { BUSINESS_QUALITY_LABEL, VALUATION_DIRECTION_LABEL } from "../lib/format";

// Milestone 15.6: the landing screen. Someone arriving cold should see the
// whole covered universe -- and what DealLens actually says about each
// company -- before being dropped into one company's detail page.
//
// Every card is read from that company's already-generated synthesis.json
// (~4 KB each, 64 KB for all 16). Nothing is recomputed here and no new
// backend artifact was added: the index is a pure re-presentation of the
// same Synthesis the detail page shows.

// The index shows the annual read. FY is the more stable picture and the
// app's own default period; a company with no FY (only quarterly data)
// falls back to Q rather than being shown as blank.
function pickPeriod(s: SynthesisByPeriod | null): SynthesisResult | null {
  if (!s) return null;
  return s.FY ?? s.Q ?? null;
}

function CompanyCard({
  company,
  synthesis,
  onOpen,
}: {
  company: CompanyInfo;
  synthesis: SynthesisResult | null;
  onOpen: () => void;
}) {
  const bq = synthesis?.business_quality ?? null;
  const val = synthesis?.valuation ?? null;
  const bqStyle = bq ? businessQualityStyle(bq.quality) : null;
  const valStyle = val ? VALUATION_DIRECTION_STYLES[val.direction] : null;

  return (
    <button
      onClick={onOpen}
      className="flex h-full flex-col rounded-2xl border border-slate-200 bg-white p-5 text-left shadow-sm transition-shadow hover:border-slate-300 hover:shadow-md focus:ring-2 focus:ring-slate-300 focus:outline-none"
    >
      <div className="flex items-baseline justify-between gap-2">
        <span className="font-mono text-sm font-semibold text-slate-900">{company.ticker}</span>
        {synthesis && (
          <span className="font-mono text-[11px] text-slate-400">
            {synthesis.period_type === "FY" ? `FY${synthesis.fiscal_year}` : "Trim."}
          </span>
        )}
      </div>
      <p className="mt-0.5 truncate text-xs text-slate-400">{company.name}</p>

      <div className="mt-4 space-y-2">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Negocio</p>
          {bq && bqStyle ? (
            <p className={`text-lg font-semibold ${bqStyle.text}`}>{BUSINESS_QUALITY_LABEL[bq.quality]}</p>
          ) : (
            <p className="text-sm font-medium text-slate-400">Sin evidencia</p>
          )}
        </div>
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Valuación</p>
          {val && valStyle ? (
            <p className={`text-lg font-semibold ${valStyle.text}`}>{VALUATION_DIRECTION_LABEL[val.direction]}</p>
          ) : (
            <p className="text-sm font-medium text-slate-400">Sin evidencia</p>
          )}
        </div>
      </div>

      {/* Coverage stays visible on the index for the same reason it is on
          the detail page: a 4-of-5 reading must never look identical to a
          5-of-5 one. `mt-auto` pins it to the card's bottom edge so its
          presence or absence never shifts the rows above it. */}
      {bq && bq.dimensions_available < bq.dimensions_expected && (
        <p className="mt-auto pt-3 text-[11px] text-slate-400">
          {bq.dimensions_available} de {bq.dimensions_expected} dimensiones
        </p>
      )}
    </button>
  );
}

export function CompanyIndex() {
  const { companies, openCompany } = useDealLensData();
  const [synthesisByTicker, setSynthesisByTicker] = useState<Record<string, SynthesisByPeriod>>({});

  useEffect(() => {
    if (companies.length === 0) return;
    let cancelled = false;
    Promise.all(
      companies.map(async (c) => {
        try {
          const r = await fetch(`/data/${c.ticker}/synthesis.json`);
          return r.ok ? ([c.ticker, await r.json()] as const) : null;
        } catch {
          // One unreadable file must not blank the whole grid -- that
          // company simply renders without a reading.
          return null;
        }
      }),
    ).then((entries) => {
      if (cancelled) return;
      setSynthesisByTicker(Object.fromEntries(entries.filter((e) => e !== null)));
    });
    return () => {
      cancelled = true;
    };
  }, [companies]);

  if (companies.length === 0) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center text-slate-400">
        Cargando empresas&hellip;
      </div>
    );
  }

  return (
    <section className="mx-auto max-w-5xl px-6 pt-12 pb-10">
      <h1 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
        Empresas analizadas
      </h1>
      <p className="mt-2 max-w-2xl text-sm text-slate-500">
        {companies.length} empresas, cada una evaluada en dos ejes independientes a partir de sus
        balances ante la SEC y de precios de mercado. Elegí una para ver el análisis completo.
      </p>

      <div className="mt-8 grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
        {companies.map((c) => (
          <CompanyCard
            key={c.ticker}
            company={c}
            synthesis={pickPeriod(synthesisByTicker[c.ticker] ?? null)}
            onOpen={() => openCompany(c.ticker)}
          />
        ))}
      </div>
    </section>
  );
}
