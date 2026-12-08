#!/usr/bin/env node
// Milestone 16.1, S4b: refuse to build a bundle whose data cannot be
// vouched for.
//
// WHY THIS IS THE REAL GUARANTEE.
//
// The frontend reports provenance honestly at runtime, but a report is not
// a guarantee: a reader can ignore a banner, and a banner cannot stop a
// deploy. This can. It runs as the first step of `npm run build`, which is
// what Vercel executes, so a published tree that is stale, partial or
// tampered with fails the build instead of reaching anybody.
//
// It also does the work the browser deliberately does not: re-hashing every
// artifact. Hashing ~5 MB of JSON is free in Node and would cost the page,
// so verification lives here and the browser only compares commits.
//
// WHAT IT CHECKS
//   1. publication.json exists and declares a schema we know.
//   2. Every company in companies.json is covered by it, and vice versa --
//      which is what catches a PARTIAL publication. Each synced ticker's
//      own manifest is internally consistent even when the tree holds two
//      vintages, so only the root record can show one is missing.
//   3. Every artifact's sha256 matches its manifest.
//   4. Every manifest's engine commit matches the commit being built.
//   5. No manifest reports outputs its own validator rejected.
//
// THE OVERRIDE. --allow-unverified exists so a human can ship in an
// emergency and knows they did. Nothing in this repository passes it: not
// package.json, not CI. A build that needs it is a build someone chose.

import { createHash } from "node:crypto";
import { execSync } from "node:child_process";
import { readFileSync, existsSync, readdirSync, statSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, "..", "..");
const DATA = join(REPO, "frontend", "public", "data");

const MANIFEST_SCHEMA = 1;
const MANIFEST_FILE = "manifest.json";
const PUBLICATION_FILE = "publication.json";
const COMPANIES_FILE = "companies.json";

function readJson(path) {
  return JSON.parse(readFileSync(path, "utf8"));
}

function sha256(path) {
  return createHash("sha256").update(readFileSync(path)).digest("hex");
}

// The trees the pipeline writes (src/provenance.py GENERATED_TREES).
const GENERATED_TREES = ["data", "frontend/public/data"];

/** The last commit that changed ENGINE code -- anything outside the
 * generated trees. Not HEAD: committing the published data necessarily
 * makes a new HEAD, so "data commit === HEAD" could never hold for a
 * build of a commit that contains its own data. A later commit that only
 * touches the generated trees leaves the engine, and this value, as is. */
export function engineCommitAt(repo = REPO) {
  try {
    const excludes = GENERATED_TREES.map((t) => `":(exclude)${t}"`).join(" ");
    const out = execSync(`git log -1 --format=%H -- . ${excludes}`, {
      cwd: repo,
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
    }).trim();
    return out || null; // shallow clone without that commit: unknown
  } catch {
    return null;
  }
}

function buildCommit() {
  return engineCommitAt();
}

/** Collected rather than thrown one at a time: a reviewer should see every
 * problem at once, not fix one and rerun to find the next. */
export function verify({ dataDir = DATA, expectedCommit = buildCommit() } = {}) {
  const problems = [];

  if (!existsSync(dataDir)) {
    return [`${dataDir} does not exist -- nothing to publish`];
  }

  const publicationPath = join(dataDir, PUBLICATION_FILE);
  if (!existsSync(publicationPath)) {
    return [
      `${PUBLICATION_FILE} is missing. The published data carries no record of ` +
        `what produced it, which is the condition this check exists to prevent. ` +
        `Run sync_data.py to stamp it.`,
    ];
  }

  let publication;
  try {
    publication = readJson(publicationPath);
  } catch (error) {
    return [`${PUBLICATION_FILE} is not readable JSON: ${error.message}`];
  }

  if (publication.schema !== MANIFEST_SCHEMA) {
    // No partial parse: a newer schema may have changed what a familiar
    // field means.
    return [
      `${PUBLICATION_FILE} declares schema ${publication.schema}, but this ` +
        `verifier understands ${MANIFEST_SCHEMA}. Refusing rather than guessing.`,
    ];
  }

  const stamped = new Map(
    (publication.tickers ?? []).map((row) => [row.ticker, row]),
  );

  // Cross-check against companies.json, which sync_data.py rebuilds from
  // whatever happens to be on disk -- so it looks complete even when the
  // tree is half-synced.
  const companiesPath = join(dataDir, COMPANIES_FILE);
  const served = existsSync(companiesPath)
    ? readJson(companiesPath).map((c) => c.ticker)
    : [];
  for (const ticker of served) {
    const row = stamped.get(ticker);
    if (row === undefined) {
      problems.push(
        `${ticker} is served in ${COMPANIES_FILE} but absent from ${PUBLICATION_FILE} ` +
          `-- the published tree may hold more than one vintage`,
      );
    } else if (row.present !== true) {
      problems.push(
        `${ticker} is served in ${COMPANIES_FILE} but ${PUBLICATION_FILE} records ` +
          `it as not stamped`,
      );
    }
  }
  for (const [ticker, row] of stamped) {
    if (row.present === true && !served.includes(ticker)) {
      problems.push(
        `${ticker} is stamped in ${PUBLICATION_FILE} but not served in ${COMPANIES_FILE}`,
      );
    }
  }

  for (const ticker of served) {
    const tickerDir = join(dataDir, ticker);
    const manifestPath = join(tickerDir, MANIFEST_FILE);
    if (!existsSync(manifestPath)) {
      problems.push(`${ticker}: ${MANIFEST_FILE} is missing`);
      continue;
    }

    let manifest;
    try {
      manifest = readJson(manifestPath);
    } catch (error) {
      problems.push(`${ticker}: ${MANIFEST_FILE} is not readable JSON: ${error.message}`);
      continue;
    }

    if (manifest.schema !== MANIFEST_SCHEMA) {
      problems.push(
        `${ticker}: manifest declares schema ${manifest.schema}, expected ${MANIFEST_SCHEMA}`,
      );
      continue;
    }

    const publishedCommit = manifest.engine?.commit ?? null;
    if (publishedCommit === null) {
      problems.push(
        `${ticker}: the manifest records no engine commit, so what produced ` +
          `these figures cannot be established`,
      );
    } else if (manifest.engine?.dirty === true) {
      problems.push(
        `${ticker}: generated from a dirty tree (${publishedCommit.slice(0, 12)}), ` +
          `so the commit does not describe the code that ran`,
      );
    } else if (expectedCommit !== null && publishedCommit !== expectedCommit) {
      problems.push(
        `${ticker}: generated by ${publishedCommit.slice(0, 12)} but this build is ` +
          `${expectedCommit.slice(0, 12)}. Regenerate and re-sync, or build the ` +
          `commit that produced the data.`,
      );
    }

    const rejected = manifest.validation?.stale_price_outputs ?? 0;
    if (rejected > 0) {
      problems.push(
        `${ticker}: ${rejected} valuation output(s) are priced beyond the engine's ` +
          `own staleness threshold. That should be impossible -- valuation.py refuses ` +
          `them before emitting -- so the guard did not run.`,
      );
    }

    // Hashes: the work the browser does not do.
    const recorded = new Map(
      (manifest.artifacts ?? []).map((a) => [a.name, a.sha256]),
    );
    for (const [name, digest] of recorded) {
      const path = join(tickerDir, name);
      if (!existsSync(path)) {
        problems.push(`${ticker}/${name}: recorded in the manifest but missing on disk`);
        continue;
      }
      const actual = sha256(path);
      if (actual !== digest) {
        problems.push(
          `${ticker}/${name}: content does not match the manifest ` +
            `(recorded ${digest.slice(0, 12)}, found ${actual.slice(0, 12)})`,
        );
      }
    }
    for (const entry of readdirSync(tickerDir)) {
      const path = join(tickerDir, entry);
      if (!statSync(path).isFile() || entry === MANIFEST_FILE) continue;
      if (!recorded.has(entry)) {
        // An unrecorded file in a tree that is supposed to be exactly what
        // was generated is unaccounted-for state.
        problems.push(`${ticker}/${entry}: present on disk but not recorded in the manifest`);
      }
    }
  }

  return problems;
}

function main(argv) {
  const allowUnverified = argv.includes("--allow-unverified");
  const problems = verify();

  if (problems.length === 0) {
    console.log("publication verified: data, manifests and build commit agree");
    return 0;
  }

  console.error(`\npublication verification found ${problems.length} problem(s):\n`);
  for (const problem of problems.slice(0, 60)) console.error(`  - ${problem}`);
  if (problems.length > 60) console.error(`  ... and ${problems.length - 60} more`);

  if (allowUnverified) {
    console.error(
      "\n--allow-unverified was passed: continuing anyway. The data being " +
        "published has NOT been verified.\n",
    );
    return 0;
  }

  console.error(
    "\nRefusing to build. The published data and this build do not agree, and " +
      "shipping them together would present stale or unverified figures as " +
      "current -- the defect this check exists to prevent.\n" +
      "Regenerate and re-sync, or pass --allow-unverified if you have decided " +
      "to ship anyway.\n",
  );
  return 1;
}

// Only act when run directly, so tests can import `verify`.
if (process.argv[1] && resolve(process.argv[1]) === resolve(fileURLToPath(import.meta.url))) {
  process.exit(main(process.argv.slice(2)));
}
