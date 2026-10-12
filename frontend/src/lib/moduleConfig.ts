import type { ModuleSlug } from "./modules";

// Milestone 16.0 step 2: what each dimension is made of.
//
// ONE generic module component reads this; there are no seven
// implementations. When M16.1-M16.5 give a dimension real depth, the work
// is to extend this configuration (and, where a dimension genuinely needs
// it, to pass a custom evidence block), not to write another screen.
//
// `metrics` are the series the dimension is judged on, and they are also
// what its evidence-quality reading is computed from: a dimension can only
// claim to be well-evidenced for the periods where ALL of them exist.
//
// `pending` marks a dimension whose evidence DealLens does not produce yet.
// It is deliberately explicit: "we have not built this" and "we looked and
// found little" are different statements, and a reader must be able to tell
// them apart.

export type MetricSource = "calculated" | "valuation";

export interface ModuleMetric {
  key: string;
  source: MetricSource;
}

export interface ModuleConfig {
  metrics: ModuleMetric[];
  /** Why these series, in one sentence, shown above the evidence. */
  rationale: string;
  /** Set when the dimension has no engine support yet. */
  pending?: string;
}

const calculated = (key: string): ModuleMetric => ({ key, source: "calculated" });
const valuation = (key: string): ModuleMetric => ({ key, source: "valuation" });

export const MODULE_CONFIG: Record<ModuleSlug, ModuleConfig> = {
  negocio: {
    metrics: [],
    rationale:
      "Qué vende la empresa, a quién y con qué mezcla de ingresos por segmento y por geografía.",
    pending:
      "El desglose por segmento y por geografía no se extrae todavía de los balances: son hechos dimensionales de XBRL, un problema de extracción distinto al de las métricas actuales.",
  },
  fase: {
    metrics: [calculated("revenue_yoy_growth"), calculated("operating_margin"), calculated("free_cash_flow")],
    rationale:
      "El ritmo de crecimiento, el margen operativo y el signo del flujo de caja libre son lo que separa una etapa del ciclo de vida de otra.",
    pending:
      "La clasificación en Emergente, Crecimiento, Expansión, Madura o Declive se construye en M16.1. Las series de abajo son la evidencia sobre la que se va a decidir.",
  },
  foso: {
    metrics: [calculated("gross_margin"), calculated("operating_margin")],
    rationale:
      "El nivel y la estabilidad de los márgenes son la única huella de una ventaja competitiva que puede leerse en los estados financieros.",
    pending:
      "Un foso no se demuestra con márgenes solos: haría falta cuota de mercado, retorno sobre el capital invertido o costos de cambio, que DealLens todavía no reconstruye. Esta dimensión queda, a propósito, como evidencia parcial.",
  },
  crecimiento: {
    metrics: [calculated("revenue_yoy_growth"), calculated("free_cash_flow")],
    rationale:
      "Crecer en ventas sin convertirlo en caja, o convertirlo sin crecer, son dos historias distintas: las dos series van juntas.",
  },
  gestion: {
    metrics: [calculated("leverage_ratio"), calculated("free_cash_flow")],
    rationale:
      "Cómo se financia la empresa y cuánta caja libre genera son los dos rastros de asignación de capital que hoy pueden sostenerse con evidencia.",
    pending:
      "Dividendos y recompras todavía no se ingieren, así que falta buena parte de la historia de asignación de capital. Se amplía en M16.5.",
  },
  riesgo: {
    metrics: [
      calculated("current_ratio"),
      calculated("leverage_ratio"),
      calculated("free_cash_flow"),
    ],
    rationale:
      "Liquidez, apalancamiento y generación de caja son las tres formas en que un balance se deteriora antes de que lo haga el negocio.",
  },
  valuacion: {
    metrics: [valuation("pe_ratio"), valuation("price_to_book"), valuation("fcf_yield")],
    rationale:
      "Cada múltiplo se lee contra la propia historia de la empresa, no contra un promedio de mercado ni contra sus pares.",
  },
};
