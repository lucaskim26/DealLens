import type { ModuleSlug } from "../../lib/modules";

// Milestone 16.0 step 2: your reading of the evidence.
//
// THIS PANEL STARTS EMPTY, AND THAT IS THE PRODUCT.
//
// Every tool in this category pre-fills a suggested score and lets you
// agree with it. The moment DealLens says "sugerencia: Sólido", the reader
// is no longer forming a view, they are ratifying one -- and the engine
// would be making exactly the claim its own principle forbids, since the
// evidence supports a reading of the series, never a verdict on the
// business.
//
// "Evidencia insuficiente" is a FIRST-CLASS answer, not a failure to
// answer. It is the honest option whenever the quality badge above says the
// series cannot carry a conclusion, and it must never be harder to pick
// than the others.

export type Assessment =
  "fuerte" | "solida" | "mixta" | "debil" | "insuficiente";

export const ASSESSMENTS: { value: Assessment; label: string; help: string }[] =
  [
    {
      value: "fuerte",
      label: "Fuerte",
      help: "La evidencia sostiene una lectura claramente positiva.",
    },
    { value: "solida", label: "Sólida", help: "Buena, sin ser excepcional." },
    {
      value: "mixta",
      label: "Mixta",
      help: "Señales que apuntan en direcciones distintas.",
    },
    {
      value: "debil",
      label: "Débil",
      help: "La evidencia sostiene una lectura negativa.",
    },
    {
      value: "insuficiente",
      label: "Evidencia insuficiente",
      help: "No alcanza para concluir. Es una respuesta válida, no una omisión.",
    },
  ];

export function AssessmentPanel({
  module,
  value,
  notes,
  onChange,
  onNotes,
  footnote,
}: {
  module: ModuleSlug;
  value: Assessment | null;
  notes: string;
  onChange: (value: Assessment) => void;
  onNotes: (notes: string) => void;
  footnote?: string;
}) {
  return (
    <section className="card p-5">
      <h2 className="text-base font-semibold text-slate-900">Tu evaluación</h2>
      <p className="mt-1.5 text-sm leading-6 text-slate-600">
        ¿Qué conclusión sacás de esta evidencia?
      </p>

      <fieldset className="mt-4">
        <legend className="sr-only">Tu evaluación de esta dimensión</legend>
        <div className="space-y-2">
          {ASSESSMENTS.map((option) => {
            const selected = value === option.value;
            return (
              <label
                key={option.value}
                className={`flex cursor-pointer items-start gap-3 rounded-control border p-3 transition-colors ${
                  selected
                    ? "border-slate-900 bg-slate-50"
                    : "border-slate-200 hover:border-slate-400"
                }`}
              >
                <input
                  type="radio"
                  name={`evaluacion-${module}`}
                  value={option.value}
                  checked={selected}
                  onChange={() => onChange(option.value)}
                  className="mt-0.5 h-4 w-4 accent-slate-900"
                />
                <span>
                  <span className="block text-sm font-medium text-slate-900">
                    {option.label}
                  </span>
                  <span className="mt-0.5 block text-xs leading-5 text-slate-500">
                    {option.help}
                  </span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>

      <div className="mt-5">
        <label htmlFor={`notas-${module}`} className="eyebrow">
          Notas
        </label>
        <textarea
          id={`notas-${module}`}
          value={notes}
          onChange={(e) => onNotes(e.target.value)}
          rows={4}
          placeholder="Qué viste en la evidencia, y qué te haría cambiar de opinión."
          className="field mt-1.5 resize-y"
        />
      </div>

      {footnote && (
        <p className="mt-3 text-xs leading-5 text-slate-500">{footnote}</p>
      )}
    </section>
  );
}
