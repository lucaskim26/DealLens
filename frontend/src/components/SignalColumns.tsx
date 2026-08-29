import type { TakeSignal } from "../types";
import { SignalListItem } from "./SignalListItem";

interface CaseCardProps {
  title: string;
  emptyText: string;
  signals: TakeSignal[];
  accent: "positive" | "negative";
}

function CaseCard({ title, emptyText, signals, accent }: CaseCardProps) {
  const accentClasses =
    accent === "positive"
      ? "border-emerald-100 bg-emerald-50/40"
      : "border-rose-100 bg-rose-50/40";

  return (
    <div className={`rounded-2xl border ${accentClasses} p-6 shadow-sm`}>
      <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-500">{title}</h3>
      {signals.length === 0 ? (
        <p className="mt-3 text-sm text-slate-400">{emptyText}</p>
      ) : (
        <ul className="mt-1 divide-y divide-slate-200/70">
          {signals.map((s) => (
            <SignalListItem key={s.topic} signal={s} />
          ))}
        </ul>
      )}
    </div>
  );
}

export function SignalColumns({ bullCase, bearCase }: { bullCase: TakeSignal[]; bearCase: TakeSignal[] }) {
  return (
    <section className="mx-auto grid max-w-5xl grid-cols-1 gap-5 px-6 sm:grid-cols-2">
      <CaseCard title="A favor" emptyText="No hay señales positivas en este período." signals={bullCase} accent="positive" />
      <CaseCard title="En contra" emptyText="No hay señales negativas en este período." signals={bearCase} accent="negative" />
    </section>
  );
}
