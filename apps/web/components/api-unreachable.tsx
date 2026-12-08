export function ApiUnreachable({ detail }: { detail?: string }) {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center px-6">
      <div className="card p-6">
        <h1 className="text-base font-semibold">The API is not reachable</h1>
        <p className="mt-2 text-sm text-muted">
          NEXORA could not contact its backend. Start the FastAPI service, then reload this page.
        </p>
        {detail ? <p className="mt-2 text-xs text-danger">{detail}</p> : null}
        <pre className="mt-3 overflow-x-auto rounded-lg bg-elevated p-3 text-xs">
          <code>cd apps/api &amp;&amp; uvicorn app.main:app --reload --host 0.0.0.0</code>
        </pre>
      </div>
    </main>
  );
}
