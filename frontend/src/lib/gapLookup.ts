import type { EvidenceGap, GapsByStage } from "../types";

// Milestone 16.1, S5: why does this dimension have no reading for this
// period?
//
// The engine has recorded a structured reason for every refusal since
// Milestone 12.1 -- 1,476 of them across the current universe -- but
// sync_data.py never published them, so the evidence-quality badge could
// name WHICH periods were missing and not WHY. It said so, in as many
// words. This is the lookup that closes that, and the discipline it keeps
// is the whole point:
//
//   A REASON IS SHOWN ONLY WHEN THE ENGINE RECORDED ONE FOR THAT EXACT
//   PERIOD. Never a nearby period, never a different metric, never an
//   inference from the reason_code vocabulary.
//
// That matters because a missing period frequently has NO recorded reason.
// A dimension's period universe is the union of its metrics' periods, so a
// period can be missing from the dimension simply because another of its
// series covers it -- balance-sheet metrics arrive as instant-FY/instant-Q
// and do not share an income-statement series' periods. Nothing refused
// anything there; there is no gap to find. Offering a neighbouring reason
// would be inventing one.

/** The join key: exactly what src/models.py's EvidenceGap carries, and the
 * same triple sync_data.derivation_key uses. All three parts are required
 * -- a metric-only fallback would match the wrong period confidently. */
function key(metric: string, periodType: string, end: string): string {
  return `${metric}|${periodType}|${end}`;
}

export interface GapIndex {
  /** A period-level reason, or undefined when none was recorded. */
  forPeriod(metric: string, periodType: "FY" | "Q", end: string): EvidenceGap | undefined;
  /** Reasons that describe a whole period type rather than one period.
   * Kept separate: showing one against a single period would misreport its
   * granularity. */
  forTopic(metric: string, periodType: "FY" | "Q"): EvidenceGap[];
  /** False when no gaps artifact was published at all, which is a different
   * statement from "no gap was recorded". */
  published: boolean;
}

const EMPTY: GapIndex = {
  forPeriod: () => undefined,
  forTopic: () => [],
  published: false,
};

export function buildGapIndex(gaps: GapsByStage | null): GapIndex {
  if (gaps === null) return EMPTY;

  const periodLevel = new Map<string, EvidenceGap>();
  const topicLevel = new Map<string, EvidenceGap[]>();

  for (const stage of Object.values(gaps.stages ?? {})) {
    for (const gap of stage.period_level ?? []) {
      // No `end` means the site could not identify a period. Such a gap is
      // real but unjoinable, and guessing where it belongs is the one thing
      // this module must not do.
      if (!gap.end) continue;
      const k = key(gap.metric, gap.period_type, gap.end);
      // First wins. Two stages refusing the same period is possible, and
      // the earlier stage is the more fundamental cause -- calculated
      // before valuation, which is the order GAP_SOURCES declares.
      if (!periodLevel.has(k)) periodLevel.set(k, gap);
    }
    for (const gap of stage.topic_level ?? []) {
      const k = `${gap.metric}|${gap.period_type}`;
      topicLevel.set(k, [...(topicLevel.get(k) ?? []), gap]);
    }
  }

  return {
    published: true,
    forPeriod: (metric, periodType, end) => periodLevel.get(key(metric, periodType, end)),
    forTopic: (metric, periodType) => topicLevel.get(`${metric}|${periodType}`) ?? [],
  };
}

export interface PeriodReason {
  end: string;
  /** The engine's own words, verbatim. null when nothing was recorded for
   * this period -- which the UI must state rather than paper over. */
  detail: string | null;
  label: string | null;
}

/** Reasons for each missing period of a dimension, in the order given.
 *
 * A period with no recorded reason is INCLUDED, with a null detail. Leaving
 * it out would quietly shorten the list and imply every gap was explained. */
export function reasonsForMissingPeriods(
  index: GapIndex,
  metrics: { key: string }[],
  periodType: "FY" | "Q",
  missingPeriods: string[],
): PeriodReason[] {
  return missingPeriods.map((end) => {
    for (const metric of metrics) {
      const gap = index.forPeriod(metric.key, periodType, end);
      if (gap !== undefined) {
        return { end, detail: gap.detail, label: gap.period_label };
      }
    }
    return { end, detail: null, label: null };
  });
}
