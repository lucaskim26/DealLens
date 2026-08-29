import type { TakeSignal } from "../types";
import { formatTopicLabel } from "../lib/format";

// Deliberately not a collapsible/hidden element: Milestone 03's whole
// point was refusing to force "mixed" signals into a binary bull/bear
// read, and hiding them here would quietly undo that.
export function NeutralNotes({ signals }: { signals: TakeSignal[] }) {
  if (signals.length === 0) return null;

  return (
    <section className="mx-auto mt-5 max-w-5xl px-6">
      <div className="rounded-2xl border border-slate-200 bg-slate-50/60 p-6 shadow-sm">
        <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
          Otras observaciones
        </h3>
        <ul className="mt-3 space-y-2">
          {signals.map((s) => (
            <li key={s.topic} className="text-sm text-slate-500">
              <span className="text-slate-700">{formatTopicLabel(s.topic)}:</span> {s.headline}
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
