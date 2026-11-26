import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { CompanyInfo, SynthesisByPeriod, SynthesisResult } from "../types";
import { loadSynthesisByTicker, pickPeriod } from "../lib/companySynthesis";
import { businessQualityStyle, VALUATION_DIRECTION_STYLES } from "../lib/signalStyles";
import { BUSINESS_QUALITY_LABEL, VALUATION_DIRECTION_LABEL } from "../lib/format";
import { UNASSESSED_REASON_COPY, recordOnlyDisclosure } from "../lib/provenanceFlags";
import {
  UNREADABLE_MARK,
  UNREADABLE_STYLE,
  readBusinessQuality,
  readCoverage,
  readPeriodLabel,
  readValuationDirection,
} from "../lib/readingGuards";

// Milestone 15.6: the covered universe as a grid of cards. Someone arriving cold should see the
// whole covered universe -- and what DealLens actually says about each
// company -- before being dropped into one company's detail page.
//
// Every card is read from that company's already-generated synthesis.json
// (~4 KB each, 64 KB for all 16). Nothing is recomputed here and no new
// backend artifact was added: the index is a pure re-presentation of the
// same Synthesis the detail page shows.

// Exported for the provenance contract tests: the grid fetches each card's
// synthesis.json in an effect, which a static render never runs, so the
// loader (lib/companySynthesis.ts) and this card are the units the
// contract is tested at.
export function CompanyCard({
  company,
  synthesis,
}: {
  company: CompanyInfo;
  synthesis: SynthesisResult | null;
}) {
  const bq = synthesis?.business_quality ?? null;
  const val = synthesis?.valuation ?? null;
  // M16.4 (F3): read the categorical fields before looking them up. A
  // reading that is present but unreadable says "No interpretable" -- not
  // "Sin evidencia", which would claim the reading does not exist, and not
  // a blank amber line, which reads like "Mixta".
  const quality = bq ? readBusinessQuality(bq.quality) : null;
  const direction = val ? readValuationDirection(val.direction) : null;
  // M16.4 (F1): the record is validated, never trusted -- see
  // recordOnlyDisclosure. A number, boolean, object or bad entry is
  // "unreadable", never the clean silence of an explicit [].
  const disclosure = val ? recordOnlyDisclosure(val) : null;
  // M16.5: the pair is validated together, so "5 de 3" is never shown.
  const coverage = bq ? readCoverage(bq.dimensions_available, bq.dimensions_expected) : null;
  // M16.5 (G1): "FY2025", "Trim.", or no label -- never "FYundefined".
  const periodLabel = synthesis ? readPeriodLabel(synthesis.period_type, synthesis.fiscal_year) : null;

  return (
    // Milestone 16.0: a Link, not a button -- a company is a place now, so
    // it must be openable in a new tab and shareable.
    <Link
      to={`/${company.ticker}`}
      className="card card-interactive flex h-full flex-col p-5 text-left"
    >
      <div className="flex items-baseline justify-between gap-2">
        <span className="figure text-sm font-semibold">{company.ticker}</span>
        {periodLabel !== null && (
          <span className="figure text-[11px] text-slate-500">
            {periodLabel}
          </span>
        )}
      </div>
      <p className="mt-0.5 truncate text-xs text-slate-500">{company.name}</p>

      <div className="mt-4 space-y-2">
        <div>
          <p className="eyebrow">Negocio</p>
          {bq && quality !== null ? (
            <p className={`text-lg font-semibold ${businessQualityStyle(quality).text}`}>{BUSINESS_QUALITY_LABEL[quality]}</p>
          ) : bq ? (
            <p
              className={`mt-0.5 inline-flex items-center gap-1 rounded border px-1.5 text-sm font-medium ${UNREADABLE_STYLE.border} ${UNREADABLE_STYLE.text}`}
              data-testid="grid-reading-unreadable"
            >
              <span aria-hidden="true" className="not-italic">{UNREADABLE_MARK}</span>
              {UNREADABLE_STYLE.label}
            </p>
          ) : (
            <p className="text-sm font-medium text-slate-500">Sin evidencia</p>
          )}
        </div>
        <div>
          <p className="eyebrow">Valuación</p>
          {val && direction !== null ? (
            <p className={`text-lg font-semibold ${VALUATION_DIRECTION_STYLES[direction].text}`}>{VALUATION_DIRECTION_LABEL[direction]}</p>
          ) : val ? (
            <p
              className={`mt-0.5 inline-flex items-center gap-1 rounded border px-1.5 text-sm font-medium ${UNREADABLE_STYLE.border} ${UNREADABLE_STYLE.text}`}
              data-testid="grid-reading-unreadable"
            >
              <span aria-hidden="true" className="not-italic">{UNREADABLE_MARK}</span>
              {UNREADABLE_STYLE.label}
            </p>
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
              when the field is PRESENT and non-empty.

              Milestone 16.2 remediation C. An absent or null field is NOT
              ASSESSED and gets its own quieter marker. It used to say
              nothing, which is exactly what an assessed-clean card says, so
              the index presented every unassessed reading as clean. Only an
              explicit [] renders nothing. */}
          {disclosure && !disclosure.complete && (
            <p
              className="mt-0.5 text-[11px] text-slate-500"
              title={
                // The causes the card identified, from the record alone.
                "DealLens no tiene registro de la procedencia de las métricas " +
                "detrás de esta lectura. " +
                disclosure.reasons.map((r) => UNASSESSED_REASON_COPY[r]).join(" ") +
                " El cálculo no cambia. Abrí la empresa para ver el detalle."
              }
              data-testid="grid-provenance-unassessed"
            >
              Procedencia no evaluada
            </p>
          )}
          {disclosure && disclosure.flagged.length > 0 && (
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
      {coverage !== null && coverage.available < coverage.expected && (
        <p className="mt-auto pt-3 text-[11px] text-slate-500">
          {coverage.available} de {coverage.expected} dimensiones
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
    loadSynthesisByTicker(companies).then((byTicker) => {
      if (cancelled) return;
      setSynthesisByTicker(byTicker);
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
