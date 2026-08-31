import type { DealLensTake } from "../types";
import { useDealLensData } from "../data/DealLensDataContext";
import { STRONG_THRESHOLD, WEAK_THRESHOLD, verdictStyle } from "../lib/signalStyles";
import { formatPeriodLabel, formatSignedNumber } from "../lib/format";

// Score runs roughly -1..+1; thresholds at +-0.4 match src/take.py exactly.
const SCORE_MIN = -1;
const SCORE_MAX = 1;

function scoreToPercent(score: number): number {
  const clamped = Math.max(SCORE_MIN, Math.min(SCORE_MAX, score));
  return ((clamped - SCORE_MIN) / (SCORE_MAX - SCORE_MIN)) * 100;
}

function ScoreGauge({ score }: { score: number }) {
  const weakPct = scoreToPercent(WEAK_THRESHOLD);
  const strongPct = scoreToPercent(STRONG_THRESHOLD);
  const markerPct = scoreToPercent(score);

  return (
    <div className="w-full max-w-md">
      <div
        className="relative h-2 w-full rounded-full"
        style={{
          background: `linear-gradient(to right, var(--color-rose-300) 0%, var(--color-rose-300) ${weakPct}%, var(--color-amber-300) ${weakPct}%, var(--color-amber-300) ${strongPct}%, var(--color-emerald-300) ${strongPct}%, var(--color-emerald-300) 100%)`,
        }}
      />
      <div
        className="relative -mt-2 h-2 w-1 rounded-full bg-slate-800 shadow-[0_0_0_2px_white]"
        style={{ marginLeft: `calc(${markerPct}% - 2px)` }}
      />
      <div className="mt-2 flex justify-between text-[10px] font-medium uppercase tracking-wide text-slate-400">
        <span>Débil</span>
        <span>Mixto</span>
        <span>Sólido</span>
      </div>
    </div>
  );
}

export function VerdictHero({ take }: { take: DealLensTake }) {
  const { state } = useDealLensData();
  const company = state.status === "ready" ? state.data.company : null;
  const style = verdictStyle(take.verdict_score);
  const periodLabel = formatPeriodLabel(take.period_type, take.fiscal_year, take.end);

  return (
    <section className="mx-auto max-w-5xl px-6 pt-12 pb-10">
      {/* The company is the page's SUBJECT, so it titles the page; the
          verdict is the finding about it and stays the visually dominant
          element via size and color. Previously the company appeared only
          as small grey text in the header, which left the largest words on
          screen ("Fundamentos mixtos") with no visible subject. */}
      {company && (
        <h1 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
          {company.name}
        </h1>
      )}
      <p className="mt-1 text-sm text-slate-400">
        {company && (
          <>
            <span className="font-mono font-medium text-slate-500">{company.ticker}</span>
            {" · "}CIK {company.cik}{" · "}
          </>
        )}
        Al {periodLabel}
      </p>
      <p className={`mt-6 text-4xl font-bold tracking-tight sm:text-5xl ${style.text}`}>
        {take.verdict_label}
      </p>
      <div className="mt-7 flex flex-col gap-4 sm:flex-row sm:items-center">
        <ScoreGauge score={take.verdict_score} />
        <span className="font-mono text-sm text-slate-400">
          puntaje {formatSignedNumber(take.verdict_score, 2)}
        </span>
      </div>
      <p className="mt-3 text-xs text-slate-400">
        Basado en {take.dimensions_available} de {take.dimensions_expected} dimensiones disponibles
        {take.missing_dimensions.length > 0 && (
          <> &mdash; falta: {take.missing_dimensions.join(", ")}</>
        )}
      </p>
    </section>
  );
}
