import { getDefinition } from "../lib/glossary";

function InfoIcon() {
  return (
    <svg viewBox="0 0 20 20" fill="currentColor" className="h-3.5 w-3.5 shrink-0">
      <path
        fillRule="evenodd"
        d="M10 18a8 8 0 100-16 8 8 0 000 16Zm.75-11.25a.75.75 0 11-1.5 0 .75.75 0 011.5 0ZM9 9a.75.75 0 000 1.5h.25v3.25a.75.75 0 001.5 0v-4A.75.75 0 0010 9H9Z"
        clipRule="evenodd"
      />
    </svg>
  );
}

// A quiet, expandable "what does this mean?" disclosure -- matches the
// existing VerdictBasis pattern (native <details>, no extra JS state) so
// it works the same on touch and desktop, unlike a hover-only tooltip.
export function GlossaryNote({ metric }: { metric: string }) {
  const definition = getDefinition(metric);
  if (!definition) return null;

  return (
    <details className="group mt-3">
      <summary className="flex cursor-pointer list-none items-center gap-1.5 text-xs font-medium text-slate-400 transition-colors hover:text-slate-600">
        <InfoIcon />
        <span>¿Qué significa esto?</span>
      </summary>
      <p className="mt-2 border-l-2 border-slate-200 pl-3 text-xs leading-relaxed text-slate-500">
        {definition}
      </p>
    </details>
  );
}
