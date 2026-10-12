import type { PeriodType } from "../types";

// Balance-sheet-derived metrics are INSTANT facts: current_ratio and
// leverage_ratio arrive as "instant-FY"/"instant-Q", never "FY"/"Q" (see
// types.ts and src/context.py's _INSTANT_PERIOD_TYPE, which is the same
// translation on the backend).
//
// Why this lives in lib/ since Milestone 16.0 step 2: a plain
// `m.period_type === "FY"` filter silently drops every balance-sheet
// metric, and the failure is quiet -- the Risk module reported "0 de 19
// períodos" for liquidity and leverage while the interpretation below it
// happily printed three years of those same values. Any new screen that
// filters a series by period must use this, not re-derive it.

export const INSTANT_PERIOD_TYPE: Record<"FY" | "Q", PeriodType> = {
  FY: "instant-FY",
  Q: "instant-Q",
};

/** Does a metric's own period type belong to the selected FY/Q view? */
export function matchesPeriod(periodType: PeriodType, selected: "FY" | "Q"): boolean {
  return periodType === selected || periodType === INSTANT_PERIOD_TYPE[selected];
}
