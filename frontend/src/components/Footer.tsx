export function Footer() {
  return (
    <footer className="mt-16 border-t border-slate-200">
      <div className="mx-auto max-w-5xl space-y-2 px-6 py-8 text-xs text-slate-400">
        <p>
          Fuente: API de company facts XBRL de SEC EDGAR. Cada cifra puede rastrearse hasta
          un formulario, una fecha de presentación y un número de accession específicos: ver
          los archivos de datos en{" "}
          <code className="rounded bg-slate-100 px-1 py-0.5 text-slate-500">data/</code>
          para la trazabilidad completa.
        </p>
        <p>
          Todos los análisis y veredictos se generan con lógica determinística basada en
          reglas: no interviene ningún modelo de IA. DealLens no es un asesor de inversiones
          registrado; nada de lo que aparece acá es asesoramiento financiero personalizado.
        </p>
      </div>
    </footer>
  );
}
