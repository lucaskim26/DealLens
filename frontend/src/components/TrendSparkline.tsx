import { Line, LineChart, ResponsiveContainer, Tooltip, YAxis } from "recharts";
import type { InsightEvidence } from "../types";
import { MULTIPLE_METRICS, formatRatioAsMultiple, formatRatioAsPercent, formatUsdCompact } from "../lib/format";

function formatValue(metric: string, value: number): string {
  if (metric === "free_cash_flow") return formatUsdCompact(value);
  if (MULTIPLE_METRICS.has(metric)) return formatRatioAsMultiple(value);
  return formatRatioAsPercent(value);
}

export function TrendSparkline({ evidence, color }: { evidence: InsightEvidence[]; color: string }) {
  const data = evidence.map((e) => ({
    label: e.period_type === "FY" ? String(e.fiscal_year) : e.end,
    value: e.value,
    metric: e.metric,
  }));

  return (
    <div className="h-16 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 4, right: 8, bottom: 4, left: 8 }}>
          <YAxis hide domain={["dataMin", "dataMax"]} />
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
            formatter={(value, _name, item) => [
              formatValue(item.payload.metric, Number(value)),
              item.payload.label,
            ]}
            labelFormatter={() => ""}
          />
          <Line
            type="monotone"
            dataKey="value"
            stroke={color}
            strokeWidth={2}
            dot={{ r: 3, fill: color, strokeWidth: 0 }}
            activeDot={{ r: 4 }}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
