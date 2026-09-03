import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import type { DerivationEntry } from "../types";
import { useDealLensData } from "../data/DealLensDataContext";
import { filingUrl, operandsByRole } from "../lib/derivations";
import { formatUsdCompact, formatDate } from "../lib/format";
import {
  DERIVED_POPOVER_INTRO,
  DERIVED_POPOVER_TITLE,
  DERIVED_POPOVER_UNAVAILABLE,
  derivedMetricLabel,
  derivedTextClasses,
  operandPeriodLabel,
  popoverLabelClasses,
  popoverLinkClasses,
  popoverMathClasses,
  popoverSurfaceClasses,
} from "../lib/derivedStyles";

// Milestone 15.8, tier 2: the arithmetic behind a derived quarter, one click
// or hover away.
//
// Opens on hover AND on click/focus, not hover alone. A hover-only popover is
// unreachable by keyboard and simply does not exist on a touch screen, and
// this content is the project's evidence for a number it is publishing --
// exactly the thing a sceptical reader on a phone will want to check. `open`
// is therefore real state rather than a `group-hover:` class.
//
// The trigger is a <button>: focusable, announced, and keyboard-operable
// without adding tabIndex/role by hand.

function Operand({ role, entry, cik }: { role: "minuend" | "subtrahend"; entry: DerivationEntry; cik: number }) {
  const ops = operandsByRole(entry);
  if (!ops) return null;
  const operand = ops[role];
  // <span>, not <div>: this panel renders inside DerivedQuarterNote's <p>,
  // and a <div> descendant of a <p> is invalid HTML -- the browser closes
  // the paragraph early and React reports a hydration error. Every element
  // in this component is inline-by-default for that reason; `flex` on a
  // span behaves identically.
  return (
    <span className="flex items-baseline justify-between gap-3">
      <span className="text-[11px] text-slate-500">
        {operandPeriodLabel(operand.period_type, operand.fiscal_period)} · {formatDate(operand.end)}
      </span>
      <span className="flex items-baseline gap-1.5">
        <span className={popoverMathClasses}>{formatUsdCompact(operand.value)}</span>
        {/* The filing itself, so the reader can check the number against the
            source rather than taking this panel's word for it. */}
        <a
          className={popoverLinkClasses}
          href={filingUrl(cik, operand.accession_number)}
          target="_blank"
          rel="noopener noreferrer"
        >
          SEC
        </a>
      </span>
    </span>
  );
}

export function DerivationPopover({
  entries,
  children,
  label,
}: {
  /** Already resolved by the caller -- an EMPTY array still renders the
   *  popover, saying the detail is unavailable. Callers decide whether a
   *  number is derived (from the `derived` booleans); this component only
   *  explains it. Conflating the two would let a missing derivations.json
   *  silently un-mark a derived figure. */
  entries: DerivationEntry[];
  children: ReactNode;
  /** Accessible name for the trigger, e.g. the metric and period. */
  label: string;
}) {
  const { state } = useDealLensData();
  const [open, setOpen] = useState(false);
  const cik = state.status === "ready" ? state.data.company.cik : 0;

  // Keeping the panel on screen.
  //
  // The panel is 288px wide. On a phone that is most of the viewport, and
  // centring it on its trigger puts it off the edge: measured at 375px, a
  // trigger in a right-hand position pushed it to 444px -- 69px past the
  // edge -- with nothing scrolling to reveal it (documentElement.scrollWidth
  // stayed 375). The SEC links sit at the right of every operand row, so
  // that clip hid exactly the evidence links this milestone exists to
  // expose.
  //
  // Two positioning modes rather than one, because the two cases are
  // genuinely different problems:
  //
  //   < 640px  the panel is anchored to the VIEWPORT, not the trigger:
  //            fixed, inset 8px, sitting above the bottom edge. It cannot
  //            clip because its position does not depend on where the
  //            trigger sits. This is the ordinary mobile pattern, and it
  //            replaced a measure-and-nudge attempt that kept mis-landing
  //            when a trigger sat inside a wrapping paragraph.
  //   >= 640px anchored to the trigger as before, then nudged back inside
  //            if it would overhang. Verified clip-free at 1280px.
  //
  // The nudge writes to the node directly rather than through state: the
  // measurement must zero the offset before reading the box, and if the new
  // offset then equals what state already held, React skips the re-render
  // and the imperative zero is what survives. That produced MORE clipping
  // than no fix at all. One owner for this value, and it is the DOM.
  const panelRef = useRef<HTMLSpanElement>(null);
  const wrapRef = useRef<HTMLSpanElement>(null);
  const [below, setBelow] = useState(false);

  // Reaching the SEC links.
  //
  // Hover-to-open alone made the panel unusable for its main purpose: an
  // 8px gap sits between the trigger and the panel, so moving the pointer
  // toward a link crossed outside the wrapper and fired mouseleave, and
  // `onBlur` closed the panel the instant anything inside it took focus --
  // including the link being clicked. The panel vanished on the way to the
  // one control it exists to offer.
  //
  // So a click PINS it. Pinned, it ignores pointer-leave entirely and stays
  // until dismissed on purpose: click elsewhere, or press Escape. Hover
  // still previews it for a mouse user who is only skimming.
  const [pinned, setPinned] = useState(false);
  const closeTimer = useRef<number | null>(null);

  const cancelClose = () => {
    if (closeTimer.current !== null) {
      window.clearTimeout(closeTimer.current);
      closeTimer.current = null;
    }
  };
  // A short grace period on leaving, so a pointer travelling across the gap
  // between trigger and panel does not dismiss what it is travelling to.
  const scheduleClose = () => {
    if (pinned) return;
    cancelClose();
    closeTimer.current = window.setTimeout(() => setOpen(false), 180);
  };

  useEffect(() => {
    if (!pinned) return;
    const onPointerDown = (e: MouseEvent | TouchEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) {
        setPinned(false);
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setPinned(false);
      setOpen(false);
      // Focus goes back where it came from, not nowhere.
      wrapRef.current?.querySelector("button")?.focus();
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("touchstart", onPointerDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("touchstart", onPointerDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [pinned]);

  useEffect(() => cancelClose, []);

  useLayoutEffect(() => {
    if (!open) {
      setBelow(false);
      return;
    }
    const reposition = () => {
      const el = panelRef.current;
      if (!el) return;
      if (window.innerWidth < 640) {
        el.style.marginLeft = "0px"; // viewport-anchored; nothing to correct
        return;
      }
      el.style.marginLeft = "0px";
      const rect = el.getBoundingClientRect();
      const margin = 8;
      let dx = 0;
      if (rect.left < margin) dx = margin - rect.left;
      else if (rect.right > window.innerWidth - margin) dx = window.innerWidth - margin - rect.right;
      el.style.marginLeft = `${dx}px`;
      setBelow(rect.top < margin);
    };
    reposition();
    // A second pass once the frame is final: in a wrapping paragraph of
    // triggers the anchor can still settle after the pre-paint measurement.
    const frame = requestAnimationFrame(reposition);
    // Rotating a phone changes the viewport without closing the panel, and
    // crossing the 640px breakpoint switches modes entirely.
    window.addEventListener("resize", reposition);
    window.addEventListener("orientationchange", reposition);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", reposition);
      window.removeEventListener("orientationchange", reposition);
    };
  }, [open]);

  return (
    <span
      ref={wrapRef}
      className="relative inline-block"
      onMouseEnter={() => {
        cancelClose();
        setOpen(true);
      }}
      onMouseLeave={scheduleClose}
      // Keyboard users get the same guarantee as mouse users: focus moving
      // INTO the panel (tabbing to a SEC link) must not close it. Only focus
      // leaving the wrapper altogether does.
      onBlur={(e) => {
        if (pinned) return;
        if (!e.currentTarget.contains(e.relatedTarget as Node)) setOpen(false);
      }}
    >
      <button
        type="button"
        className={derivedTextClasses}
        aria-expanded={open}
        aria-label={`${label} — ${DERIVED_POPOVER_TITLE}`}
        onClick={() => {
          cancelClose();
          // Click is the deliberate gesture: pin open, or unpin and close.
          setPinned((wasPinned) => {
            setOpen(!wasPinned);
            return !wasPinned;
          });
        }}
        onFocus={() => {
          cancelClose();
          setOpen(true);
        }}
      >
        {children}
      </button>

      {open && (
        <span
          ref={panelRef}
          // marginLeft rather than a transform: the -translate-x-1/2 that
          // centres the panel is a Tailwind class, and an inline transform
          // would replace it instead of composing with it. The value is set
          // by the effect above, never rendered from state.
          className={`fixed inset-x-2 bottom-4 sm:absolute sm:inset-x-auto sm:left-1/2 sm:bottom-auto sm:-translate-x-1/2 ${
            below
              ? "sm:top-full sm:mt-2 sm:before:-top-3"
              : "sm:bottom-full sm:mb-2 sm:before:-bottom-3"
          } ${popoverSurfaceClasses}`}
        >
          <span className={`${popoverLabelClasses} block`}>{DERIVED_POPOVER_TITLE}</span>
          {entries.length === 0 ? (
            <span className="mt-1 block text-xs text-slate-500">{DERIVED_POPOVER_UNAVAILABLE}</span>
          ) : (
            <>
              <span className="mt-1 block text-xs text-slate-600">{DERIVED_POPOVER_INTRO}</span>
              <span className="mt-2 block space-y-2.5">
                {entries.map((entry) => (
                  <span key={`${entry.metric}|${entry.end}`} className="block border-l-2 border-blue-600 pl-2">
                    <span className="block text-[11px] font-medium text-slate-700">
                      {derivedMetricLabel(entry.metric, entry.label)}
                    </span>
                    <Operand role="minuend" entry={entry} cik={cik} />
                    <Operand role="subtrahend" entry={entry} cik={cik} />
                    <span className="mt-1 flex items-baseline justify-between gap-3 border-t border-slate-100 pt-1">
                      <span className="text-[11px] font-medium text-slate-600">
                        {entry.fiscal_period} {entry.fiscal_year}
                      </span>
                      <span className={`${popoverMathClasses} font-semibold`}>
                        {formatUsdCompact(entry.value)}
                      </span>
                    </span>
                  </span>
                ))}
              </span>
            </>
          )}
        </span>
      )}
    </span>
  );
}
