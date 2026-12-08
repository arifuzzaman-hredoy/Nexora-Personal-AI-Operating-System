"use client";

import { useCallback, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import { mutate } from "@/lib/client";

interface NotificationRow { id: string; kind: string; title: string; body: string; domain: string; status: string; created_at: string; priority?: string }

export function NotificationCenter({ className = "" }: { className?: string }) {
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<NotificationRow[]>([]);
  const [unread, setUnread] = useState(0);

  const load = useCallback(async () => {
    try {
      const [list, count] = await Promise.all([
        apiFetch<NotificationRow[]>("/api/v1/notifications?limit=30"),
        apiFetch<{ unread: number }>("/api/v1/notifications/unread-count"),
      ]);
      setRows(list);
      setUnread(count.unread);
    } catch { /* silent; non-critical */ }
  }, []);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => { const timer = setInterval(() => void load(), 30_000); return () => clearInterval(timer); }, [load]);

  async function markAll() { await mutate(`/api/v1/notifications/read-all`, { method: "POST", json: {} }); await load(); }
  async function markOne(id: string) { await mutate(`/api/v1/notifications/${id}/read`, { method: "POST", json: {} }); await load(); }

  return (
    <div className={`relative ${className}`}>
      <button type="button" className="rounded-lg px-2 py-1.5 text-xs text-muted hover:bg-elevated hover:text-ink" onClick={() => setOpen((v) => !v)} aria-label="Notifications">
        Notifications{unread > 0 ? <span className="ml-1 rounded-full bg-accent px-1.5 text-[10px] text-white">{unread}</span> : null}
      </button>
      {open ? (
        <div className="absolute right-0 z-40 mt-2 max-h-96 w-80 overflow-auto rounded-xl border border-line bg-surface p-3 shadow-lg">
          <div className="flex items-center justify-between"><p className="text-xs font-semibold">Notification center</p><Button size="sm" variant="ghost" onClick={() => void markAll()}>Mark all read</Button></div>
          {rows.length === 0 ? <p className="mt-2 text-xs text-muted">No notifications.</p> : (
            <ul className="mt-2 space-y-2">
              {rows.map((row) => (
                <li key={row.id} className="rounded-lg border border-line px-2 py-1.5">
                  <button type="button" className="w-full text-left" onClick={() => void markOne(row.id)}>
                    <p className="truncate text-xs font-medium">{row.title}</p>
                    <p className="mt-0.5 truncate text-[11px] text-muted">{row.domain} · {new Date(row.created_at).toLocaleString()}</p>
                  </button>
                  {row.body ? <p className="mt-1 text-[11px] text-muted">{row.body.slice(0, 120)}</p> : null}
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
    </div>
  );
}
