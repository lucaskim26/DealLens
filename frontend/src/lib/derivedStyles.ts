// Milestone 15.8: the shared visual language for derived quarters.
//
// One rule governs every token here: DERIVED IS NOT DEGRADED. A derived
// quarter is exact arithmetic on two filed facts, not an estimate. So
// nothing below mutes, greys, or de-emphasises it. In this theme
// `text-slate-400` already means "absent or uncertain" (CompanyIndex uses it
// for "Sin evidencia"); reusing that for derived figures would tell the
// reader to trust them less, which would quietly contradict the milestone.
//
// The marker says "this has provenance to show", never "this is weaker".

// ---------------------------------------------------------------------------
// Text and table cells
// ---------------------------------------------------------------------------
//
// This deliberately reuses an idiom the app already has rather than
// inventing a second one. MetricsTable's column headers are already
// `cursor-help ... decoration-dotted underline-offset-4 hover:underline` for
// their glossary tooltips, so a dotted underline here means what it already
// means everywhere else: "there is an explanation behind this".
//
// The one difference is deliberate. Headers reveal their dots on hover --
// the explanation is discoverable. A derived value shows them ALWAYS,
// because telling a derived figure from a filed one is not something a
// reader should have to hover to discover. That is the whole point of
// tier 1.
//
// (Using `border-b border-dotted` instead, as first sketched, would have
// rendered almost identically to the existing underline while being a
// different mechanism -- two visual languages for one meaning.)
export const derivedTextClasses =
  "cursor-help underline decoration-dotted decoration-slate-400 underline-offset-4 " +
  "transition-colors hover:decoration-blue-600";

// ---------------------------------------------------------------------------
// Charts
// ---------------------------------------------------------------------------
//
// `#2563eb` is the app's single accent (blue-600), already the stroke colour
// in MetricChart and TrendSparkline. Hard-coded rather than tokenised
// because recharts takes SVG props, not Tailwind classes, and the existing
// chart code already passes hex.
const ACCENT = "#2563eb";

/**
 * A ring: white centre, coloured edge. Reads as "hollow" against either a
 * bare line or the filled dots of a normal series.
 *
 * Takes the series colour rather than hard-coding the accent. TrendSparkline
 * draws in the SIGNAL colour (green/amber/red for positive/warning/negative),
 * so a fixed blue ring would plant an unrelated colour in the middle of a red
 * "deteriorating" sparkline and read as a third signal state.
 */
export function derivedDotProps(color: string = ACCENT) {
  return { r: 3.5, fill: "#ffffff", stroke: color, strokeWidth: 2 } as const;
}

/** For a series where EVERY point is derived. */
export const derivedLineProps = { strokeDasharray: "4 3" } as const;

/**
 * Whether a rendered series is wholly, partly or not at all derived.
 *
 * THE RING ALWAYS MEANS DERIVED -- that is the one invariant, and it holds
 * in every chart. What a REPORTED point looks like is each chart's own
 * business, because the two charts start from different places:
 *
 *   MetricChart     renders `dot={false}`. Reported points stay bare, so
 *                   only derived points gain a mark and a chart with no
 *                   derived data looks exactly as it does today. Drawing a
 *                   dot on all ~40 points would be the measles effect in
 *                   dot form.
 *   TrendSparkline  already draws a filled dot on every point. Reported
 *                   points keep it; derived ones become rings. Removing the
 *                   existing dots to "match" MetricChart would be a
 *                   regression for the sake of symmetry.
 *
 * Measured across all 16 companies, at SERIES level: every quarterly series
 * is "some" (73 of them) and every annual one is "none" (128). "all" occurs
 * ZERO times, and structurally cannot occur while a filer tags Q1 directly --
 * which every covered filer does. It is handled anyway because the cost is
 * three lines and the alternative is a silently unmarked chart if that ever
 * stops being true.
 *
 * (An earlier draft of this file justified the dashed-line case with "1,000
 * calculated metrics have every input derived". That figure is real but it
 * counts individual PERIODS, not series -- a series is only wholly derived
 * if every one of its points is, which the always-reported Q1 prevents.)
 */
export function seriesMarking(derivedFlags: boolean[]): "none" | "some" | "all" {
  const derivedCount = derivedFlags.filter(Boolean).length;
  if (derivedCount === 0) return "none";
  if (derivedCount === derivedFlags.length) return "all";
  return "some";
}

/**
 * The dash is only for charts that draw NO dots of their own.
 *
 * MetricChart renders `dot={false}`, so an all-derived series there would
 * carry no mark at all without it. TrendSparkline already draws a filled dot
 * on every point, so its rings alone say everything the dash would, and
 * adding a dash to a 64px-tall, three-point chart only crowds it.
 *
 * No series in the current data reaches "all" -- see seriesMarking. This is
 * a guard against that changing, not a path anything exercises today.
 */
export function derivedLineDash(mode: "none" | "some" | "all", chartDrawsOwnDots: boolean) {
  return mode === "all" && !chartDrawsOwnDots ? derivedLineProps.strokeDasharray : undefined;
}

// ---------------------------------------------------------------------------
// Section legend
// ---------------------------------------------------------------------------
export const derivedLegendClasses = "flex items-center gap-1.5 text-xs text-slate-500";

/** Shown ONCE per section that contains derived data -- never when it holds
 *  none, so the key always refers to something actually on screen.
 *
 *  Worded as a key ("values marked like this...") rather than a statement
 *  ("includes derived quarters"), because the card-level note repeats per
 *  card and the two would otherwise say the same sentence a dozen times on
 *  one screen. The section explains the mark; the cards name the periods. */
export const DERIVED_LEGEND_TEXT =
  "Los valores marcados así son trimestres derivados de divulgaciones acumuladas de la empresa";

/** Card-level prefix before the list of derived periods. */
export const DERIVED_PERIODS_LABEL = "Trimestres derivados";

/** Wording for the provenance popover. Spanish, like the rest of the app. */
export const DERIVED_POPOVER_TITLE = "Trimestre derivado";
export const DERIVED_POPOVER_INTRO =
  "La empresa no reportó este trimestre por separado. Se obtiene restando dos cifras que sí reportó:";
/** Used when the arithmetic cannot be shown -- index missing, or its value
 *  disagrees with what is on screen (see lib/derivations.ts). The marker
 *  still stands; only the explanation is unavailable, and saying so is
 *  required rather than optional. */
export const DERIVED_POPOVER_UNAVAILABLE =
  "El detalle del cálculo no está disponible para este período.";

// ---------------------------------------------------------------------------
// Popover surface
// ---------------------------------------------------------------------------
// `max-w-[calc(100vw-1rem)]` is the floor under the JS repositioning in
// DerivationPopover: on a 320px phone the panel narrows instead of being
// nudged around a width it can never fit. The nudge handles WHERE it sits;
// this handles whether it can fit at all.
// `before:` draws an invisible bridge across the 8px gap between trigger and
// panel, so a pointer moving from one to the other never leaves the wrapper's
// hover area. Without it the panel closes mid-journey and its links are
// unreachable by mouse. Desktop only -- the mobile panel is viewport-anchored
// and nowhere near its trigger, and touch has no hover to preserve.
export const popoverSurfaceClasses =
  "z-30 w-auto sm:w-72 rounded-lg border border-slate-200 bg-white p-3 " +
  "text-left shadow-lg sm:before:absolute sm:before:inset-x-0 sm:before:h-3 " +
  "sm:before:content-['']";
export const popoverLabelClasses = "text-[10px] font-semibold uppercase tracking-wide text-slate-400";
export const popoverMathClasses = "font-mono text-xs text-slate-700";
export const popoverLinkClasses = "font-mono text-[11px] text-blue-600 underline hover:text-blue-800";


// ---------------------------------------------------------------------------
// Spanish naming for derivation detail
// ---------------------------------------------------------------------------
//
// NormalizedFact.label from the backend is English ("Cash Flow from
// Operations") -- it names the SEC concept, and the pipeline has no reason to
// be translated. Everything the reader sees here does, so the six derivable
// metrics get Spanish names, matching the wording MetricsTable's columns
// already use.
export const DERIVED_METRIC_LABELS: Record<string, string> = {
  revenue: "Ingresos",
  gross_profit: "Ganancia bruta",
  operating_income: "Resultado operativo",
  net_income: "Resultado neto",
  cash_flow_from_operations: "Flujo de caja operativo",
  capital_expenditures: "Inversión de capital",
};

/** Falls back to the backend's English label rather than hiding a metric that
 *  has not been translated yet -- a missing name must not silently blank the
 *  explanation. */
export function derivedMetricLabel(metric: string, backendLabel: string): string {
  return DERIVED_METRIC_LABELS[metric] ?? backendLabel;
}

/**
 * How an operand's period reads to a person.
 *
 * `period_type` alone is wrong for the subtrahend of a Q2 derivation: it is
 * literally "Q", which tells the reader nothing about WHICH quarter is being
 * subtracted. The fiscal period does.
 */
export function operandPeriodLabel(periodType: string, fiscalPeriod: string): string {
  if (periodType === "Q") return fiscalPeriod; // "Q1", not "Q"
  if (periodType === "YTD-H1") return "Acum. 6M";
  if (periodType === "YTD-9M") return "Acum. 9M";
  if (periodType === "FY") return "Ejercicio";
  return periodType;
}
