"use client";

import { useEffect, useState } from "react";

import { apiFetch } from "@/lib/api";

interface TimelineRow { id: string; title: string; body?: string; domain?: string; kind?: string; created_at: string }

export function ActivityTimeline() {
  const [rows, setRows] = useState<TimelineRow[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch<TimelineRow[]>("/api/v1/notifications/timeline?limit=50")
      .then(setRows)
      .catch(() => setRows([]))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="space-y-3">
      {loading ? <p className="text-sm text-muted">Loading…</p> : null}
      {!loading && rows.length === 0 ? <p className="text-sm text-muted">No activity recorded yet.</p> : null}
      <ul className="space-y-2">
        {rows.map((row) => (
          <li key={row.id} className="rounded-lg border border-line px-3 py-2">
            <div className="flex items-center justify-between gap-3"><p className="truncate text-sm font-medium">{row.title}</p><span className="shrink-0 text-[11px] text-muted">{new Date(row.created_at).toLocaleString()}</span></div>
            <p className="mt-0.5 truncate text-xs text-muted">{row.domain ?? row.kind ?? ""}{row.body ? ` · ${row.body.slice(0, 100)}` : ""}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}
