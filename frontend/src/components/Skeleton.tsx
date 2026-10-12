// Milestone 16.0: loading placeholders.
//
// The rule they enforce: a loading state occupies the same space as the
// content that replaces it. A spinner in the middle of an empty page lets
// the layout jump when data lands; a block of the right height does not.

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`skeleton ${className}`} aria-hidden="true" />;
}

/** The shape of the company grid, for the moment before companies.json
 * lands. Twelve is roughly one screenful at the widest breakpoint. */
export function CompanyGridSkeleton() {
  return (
    <div
      className="mt-8 grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4"
      role="status"
      aria-label="Cargando empresas"
    >
      {Array.from({ length: 12 }, (_, i) => (
        <div key={i} className="card p-5">
          <Skeleton className="h-4 w-16" />
          <Skeleton className="mt-2 h-3 w-24" />
          <Skeleton className="mt-6 h-6 w-20" />
          <Skeleton className="mt-3 h-6 w-20" />
        </div>
      ))}
    </div>
  );
}

/** The shape of a company page's body while its ten artifacts are fetched. */
export function PanelSkeleton() {
  return (
    <div className="card p-5" role="status" aria-label="Cargando datos">
      <Skeleton className="h-4 w-32" />
      <Skeleton className="mt-4 h-3 w-full" />
      <Skeleton className="mt-2 h-3 w-4/5" />
      <Skeleton className="mt-2 h-3 w-2/3" />
    </div>
  );
}
