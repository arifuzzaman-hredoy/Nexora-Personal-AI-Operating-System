export const metadata = { title: "NEXORA — Offline" };

export default function OfflinePage() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col items-start justify-center gap-3 p-6">
      <h1 className="text-xl font-semibold tracking-tight">You are offline</h1>
      <p className="text-sm text-muted">
        NEXORA keeps everything centrally on your backend — conversations, memory and tasks are not
        stored divergently on this device. Reconnect and reload to continue; nothing was changed
        while offline.
      </p>
      <a href="/dashboard" className="text-sm font-medium text-accent underline">
        Try again
      </a>
    </main>
  );
}
