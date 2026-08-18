import type { DealLensTake } from "../types";
import { verdictStyle } from "../lib/signalStyles";
import { formatPeriodLabel } from "../lib/format";

// Score runs roughly -1..+1; thresholds at +-0.4 match src/take.py exactly.
const SCORE_MIN = -1;
const SCORE_MAX = 1;
const STRONG_THRESHOLD = 0.4;
const WEAK_THRESHOLD = -0.4;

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
        <span>Weak</span>
        <span>Mixed</span>
        <span>Strong</span>
      </div>
    </div>
  );
}

export function VerdictHero({ take }: { take: DealLensTake }) {
  const style = verdictStyle(take.verdict_label);
  const periodLabel = formatPeriodLabel(take.period_type, take.fiscal_year, take.end);

  return (
    <section className="mx-auto max-w-5xl px-6 pt-12 pb-10">
      <p className="text-sm font-medium text-slate-400">As of {periodLabel}</p>
      <h1 className={`mt-2 text-4xl font-bold tracking-tight sm:text-5xl ${style.text}`}>
        {take.verdict_label}
      </h1>
      <div className="mt-7 flex flex-col gap-4 sm:flex-row sm:items-center">
        <ScoreGauge score={take.verdict_score} />
        <span className="font-mono text-sm text-slate-400">
          score {take.verdict_score >= 0 ? "+" : ""}
          {take.verdict_score.toFixed(2)}
        </span>
      </div>
      <p className="mt-3 text-xs text-slate-400">
        Based on {take.dimensions_available} of {take.dimensions_expected} available dimensions
        {take.missing_dimensions.length > 0 && (
          <> &mdash; missing: {take.missing_dimensions.join(", ")}</>
        )}
      </p>
    </section>
  );
}
