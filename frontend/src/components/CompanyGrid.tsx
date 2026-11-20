import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { CompanyInfo, SynthesisByPeriod, SynthesisResult } from "../types";
import { businessQualityStyle, VALUATION_DIRECTION_STYLES } from "../lib/signalStyles";
import { BUSINESS_QUALITY_LABEL, VALUATION_DIRECTION_LABEL } from "../lib/format";

// Milestone 15.6: the covered universe as a grid of cards. Someone arriving cold should see the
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
}: {
  company: CompanyInfo;
  synthesis: SynthesisResult | null;
}) {
  const bq = synthesis?.business_quality ?? null;
  const val = synthesis?.valuation ?? null;
  const bqStyle = bq ? businessQualityStyle(bq.quality) : null;
  const valStyle = val ? VALUATION_DIRECTION_STYLES[val.direction] : null;

  return (
    // Milestone 16.0: a Link, not a button -- a company is a place now, so
    // it must be openable in a new tab and shareable.
    <Link
      to={`/${company.ticker}`}
      className="card card-interactive flex h-full flex-col p-5 text-left"
    >
      <div className="flex items-baseline justify-between gap-2">
        <span className="figure text-sm font-semibold">{company.ticker}</span>
        {synthesis && (
          <span className="figure text-[11px] text-slate-500">
            {synthesis.period_type === "FY" ? `FY${synthesis.fiscal_year}` : "Trim."}
          </span>
        )}
      </div>
      <p className="mt-0.5 truncate text-xs text-slate-500">{company.name}</p>

      <div className="mt-4 space-y-2">
        <div>
          <p className="eyebrow">Negocio</p>
          {bq && bqStyle ? (
            <p className={`text-lg font-semibold ${bqStyle.text}`}>{BUSINESS_QUALITY_LABEL[bq.quality]}</p>
          ) : (
            <p className="text-sm font-medium text-slate-500">Sin evidencia</p>
          )}
        </div>
        <div>
          <p className="eyebrow">Valuación</p>
          {val && valStyle ? (
            <p className={`text-lg font-semibold ${valStyle.text}`}>{VALUATION_DIRECTION_LABEL[val.direction]}</p>
          ) : (
            <p className="text-sm font-medium text-slate-500">Sin evidencia</p>
          )}
          {/* Milestone 16.2. The index shows the same Valuación reading the
              detail page does, so it owes the same disclosure -- the audit
              of 16.1 found this card presenting flagged readings as clean
              while /:ticker/analisis qualified them.

              A marker, not the full sentence: this is a dense 16-card grid,
              and the card links to the page that explains it. `title`
              carries the reason for anyone who stops on it. Rendered only
              when the field is PRESENT and non-empty -- a legacy
              synthesis.json with no field says nothing here rather than
              implying either answer, which the detail page then reports
              properly as "no evaluada". */}
          {val && val.disclosed_metrics && val.disclosed_metrics.length > 0 && (
            <p
              className="mt-0.5 text-[11px] text-amber-700"
              title={
                "Una o más de las métricas detrás de esta lectura tiene una " +
                "limitación de procedencia informada. El cálculo no cambia. " +
                "Abrí la empresa para ver el detalle."
              }
              data-testid="grid-provenance-marker"
            >
              Con limitación de procedencia informada
            </p>
          )}
        </div>
      </div>

      {/* Coverage stays visible on the index for the same reason it is on
          the detail page: a 4-of-5 reading must never look identical to a
          5-of-5 one. `mt-auto` pins it to the card's bottom edge so its
          presence or absence never shifts the rows above it. */}
      {bq && bq.dimensions_available < bq.dimensions_expected && (
        <p className="mt-auto pt-3 text-[11px] text-slate-500">
          {bq.dimensions_available} de {bq.dimensions_expected} dimensiones
        </p>
      )}
    </Link>
  );
}

export function CompanyGrid({ companies }: { companies: CompanyInfo[] }) {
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

  return (
    <div className="mt-8 grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
      {companies.map((c) => (
        <CompanyCard
          key={c.ticker}
          company={c}
          synthesis={pickPeriod(synthesisByTicker[c.ticker] ?? null)}
        />
      ))}
    </div>
  );
}
