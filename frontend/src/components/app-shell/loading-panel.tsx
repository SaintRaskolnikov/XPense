type LoadingPanelProps = {
  label?: string;
  detail?: string;
};

export function LoadingPanel({ label = "Loading...", detail = "Preparing the latest data." }: LoadingPanelProps) {
  return (
    <div className="flex min-h-[60vh] items-center justify-center px-6" role="status" aria-live="polite">
      <div className="w-full max-w-sm rounded-md border border-slate-200 bg-white p-5 text-center shadow-sm">
        <div className="mx-auto h-2 w-40 overflow-hidden rounded-full bg-slate-200">
          <div className="h-full w-1/2 animate-pulse rounded-full bg-emerald-500" />
        </div>
        <p className="mt-4 text-sm font-medium text-slate-600">{label}</p>
        <p className="mt-1 text-xs text-slate-500">{detail}</p>
        <div className="mt-5 space-y-2 text-left">
          <div className="h-3 w-2/3 animate-pulse rounded-full bg-slate-100" />
          <div className="h-3 w-full animate-pulse rounded-full bg-slate-100" />
          <div className="grid grid-cols-3 gap-2">
            <div className="h-12 animate-pulse rounded-md bg-slate-100" />
            <div className="h-12 animate-pulse rounded-md bg-slate-100" />
            <div className="h-12 animate-pulse rounded-md bg-slate-100" />
          </div>
        </div>
      </div>
    </div>
  );
}
