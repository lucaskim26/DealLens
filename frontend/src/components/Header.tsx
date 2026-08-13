export function Header() {
  return (
    <header className="sticky top-0 z-10 border-b border-slate-200 bg-white/90 backdrop-blur-sm">
      <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-5">
        <div className="flex items-baseline gap-2.5">
          <span className="text-lg font-semibold tracking-tight text-slate-900">DealLens</span>
          <span className="hidden text-xs text-slate-400 sm:inline">
            financial intelligence for retail investors
          </span>
        </div>
        <div className="flex items-baseline gap-2 text-sm">
          <span className="font-mono font-semibold text-slate-700">MELI</span>
          <span className="text-slate-400">MercadoLibre, Inc. &middot; CIK 1099590</span>
        </div>
      </div>
    </header>
  );
}
