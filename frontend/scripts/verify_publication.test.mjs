import { createHash } from "node:crypto";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { engineCommitAt, verify } from "./verify_publication.mjs";

// Milestone 16.1, S4b. This verifier can block every deploy, so the
// PASSING case is tested as carefully as the failures: a check that fails
// on a healthy tree is an outage, not a safeguard.

const COMMIT = "f".repeat(40);
const OTHER = "0".repeat(40);
const SCHEMA = 1;

let dir;

function sha256(text) {
  return createHash("sha256").update(Buffer.from(text)).digest("hex");
}

/** A consistent one-company publication, as sync_data.py would write it. */
function publish({
  commit = COMMIT,
  dirty = false,
  schema = SCHEMA,
  manifestSchema = SCHEMA,
  stalePriceOutputs = 0,
  present = true,
  includeInCompanies = true,
  includeManifest = true,
} = {}) {
  const tickerDir = join(dir, "MELI");
  mkdirSync(tickerDir, { recursive: true });

  const valuation = JSON.stringify({ pe_ratio: [] }, null, 2);
  writeFileSync(join(tickerDir, "valuation.json"), valuation);

  if (includeManifest) {
    writeFileSync(
      join(tickerDir, "manifest.json"),
      JSON.stringify(
        {
          schema: manifestSchema,
          ticker: "MELI",
          generated_at: "2026-11-18T00:00:00+00:00",
          engine: { commit, dirty },
          validation: { stale_price_outputs: stalePriceOutputs },
          artifacts: [
            { name: "valuation.json", sha256: sha256(valuation), bytes: valuation.length },
          ],
        },
        null,
        2,
      ),
    );
  }

  writeFileSync(
    join(dir, "publication.json"),
    JSON.stringify(
      {
        schema,
        published_at: "2026-11-18T00:00:00+00:00",
        engine: { commit, dirty },
        tickers: [{ ticker: "MELI", present, manifest_sha256: "a".repeat(64) }],
      },
      null,
      2,
    ),
  );

  writeFileSync(
    join(dir, "companies.json"),
    JSON.stringify(
      includeInCompanies ? [{ ticker: "MELI", name: "MercadoLibre", cik: 1099590 }] : [],
      null,
      2,
    ),
  );
}

beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), "deallens-verify-"));
});

afterEach(() => {
  rmSync(dir, { recursive: true, force: true });
});

describe("verify_publication", () => {
  it("PASSES on a consistent tree", () => {
    publish();
    expect(verify({ dataDir: dir, expectedCommit: COMMIT })).toEqual([]);
  });

  it("fails when the publication record is missing", () => {
    mkdirSync(join(dir, "MELI"), { recursive: true });
    const problems = verify({ dataDir: dir, expectedCommit: COMMIT });
    expect(problems).toHaveLength(1);
    expect(problems[0]).toContain("publication.json is missing");
  });

  it("fails when the data directory does not exist", () => {
    const problems = verify({ dataDir: join(dir, "nope"), expectedCommit: COMMIT });
    expect(problems[0]).toContain("does not exist");
  });

  it("fails when an artifact's content does not match its manifest", () => {
    publish();
    writeFileSync(join(dir, "MELI", "valuation.json"), JSON.stringify({ pe_ratio: [1] }));
    const problems = verify({ dataDir: dir, expectedCommit: COMMIT });
    expect(problems.some((p) => p.includes("does not match the manifest"))).toBe(true);
  });

  it("fails when the engine commit differs from the build", () => {
    publish({ commit: OTHER });
    const problems = verify({ dataDir: dir, expectedCommit: COMMIT });
    expect(problems.some((p) => p.includes("but this build is"))).toBe(true);
  });

  it("fails when a company served is absent from the publication record", () => {
    // The partial-publication case: companies.json is rebuilt from
    // whatever is on disk, so it looks complete even when the tree is not.
    publish({ present: false });
    const problems = verify({ dataDir: dir, expectedCommit: COMMIT });
    expect(problems.some((p) => p.includes("records it as not stamped"))).toBe(true);
  });

  it("fails when a company is stamped but not served", () => {
    publish({ includeInCompanies: false });
    const problems = verify({ dataDir: dir, expectedCommit: COMMIT });
    expect(problems.some((p) => p.includes("not served in companies.json"))).toBe(true);
  });

  it("fails when a company has no manifest", () => {
    publish({ includeManifest: false });
    const problems = verify({ dataDir: dir, expectedCommit: COMMIT });
    expect(problems.some((p) => p.includes("manifest.json is missing"))).toBe(true);
  });

  it("refuses an unknown publication schema rather than parsing it partially", () => {
    publish({ schema: 99 });
    const problems = verify({ dataDir: dir, expectedCommit: COMMIT });
    expect(problems).toHaveLength(1);
    expect(problems[0]).toContain("Refusing rather than guessing");
  });

  it("refuses an unknown manifest schema", () => {
    publish({ manifestSchema: 99 });
    const problems = verify({ dataDir: dir, expectedCommit: COMMIT });
    expect(problems.some((p) => p.includes("expected 1"))).toBe(true);
  });

  it("fails when the data came from a dirty tree", () => {
    publish({ dirty: true });
    const problems = verify({ dataDir: dir, expectedCommit: COMMIT });
    expect(problems.some((p) => p.includes("dirty tree"))).toBe(true);
  });

  it("fails when the engine's own validator rejected outputs", () => {
    publish({ stalePriceOutputs: 267 });
    const problems = verify({ dataDir: dir, expectedCommit: COMMIT });
    expect(problems.some((p) => p.includes("the guard did not run"))).toBe(true);
  });

  it("fails when a file on disk is not recorded in the manifest", () => {
    publish();
    writeFileSync(join(dir, "MELI", "surprise.json"), "{}");
    const problems = verify({ dataDir: dir, expectedCommit: COMMIT });
    expect(problems.some((p) => p.includes("not recorded in the manifest"))).toBe(true);
  });

  it("fails when a recorded artifact is missing from disk", () => {
    publish();
    rmSync(join(dir, "MELI", "valuation.json"));
    const problems = verify({ dataDir: dir, expectedCommit: COMMIT });
    expect(problems.some((p) => p.includes("missing on disk"))).toBe(true);
  });

  it("does not demand a commit match when the build has no commit", () => {
    // An exported tarball has no git history, and no expectation cannot
    // contradict anything.
    publish({ commit: OTHER });
    expect(verify({ dataDir: dir, expectedCommit: null })).toEqual([]);
  });

  it("reports every problem at once rather than the first", () => {
    publish({ commit: OTHER, stalePriceOutputs: 5 });
    const problems = verify({ dataDir: dir, expectedCommit: COMMIT });
    expect(problems.length).toBeGreaterThan(1);
  });
});

describe("engineCommitAt", () => {
  it("names a commit, not HEAD-by-definition, so committing data cannot break the match", () => {
    const commit = engineCommitAt();
    // In this repository git answers; a tarball or a shallow clone without
    // the engine commit yields null, which verify() treats as no expectation.
    if (commit !== null) expect(commit).toMatch(/^[0-9a-f]{40}$/);
  });

  it("is null, never a guess, where git cannot answer", () => {
    const empty = mkdtempSync(join(tmpdir(), "deallens-nogit-"));
    try {
      expect(engineCommitAt(empty)).toBeNull();
    } finally {
      rmSync(empty, { recursive: true, force: true });
    }
  });
});
