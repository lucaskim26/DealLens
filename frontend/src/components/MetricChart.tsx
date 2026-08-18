import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { CalculatedMetric } from "../types";
import { formatMetricValue } from "../lib/format";
import { GlossaryNote } from "./GlossaryNote";

// Balance-sheet-derived metrics (current_ratio, leverage_ratio) carry
// period_type "instant-FY"/"instant-Q", not "FY"/"Q" (see types.ts) --
// both count as the annual point for axis-label purposes here.
function isFiscalYearPeriod(periodType: CalculatedMetric["period_type"]): boolean {
  return periodType === "FY" || periodType === "instant-FY";
}

export function MetricChart({ series }: { series: CalculatedMetric[] }) {
  if (series.length === 0) return null;
  const unit = series[0].unit;
  const label = series[0].label;
  const metric = series[0].metric;

  const data = series.map((m) => ({
    label: isFiscalYearPeriod(m.period_type) ? String(m.fiscal_year) : m.end.slice(0, 7),
    value: m.value,
  }));

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <h3 className="text-sm font-medium text-slate-700">{label}</h3>
      <div className="mt-3 h-48 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 4, right: 12, bottom: 0, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" vertical={false} />
            <XAxis
              dataKey="label"
              tick={{ fill: "#94a3b8", fontSize: 11 }}
              axisLine={{ stroke: "#e2e8f0" }}
              tickLine={false}
              interval="preserveStartEnd"
            />
            <YAxis
              tick={{ fill: "#94a3b8", fontSize: 11 }}
              axisLine={false}
              tickLine={false}
              width={56}
              tickFormatter={(v: number) => formatMetricValue(metric, unit, v)}
            />
            <Tooltip
              contentStyle={{
                background: "#ffffff",
                border: "1px solid #e2e8f0",
                borderRadius: 10,
                fontSize: 12,
                boxShadow: "0 4px 12px rgba(15, 23, 42, 0.08)",
              }}
              labelStyle={{ color: "#64748b" }}
              itemStyle={{ color: "#0f172a" }}
              formatter={(value) => [formatMetricValue(metric, unit, Number(value)), label]}
            />
            <Line type="monotone" dataKey="value" stroke="#2563eb" strokeWidth={2} dot={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <GlossaryNote metric={metric} />
    </div>
  );
}
