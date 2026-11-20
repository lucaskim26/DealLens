import type { SnapshotWithheldReason } from "./analysisStore";

// Milestone 16.1, decision D1: can these valuation figures be presented as
// verified, and if not, exactly why not?
//
// THE DEFECT THIS READS AGAINST. The published artifacts were generated six
// weeks before the engine that was shipped to read them, and roughly one
// valuation output in five was withdrawn, revalued or stale-priced by that
// newer engine. Nothing in the data said so. sync_data.py now writes a
// publication record; this is the half that refuses to pretend when the
// record is absent, partial, newer than we understand, or about a different
// build.
//
// WHAT IS GATED, AND WHAT IS NOT. Only the valuation figures and the frozen
// snapshot. Research is never blocked: company data, series, assessments,
// notes and the thesis all work in every state below. Suppressing
// fundamentals on a missing manifest would take the whole app down on any
// deploy published before this milestone -- the failure
// DealLensDataContext's own comments warn about -- and would punish the
// reader for a publication problem they did not cause.
//
// THE DIVISION OF LABOUR WITH THE BUILD. Hashes are verified at build time
// by scripts/verify_publication.mjs, in Node, where hashing ~5 MB of JSON is
// free. The browser does NOT re-hash: it compares the record's engine commit
// against the commit this bundle was built from, and checks that the record
// covers this company. That split is deliberate -- the build is the
// guarantee, the browser is the honest report.

export const MANIFEST_SCHEMA = 1;

export type ProvenanceStatus =
  | "ok"
  | "unknown"
  | "incomplete"
  | "incompatible"
  | "mismatched"
  | "stale_by_validation";

export interface PublicationRecord {
  schema?: number;
  published_at?: string;
  engine?: { commit?: string | null; dirty?: boolean };
  tickers?: {
    ticker: string;
    present?: boolean;
    manifest_sha256?: string | null;
    engine_commit?: string | null;
    generated_at?: string | null;
  }[];
}

export interface TickerManifest {
  schema?: number;
  ticker?: string;
  generated_at?: string;
  engine?: { commit?: string | null; dirty?: boolean };
  validation?: {
    stale_price_outputs?: number;
    duplicate_period_keys?: number;
    provenance_flagged_outputs?: number;
  };
}

export interface Provenance {
  status: ProvenanceStatus;
  /** True only for "ok". Every other state refuses the snapshot. */
  mayFreezeSnapshot: boolean;
  /** True only for "ok". Live multiples are suppressed otherwise. */
  mayPresentMultiples: boolean;
  /** What the data claims produced it, when it claims anything. */
  publishedCommit: string | null;
  /** What this bundle was built from. */
  expectedCommit: string | null;
  generatedAt: string | null;
  /** Set for stale_by_validation: how many outputs the engine's own
   * validator rejected. Non-zero should be impossible, which is why it is
   * surfaced rather than assumed. */
  rejectedOutputs: number | null;
}

/** The withheld reason that corresponds to a status. "ok" has none, which
 * the type makes explicit rather than leaving to a caller to remember. */
export function withheldReasonFor(
  status: Exclude<ProvenanceStatus, "ok">,
): SnapshotWithheldReason {
  switch (status) {
    case "unknown":
      return "provenance_unknown";
    case "incomplete":
      return "provenance_incomplete";
    case "incompatible":
      return "provenance_incompatible";
    case "mismatched":
      return "provenance_mismatched";
    case "stale_by_validation":
      return "provenance_stale_by_validation";
  }
}

function refuse(
  status: Exclude<ProvenanceStatus, "ok">,
  extra: Partial<Provenance> = {},
): Provenance {
  return {
    status,
    mayFreezeSnapshot: false,
    mayPresentMultiples: false,
    publishedCommit: null,
    expectedCommit: null,
    generatedAt: null,
    rejectedOutputs: null,
    ...extra,
  };
}

/**
 * Read the provenance of one company's published artifacts.
 *
 * `record` and `manifest` are null when the fetch found nothing, which is
 * the ordinary case for any deploy published before this milestone -- hence
 * "unknown" rather than an error.
 *
 * `expectedCommit` is the commit this bundle was built from, injected at
 * build time. It is null in a dev server that has no git information, and a
 * null expectation cannot contradict anything, so it does not by itself
 * make the data mismatched.
 */
export function readProvenance({
  ticker,
  record,
  manifest,
  expectedCommit,
}: {
  ticker: string;
  record: PublicationRecord | null;
  manifest: TickerManifest | null;
  expectedCommit: string | null;
}): Provenance {
  if (record === null || manifest === null) return refuse("unknown");

  // A newer schema may have changed the meaning of a field that still looks
  // familiar, so there is no partial parse: refuse the whole record.
  if (record.schema !== MANIFEST_SCHEMA || manifest.schema !== MANIFEST_SCHEMA) {
    return refuse("incompatible");
  }

  const row = (record.tickers ?? []).find((t) => t.ticker === ticker);
  if (row === undefined || row.present !== true) {
    // The company is not covered by the publication, even though its own
    // manifest may be internally consistent. This is the partial-publication
    // case: per-ticker records cannot detect it, only the root one can.
    return refuse("incomplete");
  }

  const publishedCommit = manifest.engine?.commit ?? null;
  const generatedAt = manifest.generated_at ?? null;

  if (publishedCommit === null || manifest.engine?.dirty === true) {
    // No commit, or a commit that cannot describe the code that ran.
    return refuse("unknown", { generatedAt });
  }

  if (expectedCommit !== null && publishedCommit !== expectedCommit) {
    return refuse("mismatched", { publishedCommit, expectedCommit, generatedAt });
  }

  const rejected = manifest.validation?.stale_price_outputs ?? 0;
  if (rejected > 0) {
    // src/valuation.py refuses a stale price before emitting, so a non-zero
    // count means that guard did not run. That is a bug in the run, not a
    // property of the data, and the figures must not be presented.
    return refuse("stale_by_validation", {
      publishedCommit,
      expectedCommit,
      generatedAt,
      rejectedOutputs: rejected,
    });
  }

  return {
    status: "ok",
    mayFreezeSnapshot: true,
    mayPresentMultiples: true,
    publishedCommit,
    expectedCommit,
    generatedAt,
    rejectedOutputs: 0,
  };
}

/** The commit this bundle was built from, or null when the build could not
 * determine one. Defined by vite.config.ts. */
export function expectedCommit(): string | null {
  const injected = (globalThis as { __DEALLENS_ENGINE_COMMIT__?: string })
    .__DEALLENS_ENGINE_COMMIT__;
  return injected && injected !== "unknown" ? injected : null;
}
