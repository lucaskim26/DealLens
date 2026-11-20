import type { EvidenceQuality, QualityLevel } from "../../lib/evidenceQuality";
import type { PeriodReason } from "../../lib/gapLookup";
import { METRIC_LABEL } from "../../lib/metricLabels";
import { formatDate } from "../../lib/format";

// Milestone 16.0 step 2: the evidence reading, as a sentence rather than a
// traffic light.
//
// A coloured dot alone would tell a reader that something is wrong without
// telling them what they may still conclude. The counts do that: "8 de 10
// períodos" is actionable, "amarillo" is not.
//
// The dot is a span with a colour, never an emoji -- emoji render
// differently on every platform and carry a tone this product does not
// want.

// Enough to see the pattern (which years, whether they cluster) without
// burying the panel: a long tail of 21 dates pushed the evidence itself
// below the fold.
const MAX_LISTED = 8;

const LEVEL: Record<
  QualityLevel,
  { label: string; dot: string; text: string }
> = {
  alta: { label: "Alta", dot: "bg-emerald-500", text: "text-emerald-700" },
  parcial: { label: "Parcial", dot: "bg-amber-500", text: "text-amber-700" },
  limitada: { label: "Limitada", dot: "bg-rose-500", text: "text-rose-700" },
  pendiente: {
    label: "Sin construir",
    dot: "bg-slate-400",
    text: "text-slate-600",
  },
};

export function EvidenceQualityBadge({
  quality,
  periodType,
  // Milestone 16.1. One entry per missing period, with the engine's own
  // recorded reason or an explicit null. Absent (undefined) means no gaps
  // artifact was published at all, which is a different statement from
  // "nothing was recorded" -- and the copy below says which.
  reasons,
}: {
  quality: EvidenceQuality;
  periodType: "FY" | "Q";
  reasons?: PeriodReason[];
}) {
  const style = LEVEL[quality.level];
  const incomplete = quality.perMetric.filter((m) => m.available < m.expected);

  return (
    <div className="card p-4">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="eyebrow">Evidencia</span>
        <span
          className={`flex items-center gap-1.5 text-sm font-semibold ${style.text}`}
        >
          <span
            className={`inline-block h-2 w-2 rounded-full ${style.dot}`}
            aria-hidden="true"
          />
          {style.label}
        </span>
      </div>

      {quality.level === "pendiente" ? (
        <p className="mt-2 text-sm leading-6 text-slate-600">
          DealLens todavía no produce evidencia para esta dimensión.
        </p>
      ) : (
        <>
          <p className="mt-2 text-sm leading-6 text-slate-600">
            <span className="figure">{quality.available}</span> de{" "}
            <span className="figure">{quality.expected}</span>{" "}
            {quality.expected === 1
              ? "período disponible"
              : "períodos disponibles"}{" "}
            con todas las series de esta dimensión.
          </p>

          {incomplete.length > 0 && (
            <ul className="mt-3 space-y-1">
              {incomplete.map((m) => (
                <li
                  key={m.key}
                  className="flex items-baseline justify-between gap-4 text-xs"
                >
                  <span className="text-slate-600">
                    {METRIC_LABEL[m.key] ?? m.key}
                  </span>
                  <span className="figure text-slate-500">
                    {m.available} / {m.expected}
                  </span>
                </li>
              ))}
            </ul>
          )}

          {quality.missingPeriods.length > 0 && (
            <div className="mt-3 border-t border-slate-200 pt-3">
              {reasons === undefined ? (
                <>
                  <p className="text-xs leading-5 text-slate-500">
                    Sin lectura completa en{" "}
                    {quality.missingPeriods.length === 1
                      ? "este período"
                      : "estos períodos"}
                    :{" "}
                    <span className="figure text-slate-600">
                      {quality.missingPeriods
                        .slice(0, MAX_LISTED)
                        .map((end) =>
                          periodType === "FY" ? end.slice(0, 4) : formatDate(end),
                        )
                        .join(" · ")}
                    </span>
                    {quality.missingPeriods.length > MAX_LISTED &&
                      ` y ${quality.missingPeriods.length - MAX_LISTED} más`}
                  </p>
                  <p className="mt-2 text-xs leading-5 text-slate-500">
                    El motor registra por qué descarta cada uno, pero esos vacíos
                    de evidencia no se publicaron junto con estos datos: por ahora
                    figura cuáles faltan, no por qué.
                  </p>
                </>
              ) : (
                <>
                  <p className="text-xs leading-5 text-slate-500">
                    Sin lectura completa en{" "}
                    <span className="figure text-slate-600">
                      {quality.missingPeriods.length}
                    </span>{" "}
                    {quality.missingPeriods.length === 1 ? "período" : "períodos"}:
                  </p>
                  <ul className="mt-2 space-y-1.5">
                    {reasons.slice(0, MAX_LISTED).map((reason) => (
                      <li key={reason.end} className="text-xs leading-5">
                        <span className="figure text-slate-600">
                          {reason.label ??
                            (periodType === "FY"
                              ? reason.end.slice(0, 4)
                              : formatDate(reason.end))}
                        </span>
                        <span className="text-slate-500">
                          {" — "}
                          {/* The engine's own words, or the plain fact that
                              it recorded none. Never a nearby reason: a
                              period can be missing because another series
                              in this dimension covers it, in which case
                              nothing refused anything. */}
                          {reason.detail ??
                            "el motor no registró un motivo para este período"}
                        </span>
                      </li>
                    ))}
                  </ul>
                  {reasons.length > MAX_LISTED && (
                    <p className="mt-1.5 text-xs leading-5 text-slate-500">
                      y {reasons.length - MAX_LISTED} más
                    </p>
                  )}
                </>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
