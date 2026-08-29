// Definiciones "explicámelo como si tuviera 5 años" para los conceptos
// financieros que DealLens muestra. Indexadas por el mismo string `metric`
// que usa el backend (CalculatedMetric.metric / Insight.metric), así un
// único diccionario sirve tanto a las tarjetas de Insights como al
// Explorador de Métricas, sin duplicación.
export const GLOSSARY: Record<string, string> = {
  revenue_yoy_growth:
    "Cuánto más rápido (o más lento) están creciendo las ventas de la empresa comparadas con el mismo período del año pasado. Positivo significa que está vendiendo más que antes.",
  gross_margin:
    "De cada peso que entra por ventas, cuánto queda como ganancia pura después de pagar los costos directos de producir el producto o servicio.",
  operating_margin:
    "De cada peso de ventas, cuánta ganancia queda después de pagar los costos del día a día de operar el negocio, antes de impuestos e intereses.",
  net_income_margin:
    "El porcentaje de cada peso de ventas que termina convirtiéndose en ganancia final, después de pagar absolutamente todos los gastos.",
  free_cash_flow:
    "El efectivo que realmente sobra después de que la empresa paga su operación y sus inversiones. Es la plata que puede usar para crecer, pagar dividendos o aguantar una mala época.",
  current_ratio:
    "Mide si la empresa tiene suficientes activos de corto plazo (como efectivo e inventario) para pagar sus deudas de corto plazo. Un valor por encima de 1,0 suele considerarse saludable.",
  leverage_ratio:
    "Muestra qué proporción de los activos de la empresa está financiada con deuda. Una tendencia creciente significa que la empresa está asumiendo más riesgo.",
  pe_ratio:
    "Precio sobre ganancias (P/E). Cuánto están dispuestos a pagar los inversores por cada $1 que gana la empresa. Un número bajo respecto de su propia historia suele indicar que la acción está más barata.",
  price_to_book:
    "Precio sobre valor libro. Compara el valor de mercado de la acción con el valor real de sus activos menos sus pasivos. Te dice cuánto estás pagando por el patrimonio neto de la empresa.",
  fcf_yield:
    "Rendimiento del flujo de caja libre. El efectivo que genera la empresa por acción, como porcentaje del precio de la acción. Igual que la tasa de una caja de ahorro, un rendimiento más alto suele ser mejor.",
};

export function getDefinition(metric: string): string | undefined {
  return GLOSSARY[metric];
}
