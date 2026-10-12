// Milestone 16.0: the seven dimensions of an analysis, in the order they are
// walked.
//
// The order is not cosmetic. `negocio` and `fase` come first because every
// later judgement depends on them: the same margin trend means opposite
// things in a growing company and a declining one. `valuacion` comes last
// because a price only means something once you know what you are buying.
//
// `question` is what the module asks the user, and it is deliberately a
// question rather than a label -- the product's whole claim is that DealLens
// supplies evidence and the reader supplies the answer.
//
// `builtIn` records which milestone fills a module with real evidence.
// M16.0 is the shell only, so every module renders its placeholder and says
// so; nothing here pretends to have evidence it does not have yet.

export type ModuleSlug =
  | "negocio"
  | "fase"
  | "foso"
  | "crecimiento"
  | "gestion"
  | "riesgo"
  | "valuacion";

export interface AnalysisModule {
  slug: ModuleSlug;
  label: string;
  question: string;
  builtIn: string;
}

export const MODULES: readonly AnalysisModule[] = [
  {
    slug: "negocio",
    label: "Negocio",
    question: "¿Qué hace realmente la empresa y de dónde viene su dinero?",
    builtIn: "M16.5",
  },
  {
    slug: "fase",
    label: "Fase",
    question: "¿En qué etapa de su ciclo de vida está?",
    builtIn: "M16.1",
  },
  {
    slug: "foso",
    label: "Foso",
    question: "¿Qué protege sus retornos de la competencia?",
    builtIn: "M16.5",
  },
  {
    slug: "crecimiento",
    label: "Crecimiento",
    question: "¿Está creciendo, a qué ritmo y con qué consistencia?",
    builtIn: "M16.2",
  },
  {
    slug: "gestion",
    label: "Gestión",
    question: "¿Cómo asigna el capital la dirección?",
    builtIn: "M16.5",
  },
  {
    slug: "riesgo",
    label: "Riesgo",
    question: "¿Qué podría deteriorar el negocio o su balance?",
    builtIn: "M16.3",
  },
  {
    slug: "valuacion",
    label: "Valuación",
    question: "¿Qué estás pagando por lo que recibís?",
    builtIn: "M16.4",
  },
] as const;

export function findModule(slug: string | undefined): AnalysisModule | null {
  return MODULES.find((m) => m.slug === slug) ?? null;
}

export function moduleIndex(slug: ModuleSlug): number {
  return MODULES.findIndex((m) => m.slug === slug);
}
