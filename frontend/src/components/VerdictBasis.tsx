export function VerdictBasis({ basis }: { basis: string }) {
  return (
    <section className="mx-auto mt-5 max-w-5xl px-6">
      <details className="rounded-2xl border border-slate-200 bg-white p-5 text-sm shadow-sm">
        <summary className="cursor-pointer select-none font-medium text-slate-500 hover:text-slate-700">
          How was this verdict calculated?
        </summary>
        <p className="mt-3 font-mono text-xs leading-relaxed text-slate-400">{basis}</p>
      </details>
    </section>
  );
}
