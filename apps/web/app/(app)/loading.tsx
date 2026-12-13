/**
 * Route-level skeleton for authenticated pages. Shown instantly while the
 * server component + its API fetch resolve, instead of a blank flash —
 * especially valuable while the free-tier API wakes from sleep.
 */
export default function Loading() {
  return (
    <div className="space-y-4 p-4 sm:p-6" role="status" aria-label="Loading page">
      <div className="card animate-pulse space-y-3 p-4">
        <div className="h-4 w-40 rounded bg-elevated" />
        <div className="h-3 w-64 max-w-full rounded bg-elevated" />
      </div>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {[0, 1, 2].map((index) => (
          <div key={index} className="card animate-pulse space-y-3 p-4">
            <div className="h-3 w-24 rounded bg-elevated" />
            <div className="h-4 w-3/4 rounded bg-elevated" />
            <div className="h-3 w-full rounded bg-elevated" />
            <div className="h-3 w-2/3 rounded bg-elevated" />
          </div>
        ))}
      </div>
      <span className="sr-only">Loading…</span>
    </div>
  );
}
