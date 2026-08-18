// "Explain it like I'm 5" definitions for the financial concepts DealLens
// surfaces. Keyed by the same `metric` string used throughout the backend
// (CalculatedMetric.metric / Insight.metric), so one dictionary serves
// both the Insight cards and the Metrics Explorer without duplication.
export const GLOSSARY: Record<string, string> = {
  revenue_yoy_growth:
    "How much faster (or slower) the company's sales are growing compared to the same period last year. Positive means it's selling more than before.",
  gross_margin:
    "How much of every dollar earned is kept as pure profit after paying for the direct costs of making the product or service.",
  operating_margin:
    "How much profit is left from every dollar of sales after paying for the everyday cost of running the business -- before taxes and interest.",
  net_income_margin:
    "The percentage of every dollar in sales that turns into actual bottom-line profit, after every single expense is paid.",
  free_cash_flow:
    "The actual cash left over after the company pays for its operations and investments. It's the money that can be used to grow, pay dividends, or survive bad times.",
  current_ratio:
    "Measures if the company has enough short-term assets (like cash and inventory) to pay off its short-term debts. A ratio above 1.0 is generally considered healthy.",
  leverage_ratio:
    "Shows how much of the company's assets are financed by debt. A rising trend means the company is taking on more risk.",
};

export function getDefinition(metric: string): string | undefined {
  return GLOSSARY[metric];
}
