import type { BusinessQualityRead, SynthesisResult, ValuationRead } from "../types";
import { businessQualityStyle, VALUATION_DIRECTION_STYLES } from "../lib/signalStyles";

const BUSINESS_QUALITY_LABEL: Record<BusinessQualityRead["quality"], string> = {
  strong: "Strong",
  mixed: "Mixed",
  weak: "Weak",
};

const VALUATION_DIRECTION_LABEL: Record<ValuationRead["direction"], string> = {
  cheap: "Cheap",
  rich: "Rich",
  fair: "Fair",
  mixed: "Mixed",
};

function BusinessQualityCard({ businessQuality }: { businessQuality: BusinessQualityRead | null }) {
  if (!businessQuality) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Business Quality</h3>
        <p className="mt-3 text-lg font-medium text-slate-400">Insufficient business evidence</p>
      </div>
    );
  }

  const style = businessQualityStyle(businessQuality.quality);

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Business Quality</h3>
      <p className={`mt-2 text-2xl font-semibold ${style.text}`}>
        {BUSINESS_QUALITY_LABEL[businessQuality.quality]}
      </p>
      <p className="mt-2 text-xs text-slate-400">
        Based on {businessQuality.dimensions_available} of {businessQuality.dimensions_expected} available dimensions
      </p>
    </div>
  );
}

function ValuationCard({ valuation }: { valuation: ValuationRead | null }) {
  if (!valuation) {
    return (
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Valuation</h3>
        <p className="mt-3 text-lg font-medium text-slate-400">Insufficient valuation evidence</p>
      </div>
    );
  }

  const style = VALUATION_DIRECTION_STYLES[valuation.direction];

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Valuation</h3>
      <p className={`mt-2 text-2xl font-semibold ${style.text}`}>
        {VALUATION_DIRECTION_LABEL[valuation.direction]}
      </p>
      <p className="mt-2 text-xs text-slate-400">
        Based on {valuation.metrics_available} of {valuation.metrics_expected} available metrics
      </p>
    </div>
  );
}

export function SynthesisSection({ synthesis }: { synthesis: SynthesisResult | null }) {
  if (!synthesis) return null;

  return (
    <section className="mx-auto mt-10 max-w-5xl px-6">
      {/* Neutral slate heading, not either axis's own color -- this
          section bridges both, it doesn't belong to one of them. */}
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
        Business Quality &times; Valuation
      </h2>
      <p className="mt-1 text-base font-medium text-slate-700">{synthesis.label}</p>
      <p className="mt-1 text-xs text-slate-400">
        A descriptive comparison of two independent, separately-evaluated dimensions &mdash; not a
        recommendation, and not a combined score.
      </p>

      <div className="mt-4 grid grid-cols-1 items-center gap-4 sm:grid-cols-[1fr_auto_1fr]">
        <BusinessQualityCard businessQuality={synthesis.business_quality} />
        <span className="hidden text-center text-2xl font-light text-slate-300 sm:block" aria-hidden="true">
          &times;
        </span>
        <ValuationCard valuation={synthesis.valuation} />
      </div>
    </section>
  );
}
