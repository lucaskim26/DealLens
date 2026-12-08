# DealLens

Análisis financiero **determinístico** para inversores minoristas: lee los
balances que las empresas presentan ante la SEC de Estados Unidos, los cruza
con precios de mercado, y explica en lenguaje claro qué muestra esa evidencia.

Sin IA. Sin modelos de lenguaje. Sin números inventados.

Cada frase que aparece en la interfaz sale de una regla escrita a mano que
podés leer en el código, y cada cifra se puede rastrear hasta el formulario,
la fecha de presentación y el número de accession exactos del que salió.

## El principio central

> Nunca dar una conclusión más fuerte que la que la evidencia soporta.

Este es el criterio que ordena todo el proyecto. En la práctica significa que
cuando falta un dato, DealLens **lo dice**, en lugar de estimarlo, rellenarlo
con un promedio, o —lo más peligroso— tratarlo como si fuera una señal neutral.

Tres ejemplos reales del dataset actual:

- **KO (Coca-Cola)** no publica el concepto XBRL `Liabilities` en sus
  presentaciones, así que su ratio de endeudamiento no puede calcularse. La
  interfaz muestra "Basado en 4 de 5 dimensiones — falta: leverage_trend",
  nunca un 5 de 5 con un valor inventado.
- **CVNA (Carvana)** no tiene suficiente historial trimestral limpio para
  construir una base de comparación de valuación (necesita 12 trimestres,
  tiene 2). La app dice "Evidencia de valuación insuficiente" y explica por
  qué, en lugar de mostrar "en línea".
- **El flujo de caja trimestral** casi nunca se reporta como trimestre
  discreto: la mayoría de las empresas lo informan acumulado en el año.
  DealLens se niega a derivar Q2 restando Q1, porque una corrección posterior
  en cualquiera de los dos operandos se propagaría en silencio a un número que
  parecería un dato original.

## Las cuatro preguntas que responde

| Pregunta | Capa |
|---|---|
| ¿Cómo está la empresa? | **Fundamentos** (crecimiento, márgenes, caja, liquidez, endeudamiento) y **Valuación** (P/E, precio/valor libro, rendimiento de FCF) |
| ¿Qué tan sólida es esa evidencia? | **DealLens Read** — cobertura y salvedades explícitas |
| ¿Qué señales se relacionan entre sí? | **Contexto Cross-Métrica** — tensiones y refuerzos entre métricas |
| ¿Qué cambió desde la última vez? | **Qué cambió** — comparación contra el período anterior comparable |

Dos decisiones de diseño que atraviesan todo:

1. **Fundamentos y Valuación nunca se mezclan en un puntaje único.** Son
   preguntas distintas: una mira el negocio, la otra el precio. Se muestran
   como dos ejes independientes que se describen juntos, nunca como un número
   combinado.
2. **La valuación se compara contra la propia historia de la empresa**, no
   contra un umbral universal. Un P/E de 30 puede ser barato para una empresa
   y caro para otra; afirmar un corte fijo sería exactamente el tipo de
   conclusión que el principio central prohíbe.

## Empresas cubiertas

MELI, AAPL, CVNA y KO. Elegidas para estresar el motor con casos distintos:
año fiscal no calendario (AAPL), empresa que pasó de pérdidas a ganancias con
oscilaciones fuertes (CVNA), y una empresa madura de bajo crecimiento (KO).

## Cómo correrlo

Requiere Python 3 (sin dependencias más allá de la librería estándar; el único
extra opcional es `certifi`, necesario en algunas instalaciones de macOS cuyo
SSL no puede verificar el certificado de `data.sec.gov`).

```bash
pip install -r requirements.txt
```

El pipeline completo para una empresa, en orden:

```bash
python3 run_meli_ingestion.py MELI      # descarga y normaliza datos de SEC EDGAR
python3 run_meli_calculations.py MELI   # márgenes, crecimiento interanual, FCF, ratios
python3 run_meli_context.py MELI        # señales de Fundamentos
python3 run_meli_take.py MELI           # veredicto de Fundamentos
python3 run_meli_valuation.py MELI      # múltiplos de valuación (requiere precios, ver abajo)
python3 run_meli_synthesis.py MELI      # Calidad del negocio × Valuación
python3 run_meli_read.py MELI           # cobertura y salvedades
python3 run_meli_cross_context.py MELI  # relaciones entre métricas
python3 run_meli_diff.py MELI           # qué cambió vs. el período anterior
```

Cada script cachea la respuesta cruda de SEC en `data/raw/`, así que sólo el
primero hace una request de red. Agregá `--refresh` para forzar una descarga
nueva.

La SEC exige que cada request se identifique con un nombre y un email de
contacto. Ese contacto es tuyo y no vive en el código: definilo en el entorno
antes de descargar (las corridas desde el caché no lo necesitan):

```bash
export DEALLENS_SEC_USER_AGENT="DealLens tu-email@ejemplo.com"
```

Para la parte de valuación hacen falta precios de mercado, que vienen de
Alpha Vantage (tiene plan gratuito):

```bash
export DEALLENS_ALPHA_VANTAGE_KEY="tu-api-key"
python3 fetch_market_data.py MELI
```

Si esa variable no está definida, todo lo demás funciona igual: la valuación
simplemente aparece como no disponible, que es un estado legítimo y esperado,
no un error.

Después, para publicar los datos al frontend y levantarlo:

```bash
python3 sync_data.py --all   # copia los JSON a frontend/public/data/{TICKER}/
cd frontend && npm install && npm run dev
```

Los tests:

```bash
python3 -m unittest discover -s tests
```

## Agregar una empresa nueva

1. Agregá el ticker y su CIK a `TICKER_TO_CIK` en `src/companies.py`
   (confirmá el CIK en <https://www.sec.gov/files/company_tickers.json>, no lo
   adivines).
2. Corré los scripts de arriba con el ticker nuevo.
3. `python3 sync_data.py --all` para publicarlo al frontend.

El selector de empresas del frontend se genera desde ese mismo registro, así
que no hay una segunda lista que mantener sincronizada.

## Arquitectura

```
SEC EDGAR (XBRL)  ─┐
                   ├─> normalize ─> calculations ─┬─> context ─> take ──┐
Alpha Vantage ─────┘                              │                     ├─> synthesis ─> read
                                                  └─> valuation ────────┘
                                                                         ├─> cross_context
                                                                         └─> diff
                                                                              ↓
                                                                      sync_data.py
                                                                              ↓
                                                                    frontend (React)
```

Cada etapa escribe su propio artefacto JSON en `data/`, consume solamente la
salida de la anterior, y nunca reescribe una capa previa. Eso hace que
cualquier número sea auditable hacia atrás hasta el filing original, y que
agregar una capa nueva no pueda alterar en silencio el puntaje de otra.

```
src/
  sec_client.py      cliente HTTP de SEC EDGAR (User-Agent, cacheo de respuestas)
  concept_map.py     métrica -> lista ordenada de conceptos XBRL candidatos
  normalize.py       clasificación de períodos, provenance, restatements
  calculations.py    márgenes, crecimiento interanual, FCF, ratios de balance
  context.py         reglas -> Insights (Fundamentos) y ValuationInsights
  take.py            síntesis determinística del veredicto de Fundamentos
  valuation.py       P/E, precio/valor libro, rendimiento de FCF (alineados a fecha de filing)
  market_data.py     cliente de Alpha Vantage
  synthesis.py       Calidad del negocio × Valuación (nunca un puntaje combinado)
  read.py            cobertura y salvedades sobre la evidencia
  cross_context.py   relaciones observables entre métricas
  diff.py            comparación contra el período anterior comparable
  models.py          las dataclasses que consume todo lo de abajo
frontend/            Vite + React + TypeScript + Tailwind + Recharts
```

Un detalle que vale la pena mencionar sobre `diff.py`: para saber qué habría
dicho DealLens en el período anterior, no reimplementa la clasificación. Quita
el período más reciente del dataset y vuelve a ejecutar exactamente las mismas
reglas sin modificar. Así las dos lecturas son comparables por construcción, y
no hay un segundo clasificador que pueda desviarse del primero.

## Idioma

La interfaz y todo el texto generado están en español. Los comentarios y
docstrings del código están en inglés a propósito: documentan el razonamiento
detrás de cada regla y traducirlos agregaría riesgo sin beneficio para quien usa
la app.

Los nombres de las empresas se muestran tal como los reporta la SEC
(`MercadoLibre, Inc.`, `COCA COLA CO`), porque son razones sociales, no texto
traducible.

## Descargo de responsabilidad

DealLens no es un asesor de inversiones registrado. Nada de lo que produce es
asesoramiento financiero personalizado. Es una herramienta para leer datos
públicos con más contexto y menos ruido, no para decirte qué comprar o vender.

Los datos vienen de la API pública de company facts de SEC EDGAR y de Alpha
Vantage. Pueden contener errores de las propias empresas al presentar sus
balances; DealLens preserva los restatements y los cambios de precisión en
lugar de descartarlos, pero no puede corregir un dato mal reportado en origen.
