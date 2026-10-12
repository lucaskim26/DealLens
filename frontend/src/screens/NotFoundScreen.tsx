import { Link } from "react-router-dom";

export function NotFoundScreen({ detail }: { detail?: string }) {
  return (
    <section className="mx-auto max-w-3xl px-4 pt-16 pb-16 text-center sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
        Esta página no existe
      </h1>
      <p className="mt-2 text-sm leading-6 text-slate-600">
        {detail ??
          "El enlace puede estar mal escrito o apuntar a algo que ya no está."}
      </p>
      <Link to="/" className="btn btn-primary mt-6">
        Ver empresas cubiertas
      </Link>
    </section>
  );
}
