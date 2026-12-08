import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { AppShell } from "@/components/app-shell";
import { getServerSession } from "@/lib/server";

export default async function AuthenticatedLayout({ children }: { children: ReactNode }) {
  const { data: session, reachable } = await getServerSession();

  if (!reachable) {
    return (
      <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center px-6">
        <div className="card p-6">
          <h1 className="text-base font-semibold">The API is not reachable</h1>
          <p className="mt-2 text-sm text-muted">
            NEXORA could not contact its backend at{" "}
            <code className="rounded bg-elevated px-1 py-0.5 text-xs">
              {process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"}
            </code>
            . Start the API, then reload this page.
          </p>
          <p className="mt-3 text-xs text-muted">
            In WSL: <code className="rounded bg-elevated px-1 py-0.5">uvicorn app.main:app --reload --host 0.0.0.0</code>
          </p>
        </div>
      </main>
    );
  }

  if (!session) {
    redirect("/login");
  }

  return (
    <AppShell user={session.user} mode={session.mode}>
      {children}
    </AppShell>
  );
}
