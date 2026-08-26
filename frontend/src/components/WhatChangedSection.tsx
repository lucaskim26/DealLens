import type { PeriodDiff, SignalTransition } from "../types";
import { SIGNAL_STYLES } from "../lib/signalStyles";
import { formatRatioAsPercent, formatTopicLabel } from "../lib/format";

function capitalize(word: string): string {
  return word.charAt(0).toUpperCase() + word.slice(1);
}

function SignalPill({ signal }: { signal: SignalTransition["current"]["signal"] }) {
  const style = SIGNAL_STYLES[signal];
  return (
    <span className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${style.text} ${style.bg} ${style.border}`}>
      {capitalize(signal)}
    </span>
  );
}

// Milestone 15: deliberately no separate "upgrade/downgrade" color table.
// The arrow communicates direction; the two SignalPills carry the SAME
// colors those signals show everywhere else in the app -- avoids a third
// color language competing with the signal itself (e.g. a
// Warning -> Neutral transition would otherwise need an "upgrade" color
// AND a "warning" color AND a "neutral" color all at once).
function TransitionCard({ transition }: { transition: SignalTransition }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <p className="text-sm font-semibold text-slate-800">{formatTopicLabel(transition.topic)}</p>
      <div className="mt-2 flex items-center gap-2">
        <SignalPill signal={transition.previous.signal} />
        <span className="text-slate-300" aria-hidden="true">
          &rarr;
        </span>
        <SignalPill signal={transition.current.signal} />
      </div>
      <p className="mt-2 text-xs leading-relaxed text-slate-500">{transition.friendly_explanation}</p>
    </div>
  );
}

function formatUnderlyingChange(transition: SignalTransition): string {
  if (transition.value_pct_change === null) {
    return transition.friendly_explanation;
  }
  const direction = transition.value_pct_change >= 0 ? "increased" : "decreased";
  return `Underlying value ${direction} by ${formatRatioAsPercent(Math.abs(transition.value_pct_change))}`;
}

function UnchangedRow({ transition }: { transition: SignalTransition }) {
  return (
    <li className="py-3">
      <p className="text-sm text-slate-700">
        {formatTopicLabel(transition.topic)}{" "}
        <span className="text-slate-400">&middot; Remained {transition.current.signal}</span>
      </p>
      <p className="mt-0.5 text-xs text-slate-400">{formatUnderlyingChange(transition)}</p>
    </li>
  );
}

function comparisonLabel(periodType: "FY" | "Q", adjacent: boolean): string {
  const unit = periodType === "FY" ? "year" : "quarter";
  return adjacent ? `Compared with the previous ${unit}` : `Compared with the previous available ${unit}`;
}

export function WhatChangedSection({ diff }: { diff: PeriodDiff | null }) {
  if (!diff || diff.transitions.length === 0) return null;

  const upgrades = diff.transitions.filter((t) => t.signal_change === "upgrade");
  const downgrades = diff.transitions.filter((t) => t.signal_change === "downgrade");
  const unchanged = diff.transitions.filter((t) => t.signal_change === "unchanged");

  return (
    <section className="mx-auto mt-10 max-w-5xl px-6">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">What Changed</h2>
      <p className="mt-1 text-xs text-slate-400">{comparisonLabel(diff.period_type, diff.previous_period_adjacent)}</p>
      {!diff.previous_period_adjacent && (
        <p className="mt-0.5 text-xs text-slate-400">
          The immediately preceding {diff.period_type === "FY" ? "year" : "quarter"} did not have enough comparable data.
        </p>
      )}

      {(upgrades.length > 0 || downgrades.length > 0) && (
        <div className="mt-4 space-y-5">
          {upgrades.length > 0 && (
            <div>
              <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-emerald-600">
                <span aria-hidden="true">&uarr;</span> Improved
              </h3>
              <div className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2">
                {upgrades.map((t) => (
                  <TransitionCard key={t.topic} transition={t} />
                ))}
              </div>
            </div>
          )}
          {downgrades.length > 0 && (
            <div>
              <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-amber-600">
                <span aria-hidden="true">&darr;</span> Weakened
              </h3>
              <div className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2">
                {downgrades.map((t) => (
                  <TransitionCard key={t.topic} transition={t} />
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {unchanged.length > 0 && (
        <details className="mt-5 rounded-2xl border border-slate-200 bg-white p-5 text-sm shadow-sm">
          <summary className="cursor-pointer select-none font-medium text-slate-500 hover:text-slate-700">
            Also changed without changing classification ({unchanged.length})
          </summary>
          <ul className="mt-1 divide-y divide-slate-100">
            {unchanged.map((t) => (
              <UnchangedRow key={t.topic} transition={t} />
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
