import type {
  MultipleSnapshot,
  SnapshotWithheld,
  ValuationSnapshot,
} from "../../lib/analysisStore";
import {
  formatDate,
  formatRatioAsMultiple,
  formatRatioAsPercent,
} from "../../lib/format";
import { PROVENANCE_FLAG_COPY } from "../../lib/provenanceFlags";

// Milestone 16.0 step 4, revised in 16.1: the multiples, frozen.
//
// Six months from now the live P/E will have moved, and a thesis shown
// against today's numbers is unreadable as a record of a decision -- you
// cannot tell whether you were right, only whether you are right now. So
// the snapshot is written once and never recomputed.
//
// THREE STATES, AND THEY MUST NOT LOOK ALIKE:
//
//   frozen     the multiples, each with ITS OWN price and period
//   withheld   a conclusion recorded while provenance was unverified; the
//              numbers were deliberately NOT frozen
//   empty      no conclusion yet, so nothing to freeze
//
// A withheld snapshot must never render as "—". That dash means "this
// company has no value for this metric", which is an honest absence; a
// refusal is a statement about trust. Collapsing the two would reproduce,
// in the journal, exactly the confusion this milestone exists to remove.

const WITHHELD_COPY: Record<SnapshotWithheld["reason"], string> = {
  provenance_unknown:
    "los datos publicados no traían un registro de procedencia, así que no se pudo verificar qué motor los generó",
  provenance_incomplete:
    "la publicación no incluía el registro de procedencia de esta empresa",
  provenance_incompatible:
    "el registro de procedencia venía en una versión que esta app no sabe leer",
  provenance_mismatched:
    "el registro de procedencia no coincidía con la versión del motor de esta app",
  provenance_stale_by_validation:
    "la validación del propio motor había rechazado parte de las cifras de valuación",
};

function Figure({
  label,
  multiple,
  format,
  legacy,
}: {
  label: string;
  multiple: MultipleSnapshot;
  format: (value: number) => string;
  legacy: boolean;
}) {
  const flags = multiple.provenanceFlags;
  return (
    <div>
      <p className="eyebrow">{label}</p>
      <p className="figure mt-0.5 text-base font-semibold">
        {multiple.value === null ? "—" : format(multiple.value)}
      </p>
      {multiple.value !== null && (
        <p className="mt-0.5 text-xs leading-5 text-slate-500">
          {multiple.periodEnd ? formatDate(multiple.periodEnd) : "período no registrado"}
          {multiple.price !== null && multiple.priceDate
            ? ` · $${multiple.price.toFixed(2).replace(".", ",")} del ${formatDate(multiple.priceDate)}`
            : " · precio no registrado"}
        </p>
      )}
      {(flags ?? []).map((flag) => (
        <p
          key={flag}
          className="mt-1 text-xs leading-5 text-amber-700"
          data-testid="snapshot-provenance-flag"
        >
          {PROVENANCE_FLAG_COPY[flag]?.short ?? flag}
        </p>
      ))}
      {multiple.value !== null && legacy && (flags === null || flags.length === 0) ? (
        <p
          className="mt-1 text-xs leading-5 text-slate-500"
          data-testid="snapshot-provenance-unassessed"
        >
          Procedencia por múltiplo no registrada en este análisis.
        </p>
      ) : multiple.value !== null && flags === null ? (
        // Milestone 16.2 remediation A. A figure frozen without a
        // provenance record. Said in words, because rendering it with the
        // silence of an assessed-clean figure would be the journal claiming
        // a check that never ran.
        <p
          className="mt-1 text-xs leading-5 text-slate-500"
          data-testid="snapshot-provenance-unassessed"
        >
          Procedencia no evaluada cuando se congeló esta cifra.
        </p>
      ) : null}
    </div>
  );
}

export function SnapshotCard({
  snapshot,
  withheld,
}: {
  snapshot: ValuationSnapshot | null;
  withheld?: SnapshotWithheld | null;
}) {
  // A refusal is reported before an absence, because it is the stronger
  // statement: there WAS a conclusion, and the numbers were not trusted.
  if (withheld) {
    return (
      <div className="card p-5">
        <h2 className="text-base font-semibold text-slate-900">
          Los números de ese día
        </h2>
        <p className="mt-1.5 text-sm leading-6 text-amber-700">
          No se congelaron los múltiplos de este análisis.
        </p>
        <p className="mt-2 text-sm leading-6 text-slate-600">
          Cuando registraste tu conclusión{" "}
          {withheld.at ? `el ${formatDate(withheld.at.slice(0, 10))} ` : ""}
          {WITHHELD_COPY[withheld.reason]}. DealLens prefiere no guardar una
          cifra que no puede respaldar antes que guardarla y que más adelante
          parezca verificada.
        </p>
        {withheld.engineCommit && (
          <p className="mt-2 text-xs leading-5 text-slate-500">
            Motor declarado por los datos:{" "}
            <span className="figure">{withheld.engineCommit.slice(0, 12)}</span>
          </p>
        )}
        <p className="mt-3 text-xs leading-5 text-slate-500">
          Tu evaluación de cada dimensión, tus notas y tu tesis se guardaron
          igual. Esto afecta solo a los múltiplos.
        </p>
      </div>
    );
  }

  if (!snapshot) {
    return (
      <div className="card p-5">
        <h2 className="text-base font-semibold text-slate-900">
          Los números de ese día
        </h2>
        <p className="mt-1.5 text-sm leading-6 text-slate-600">
          Cuando registres tu conclusión, DealLens congela acá el precio y los
          múltiplos de ese momento. No se vuelven a calcular: son lo que sabías
          cuando decidiste.
        </p>
      </div>
    );
  }

  const legacy = snapshot.legacyFlatProvenance === true;

  return (
    <div className="card p-5">
      <h2 className="text-base font-semibold text-slate-900">
        Los números de ese día
      </h2>
      <p className="mt-1.5 text-sm leading-6 text-slate-600">
        Congelados al registrar tu conclusión. Cada múltiplo se muestra con el
        período y el precio con los que fue calculado.
      </p>

      <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
        <Figure
          label="P/E"
          multiple={snapshot.pe}
          format={formatRatioAsMultiple}
          legacy={legacy}
        />
        <Figure
          label="Precio/valor libro"
          multiple={snapshot.pb}
          format={formatRatioAsMultiple}
          legacy={legacy}
        />
        <Figure
          label="Rendimiento de FCF"
          multiple={snapshot.fcfYield}
          format={formatRatioAsPercent}
          legacy={legacy}
        />
      </div>

      {legacy && (
        <p className="mt-4 border-t border-slate-200 pt-3 text-xs leading-5 text-slate-500">
          Este análisis se guardó antes de que DealLens registrara la
          procedencia de cada múltiplo por separado. Los tres comparten un
          precio porque era lo único que se guardaba, no porque se haya
          verificado que coincidían.
        </p>
      )}
    </div>
  );
}
