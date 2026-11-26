import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { AggregateProvenanceNote, ProvenanceNote } from "./ProvenanceNote";
import {
  NOT_ASSESSED,
  PROVENANCE_FLAG_COPY,
  RESTATED_VALUE_PRE_RESTATEMENT_PRICE,
  RESTATEMENT_BASIS_UNDETERMINED,
  figureProvenance,
  type FigureProvenance,
} from "../lib/provenanceFlags";

// Milestone 16.2, Step 1: the three disclosure states, RENDERED.
//
// Same approach as SnapshotCard.test.tsx: renderToStaticMarkup, no DOM, no
// new dependency. The states are told apart by their data-testid, and the
// assertions are on the text a reader would see.
//
// The property that matters most is the asymmetry between "clean" and "not
// assessed": the first renders NOTHING, the second must always render
// something. A regression that made them look alike is exactly the failure
// this component was extracted to prevent.

const A = RESTATED_VALUE_PRE_RESTATEMENT_PRICE;
const B = RESTATEMENT_BASIS_UNDETERMINED;

// renderToStaticMarkup HTML-escapes text (& < > " '). The flag copy contains
// none of those, so it can be matched verbatim in the markup.
function note(
  provenance: FigureProvenance,
  tone?: "block" | "inline",
  subject = "esta cifra",
): string {
  return renderToStaticMarkup(
    <ProvenanceNote provenance={provenance} subject={subject} tone={tone} />,
  );
}

function aggregate(disclosed: string[] | null | undefined): string {
  return renderToStaticMarkup(
    <AggregateProvenanceNote
      disclosedMetrics={disclosed}
      labelFor={(m) => m.toUpperCase()}
    />,
  );
}

describe("ProvenanceNote", () => {
  it("renders nothing for an assessed, clean figure", () => {
    expect(note({ assessed: true, flags: [] })).toBe("");
    expect(note({ assessed: true, flags: [] }, "inline")).toBe("");
  });

  it("renders the not-assessed note -- never nothing -- for NOT_ASSESSED", () => {
    for (const tone of ["block", "inline"] as const) {
      const html = note(NOT_ASSESSED, tone, "estos múltiplos");
      expect(html).not.toBe("");
      expect(html).toContain('data-testid="provenance-unassessed"');
      expect(html).toContain("no tiene registro de la procedencia de estos múltiplos");
      expect(html).not.toContain("provenance-flags");
    }
  });

  it("renders not-assessed for a row whose provenance_flags is absent", () => {
    // End to end through the lookup: the legacy row reaches the component as
    // the unassessed state, not as silence.
    const p = figureProvenance(
      [{ period_type: "FY", end: "2024-12-31" }],
      "FY",
      "2024-12-31",
    );
    expect(note(p)).toContain('data-testid="provenance-unassessed"');
  });

  it("renders a block per flag with short and long copy", () => {
    const html = note({ assessed: true, flags: [A, B] });
    expect(html).toContain('data-testid="provenance-flags"');
    expect(html).not.toContain("provenance-unassessed");
    for (const flag of [A, B]) {
      expect(html).toContain(PROVENANCE_FLAG_COPY[flag].short);
      expect(html).toContain(PROVENANCE_FLAG_COPY[flag].long);
    }
  });

  it("inline tone shows the short copy with the long copy as a title", () => {
    const html = note({ assessed: true, flags: [A] }, "inline");
    expect(html).toContain('data-testid="provenance-flags"');
    expect(html).toContain(PROVENANCE_FLAG_COPY[A].short);
    expect(html).toContain(`title="${PROVENANCE_FLAG_COPY[A].long}"`);
  });

  it("renders an unknown flag as its raw key rather than dropping it", () => {
    const unknown = "some_future_flag";
    for (const tone of ["block", "inline"] as const) {
      const html = note({ assessed: true, flags: [unknown] }, tone);
      expect(html).toContain('data-testid="provenance-flags"');
      expect(html).toContain(unknown);
    }
    expect(note({ assessed: true, flags: [unknown] })).toContain(
      "El motor marcó una limitación de procedencia en esta serie.",
    );
  });
});

describe("AggregateProvenanceNote", () => {
  it("renders 'not assessed' for null", () => {
    const html = aggregate(null);
    expect(html).toContain('data-testid="provenance-unassessed"');
    expect(html).toContain("las métricas detrás de esta lectura");
  });

  it("renders 'not assessed' for undefined", () => {
    const html = aggregate(undefined);
    expect(html).toContain('data-testid="provenance-unassessed"');
    expect(html).toContain("las métricas detrás de esta lectura");
  });

  it("renders nothing for an empty list (assessed, nothing flagged)", () => {
    expect(aggregate([])).toBe("");
  });

  it("names a single flagged metric in the singular", () => {
    const html = aggregate(["pe"]);
    expect(html).toContain('data-testid="provenance-aggregate"');
    expect(html).toContain("una métrica");
    expect(html).toContain("(PE)");
    expect(html).toContain("esa métrica sigue");
    expect(html).not.toContain("provenance-unassessed");
  });

  it("names several flagged metrics in the plural, via labelFor", () => {
    const html = aggregate(["ev_ebitda", "pe"]);
    expect(html).toContain('data-testid="provenance-aggregate"');
    expect(html).toContain("(EV_EBITDA, PE)");
    expect(html).toContain("esas métricas siguen");
  });

  it("never says the reading was recalculated or excluded a metric", () => {
    const html = aggregate(["pe"]);
    expect(html).toContain("El cálculo no cambia");
    expect(html).toContain("en lugar de excluirla");
  });
});
