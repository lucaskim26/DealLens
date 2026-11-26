import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SnapshotCard } from "./SnapshotCard";
import {
  EMPTY_MULTIPLE,
  type SnapshotWithheld,
  type ValuationSnapshot,
} from "../../lib/analysisStore";

// Milestone 16.2, Workstream 4: the three snapshot states, RENDERED.
//
// WHY THIS FILE EXISTS. Milestone 16.1 built the three states and tested
// them thoroughly at the store level -- that `buildSnapshot` puts each
// multiple on its own price, that `migrateSnapshot` never upgrades legacy
// provenance, that a refusal is a distinct shape. None of that touched the
// component. The audit's finding was precise: that the card renders the
// three distinctly was verified by READING it, not by running it, and the
// claim that "withheld never appears as missing data" rested on a return
// statement nobody had exercised.
//
// HOW IT RENDERS WITHOUT A DOM. `renderToStaticMarkup` from react-dom,
// already a dependency, produces the markup as a string. No
// @testing-library, no jsdom, nothing added to package.json -- which also
// means these tests assert on what a reader would actually SEE, the text
// and the labels, rather than on component internals.
//
// THE CENTRAL ASSERTION is negative and it is the reason for the whole
// state: a withheld snapshot must contain no em dash. "—" means "this
// company has no value for this metric", an honest absence. A refusal is a
// statement about trust. In a journal entry read six months later those two
// are not remotely the same thing.

const DASH = "—";

function render(props: Parameters<typeof SnapshotCard>[0]): string {
  return renderToStaticMarkup(<SnapshotCard {...props} />);
}

function multiple(over: Partial<ValuationSnapshot["pe"]> = {}) {
  return { ...EMPTY_MULTIPLE, ...over };
}

// Explicitly assessed clean (`provenanceFlags: []`). Since 16.2 remediation
// A, EMPTY_MULTIPLE's default is `null` -- not assessed -- so a "verified"
// fixture has to say so rather than inherit it.
const VERIFIED: ValuationSnapshot = {
  periodType: "FY",
  pe: multiple({
    value: 24.5, periodEnd: "2024-09-28", price: 227.52, priceDate: "2024-11-01",
    provenanceFlags: [],
  }),
  pb: multiple({
    value: 61.2, periodEnd: "2024-09-28", price: 227.52, priceDate: "2024-11-01",
    provenanceFlags: [],
  }),
  fcfYield: multiple({
    value: 0.0312, periodEnd: "2024-09-28", price: 227.52, priceDate: "2024-11-01",
    provenanceFlags: [],
  }),
};

const ALL_NULL: ValuationSnapshot = {
  periodType: "FY",
  pe: multiple(),
  pb: multiple(),
  fcfYield: multiple(),
};

const WITHHELD: SnapshotWithheld = {
  reason: "provenance_mismatched",
  at: "2026-11-18T10:30:00.000Z",
  engineCommit: "fb1cdf6d067d02b3963257d016cb09dae08ab4ac",
};

describe("the verified state", () => {
  it("shows each multiple's own value", () => {
    const html = render({ snapshot: VERIFIED });
    expect(html).toContain("24,5");
    expect(html).toContain("61,2");
    expect(html).toContain("3,1");
  });

  it("names all three multiples", () => {
    const html = render({ snapshot: VERIFIED });
    expect(html).toContain("P/E");
    expect(html).toContain("Precio/valor libro");
    expect(html).toContain("Rendimiento de FCF");
  });

  it("shows the period and the price behind each figure", () => {
    const html = render({ snapshot: VERIFIED });
    expect(html).toContain("227,52");
    expect(html).not.toContain("período no registrado");
    expect(html).not.toContain("precio no registrado");
  });

  it("says nothing about anything being withheld", () => {
    const html = render({ snapshot: VERIFIED });
    expect(html).not.toContain("No se congelaron");
  });

  it("does not add a legacy caveat to a per-multiple record", () => {
    const html = render({ snapshot: VERIFIED });
    expect(html).not.toContain("comparten un precio");
  });
});

describe("the all-null state", () => {
  it("shows a dash for each figure, which is the honest absence", () => {
    const html = render({ snapshot: ALL_NULL });
    expect(html.split(DASH).length - 1).toBe(3);
  });

  it("still names the three multiples, so the shape of the record is visible", () => {
    const html = render({ snapshot: ALL_NULL });
    expect(html).toContain("P/E");
    expect(html).toContain("Precio/valor libro");
    expect(html).toContain("Rendimiento de FCF");
  });

  it("reads as frozen, because it is -- there was nothing to freeze", () => {
    const html = render({ snapshot: ALL_NULL });
    expect(html).toContain("Congelados al registrar tu conclusión");
    expect(html).not.toContain("No se congelaron");
  });

  it("omits the period and price line rather than printing empty values", () => {
    const html = render({ snapshot: ALL_NULL });
    expect(html).not.toContain("período no registrado");
  });
});

describe("the withheld state", () => {
  it("NEVER renders an em dash", () => {
    // The assertion this whole state exists for.
    const html = render({ snapshot: null, withheld: WITHHELD });
    expect(html).not.toContain(DASH);
  });

  it("says plainly that the multiples were not frozen", () => {
    const html = render({ snapshot: null, withheld: WITHHELD });
    expect(html).toContain("No se congelaron los múltiplos");
  });

  it("gives the engine's own reason, not a generic failure", () => {
    const html = render({ snapshot: null, withheld: WITHHELD });
    expect(html).toContain(
      "el registro de procedencia no coincidía con la versión del motor",
    );
  });

  it("gives a different reason for each refusal", () => {
    const reasons: SnapshotWithheld["reason"][] = [
      "provenance_unknown",
      "provenance_incomplete",
      "provenance_incompatible",
      "provenance_mismatched",
      "provenance_stale_by_validation",
    ];
    const bodies = reasons.map(
      (reason) => render({ snapshot: null, withheld: { ...WITHHELD, reason } }),
    );
    expect(new Set(bodies).size).toBe(reasons.length);
  });

  it("records which engine the data claimed", () => {
    const html = render({ snapshot: null, withheld: WITHHELD });
    expect(html).toContain("fb1cdf6d067d");
  });

  it("says the rest of the analysis was saved", () => {
    // Decision D1 in the reader's own words: a publication problem they did
    // not cause must not read as their work being lost.
    const html = render({ snapshot: null, withheld: WITHHELD });
    expect(html).toContain("tu tesis se guardaron");
    expect(html).toContain("solo a los múltiplos");
  });

  it("names none of the three multiples, because none was recorded", () => {
    const html = render({ snapshot: null, withheld: WITHHELD });
    expect(html).not.toContain("Precio/valor libro");
    expect(html).not.toContain("Rendimiento de FCF");
  });

  it("takes precedence over a snapshot that is somehow also present", () => {
    // A refusal is the stronger statement. If a record carries both, the
    // refusal must win -- showing the figures would present as verified the
    // very numbers the refusal exists to withhold.
    const html = render({ snapshot: VERIFIED, withheld: WITHHELD });
    expect(html).toContain("No se congelaron los múltiplos");
    expect(html).not.toContain("24,5");
  });
});

describe("the three states are distinguishable", () => {
  it("renders three different documents", () => {
    const states = [
      render({ snapshot: VERIFIED }),
      render({ snapshot: ALL_NULL }),
      render({ snapshot: null, withheld: WITHHELD }),
    ];
    expect(new Set(states).size).toBe(3);
  });

  it("separates a refusal from an absence of data", () => {
    const withheld = render({ snapshot: null, withheld: WITHHELD });
    const absent = render({ snapshot: ALL_NULL });
    expect(absent).toContain(DASH);
    expect(withheld).not.toContain(DASH);
  });

  it("separates both from the not-yet-concluded state", () => {
    const empty = render({ snapshot: null });
    expect(empty).toContain("Cuando registres tu conclusión");
    expect(empty).not.toContain(DASH);
    expect(empty).not.toContain("No se congelaron");
  });

  it("gives every state the same heading, so the card is recognisable", () => {
    for (const html of [
      render({ snapshot: VERIFIED }),
      render({ snapshot: ALL_NULL }),
      render({ snapshot: null }),
      render({ snapshot: null, withheld: WITHHELD }),
    ]) {
      expect(html).toContain("Los números de ese día");
    }
  });
});

describe("provenance inside a frozen snapshot", () => {
  it("shows a flag frozen onto one multiple", () => {
    const html = render({
      snapshot: {
        ...VERIFIED,
        pe: multiple({
          value: 24.5, periodEnd: "2024-09-28", price: 227.52,
          priceDate: "2024-11-01",
          provenanceFlags: ["restated_value_pre_restatement_price"],
        }),
      },
    });
    expect(html).toContain("Cifra corregida después");
  });

  it("flags only the multiple that carries it", () => {
    const html = render({
      snapshot: {
        ...VERIFIED,
        pe: multiple({
          value: 24.5, periodEnd: "2024-09-28", price: 227.52,
          priceDate: "2024-11-01",
          provenanceFlags: ["restated_value_pre_restatement_price"],
        }),
      },
    });
    expect(html.split("Cifra corregida después").length - 1).toBe(1);
  });

  it("renders an unknown flag key rather than dropping it", () => {
    const html = render({
      snapshot: {
        ...VERIFIED,
        pe: multiple({
          value: 24.5, periodEnd: "2024-09-28", price: 227.52,
          priceDate: "2024-11-01", provenanceFlags: ["some_future_flag"],
        }),
      },
    });
    expect(html).toContain("some_future_flag");
  });

  it("says a legacy record's provenance was not recorded, never that it is clean", () => {
    const html = render({
      snapshot: { ...VERIFIED, legacyFlatProvenance: true },
    });
    expect(html).toContain("Procedencia por múltiplo no registrada");
    expect(html).toContain("comparten un precio");
    expect(html).not.toContain("verificada");
  });
});
