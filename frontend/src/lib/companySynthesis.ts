import type { CompanyInfo, SynthesisByPeriod, SynthesisResult } from "../types";

// The company index's data path, kept out of components/CompanyGrid.tsx so
// that file exports only components (react/only-export-components: fast
// refresh stays reliable).

// The index shows the annual read. FY is the more stable picture and the
// app's own default period; a company with no FY (only quarterly data)
// falls back to Q rather than being shown as blank.
export function pickPeriod(s: SynthesisByPeriod | null): SynthesisResult | null {
  if (!s) return null;
  return s.FY ?? s.Q ?? null;
}

/** Each company's synthesis.json, by ticker, exactly as published.
 *
 * Milestone 16.2: lifted out of the grid's effect, unchanged, so the
 * data-to-card contract can be tested without a DOM -- in particular that
 * the parsed record reaches the card as-is, with an absent
 * `disclosed_metrics` still absent rather than defaulted to anything. */
export async function loadSynthesisByTicker(
  companies: CompanyInfo[],
  fetchImpl: (url: string) => Promise<{ ok: boolean; json: () => Promise<unknown> }> = fetch,
): Promise<Record<string, SynthesisByPeriod>> {
  const entries = await Promise.all(
    companies.map(async (c) => {
      try {
        const r = await fetchImpl(`/data/${c.ticker}/synthesis.json`);
        return r.ok ? ([c.ticker, (await r.json()) as SynthesisByPeriod] as const) : null;
      } catch {
        // One unreadable file must not blank the whole grid -- that
        // company simply renders without a reading.
        return null;
      }
    }),
  );
  return Object.fromEntries(entries.filter((e) => e !== null));
}
