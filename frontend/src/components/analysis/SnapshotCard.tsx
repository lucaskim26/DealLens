import type { ValuationSnapshot } from "../../lib/analysisStore";
import {
  formatDate,
  formatRatioAsMultiple,
  formatRatioAsPercent,
} from "../../lib/format";

// Milestone 16.0 step 4: the multiples, frozen.
//
// This is the piece that makes a journal worth keeping. Six months from now
// the live P/E will have moved, and a thesis shown against today's numbers
// is unreadable as a record of a decision -- you cannot tell whether you were
// right, only whether you are right now. So the snapshot is written once,
// when the conclusion is recorded, and never recomputed.
//
// A missing value prints as "—", never as 0 or as a gap quietly skipped: an
// absent multiple is itself part of what the reader knew at the time.

function Figure({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="eyebrow">{label}</p>
      <p className="figure mt-0.5 text-base font-semibold">{value}</p>
    </div>
  );
}

export function SnapshotCard({
  snapshot,
}: {
  snapshot: ValuationSnapshot | null;
}) {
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

  return (
    <div className="card p-5">
      <h2 className="text-base font-semibold text-slate-900">
        Los números de ese día
      </h2>
      <p className="mt-1.5 text-sm leading-6 text-slate-600">
        Congelados al registrar tu conclusión
        {snapshot.priceDate
          ? `, con el cierre del ${formatDate(snapshot.priceDate)}`
          : ""}
        .
        {snapshot.periodEnd &&
          ` Período de referencia: ${
            snapshot.periodType === "FY" ? "ejercicio" : "trimestre"
          } cerrado el ${formatDate(snapshot.periodEnd)}.`}
      </p>

      <div className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Figure
          label="Precio"
          value={
            snapshot.price === null
              ? "—"
              : `$${snapshot.price.toFixed(2).replace(".", ",")}`
          }
        />
        <Figure
          label="P/E"
          value={
            snapshot.peRatio === null
              ? "—"
              : formatRatioAsMultiple(snapshot.peRatio)
          }
        />
        <Figure
          label="Precio/valor libro"
          value={
            snapshot.pbRatio === null
              ? "—"
              : formatRatioAsMultiple(snapshot.pbRatio)
          }
        />
        <Figure
          label="Rendimiento de FCF"
          value={
            snapshot.fcfYield === null
              ? "—"
              : formatRatioAsPercent(snapshot.fcfYield)
          }
        />
      </div>
    </div>
  );
}
