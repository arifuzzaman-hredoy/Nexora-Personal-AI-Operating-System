"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { mutate } from "@/lib/client";
import type { SessionInfo } from "@/lib/types";

export function SessionsPanel({ sessions }: { sessions: SessionInfo[] }) {
  const router = useRouter();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function revoke(id: string) {
    setBusyId(id);
    setError(null);
    try {
      await mutate<void>(`/api/v1/auth/sessions/${id}`, { method: "DELETE" });
      router.refresh();
    } catch {
      setError("Could not revoke that session.");
    } finally {
      setBusyId(null);
    }
  }

  if (sessions.length === 0) {
    return <p className="text-sm text-muted">No active sessions.</p>;
  }

  return (
    <div className="space-y-3">
      {sessions.map((session) => (
        <div
          key={session.id}
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line p-3"
        >
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <p className="truncate text-sm font-medium">
                {session.user_agent ? session.user_agent.slice(0, 60) : "Unknown device"}
              </p>
              {session.current ? <Badge tone="ok">This device</Badge> : null}
            </div>
            <p className="mt-1 text-xs text-muted">
              Last active {new Date(session.last_seen_at).toLocaleString()} · expires{" "}
              {new Date(session.expires_at).toLocaleDateString()}
            </p>
          </div>
          {!session.current ? (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => revoke(session.id)}
              disabled={busyId === session.id}
            >
              {busyId === session.id ? "Revoking…" : "Revoke"}
            </Button>
          ) : null}
        </div>
      ))}
      {error ? <p className="text-xs text-danger">{error}</p> : null}
    </div>
  );
}
