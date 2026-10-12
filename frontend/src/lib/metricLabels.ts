// Milestone 16.0 step 2: one Spanish label per metric key.
//
// The backend already ships a label on every CalculatedMetric, and the
// analysis modules use that wherever a series is present. This map exists
// for the cases where there is NO series to read a label from -- naming a
// metric that is missing is exactly when the name matters most.

export const METRIC_LABEL: Record<string, string> = {
  gross_margin: "Margen bruto",
  operating_margin: "Margen operativo",
  net_income_margin: "Margen neto",
  current_ratio: "Liquidez corriente",
  leverage_ratio: "Apalancamiento",
  revenue_yoy_growth: "Crecimiento de ingresos",
  free_cash_flow: "Flujo de caja libre",
  pe_ratio: "P/E",
  price_to_book: "Precio/valor libro",
  fcf_yield: "Rendimiento de FCF",
};
