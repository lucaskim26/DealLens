import {
  NOT_ASSESSED,
  PROVENANCE_FLAG_COPY,
  type FigureProvenance,
} from "../lib/provenanceFlags";

// Milestone 16.2: ONE component for every place a provenance limitation is
// disclosed.
//
// WHY IT WAS EXTRACTED. Milestone 16.1 wrote this markup inline in
// AnalysisModule and nowhere else, and the post-implementation audit found
// the consequence: the same affected figures appeared on /:ticker/datos and
// on the company index with no disclosure at all, because a disclosure that
// lives inside one component only ever appears inside that component. The
// decision it implements is that a figure carrying a limitation must not
// appear unqualified anywhere in the app, which is a statement about every
// surface, so the copy and the states belong in a shared place.
//
// THREE STATES, because the data has three. Flags present; assessed and
// clean (render nothing); and NOT ASSESSED, which renders a quieter note of
// its own rather than nothing -- a figure published before provenance was
// recorded must not be shown with the same silence as one that was checked.

/** The visual weight of a disclosure, chosen by how close it sits to the
 * figure it qualifies -- never by how serious the finding is. */
type Tone = "block" | "inline";

function unassessedCopy(subject: string): string {
  return `DealLens no tiene registro de la procedencia de ${subject}. Los datos ` +
    `publicados son anteriores a que el motor la registrara, así que no se puede ` +
    `afirmar que esta cifra esté libre de las limitaciones que hoy sí se informan.`;
}

export function ProvenanceNote({
  provenance,
  subject,
  tone = "block",
  className = "",
}: {
  provenance: FigureProvenance;
  /** What the note is about, in the middle of a sentence: "esta cifra",
   * "estos múltiplos". Only used for the not-assessed wording. */
  subject: string;
  tone?: Tone;
  className?: string;
}) {
  if (provenance.assessed && provenance.flags.length === 0) return null;

  if (!provenance.assessed) {
    return (
      <p
        className={`text-xs leading-5 text-slate-500 ${className}`}
        data-testid="provenance-unassessed"
      >
        {unassessedCopy(subject)}
      </p>
    );
  }

  if (tone === "inline") {
    return (
      <div className={`space-y-1 ${className}`} data-testid="provenance-flags">
        {provenance.flags.map((flag) => (
          <p
            key={flag}
            className="text-xs leading-5 text-amber-800"
            title={PROVENANCE_FLAG_COPY[flag]?.long}
          >
            {PROVENANCE_FLAG_COPY[flag]?.short ?? flag}
          </p>
        ))}
      </div>
    );
  }

  return (
    <div className={`space-y-2 ${className}`} data-testid="provenance-flags">
      {provenance.flags.map((flag) => (
        <div
          key={flag}
          className="rounded-control border border-amber-200 bg-amber-50 p-3"
        >
          <p className="text-xs font-medium text-amber-900">
            {/* An unknown key renders as itself rather than being dropped:
                an unexplained marker is a prompt to come and write the
                copy, a silently missing one is a disclosure that never
                happened. */}
            {PROVENANCE_FLAG_COPY[flag]?.short ?? flag}
          </p>
          <p className="mt-1 text-xs leading-5 text-amber-800">
            {PROVENANCE_FLAG_COPY[flag]?.long ??
              "El motor marcó una limitación de procedencia en esta serie."}
          </p>
        </div>
      ))}
    </div>
  );
}

/** The aggregate case: a reading composed from several metrics, one or more
 * of which carries a limitation.
 *
 * The decision this implements is to DISCLOSE WITHOUT EXCLUDING. The
 * reading is computed from every available metric exactly as before -- no
 * metric is dropped, no direction is re-derived, no methodology changes --
 * and the note says which of the metrics behind it carry a limitation.
 * Changing the arithmetic would require deciding what a reading built on
 * fewer metrics means, which is a methodology question and not this one. */
export function AggregateProvenanceNote({
  disclosedMetrics,
  labelFor,
  className = "",
}: {
  /** The metrics behind the reading that carry a flag. `null` or
   * `undefined` means NOT ASSESSED -- a record written before the field
   * existed -- and is never read as "none". */
  disclosedMetrics: string[] | null | undefined;
  labelFor: (metric: string) => string;
  className?: string;
}) {
  if (disclosedMetrics === null || disclosedMetrics === undefined) {
    return (
      <ProvenanceNote
        provenance={NOT_ASSESSED}
        subject="las métricas detrás de esta lectura"
        className={className}
      />
    );
  }
  if (disclosedMetrics.length === 0) return null;

  const names = disclosedMetrics.map(labelFor).join(", ");
  return (
    <p
      className={`text-xs leading-5 text-amber-800 ${className}`}
      data-testid="provenance-aggregate"
    >
      Esta lectura incluye {disclosedMetrics.length === 1 ? "una métrica" : "métricas"}{" "}
      con una limitación de procedencia informada ({names}). El cálculo no cambia:
      {" "}
      {disclosedMetrics.length === 1 ? "esa métrica sigue" : "esas métricas siguen"}{" "}
      contando igual que las demás, y la limitación se informa en lugar de excluirla.
    </p>
  );
}
