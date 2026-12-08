"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import { mutate } from "@/lib/client";
import type { NotificationDeliveryRecord, NotificationPreferencesRecord } from "@/lib/types";

export function NotificationPreferences() {
  const [prefs, setPrefs] = useState<NotificationPreferencesRecord | null>(null);
  const [deliveries, setDeliveries] = useState<NotificationDeliveryRecord[]>([]);
  const [quietStart, setQuietStart] = useState("");
  const [quietEnd, setQuietEnd] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [p, d] = await Promise.all([
        apiFetch<NotificationPreferencesRecord>("/api/v1/notifications/preferences"),
        apiFetch<NotificationDeliveryRecord[]>("/api/v1/notifications/deliveries?limit=20"),
      ]);
      setPrefs(p);
      setQuietStart(p.quiet_start ?? "");
      setQuietEnd(p.quiet_end ?? "");
      setDeliveries(d);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load notification preferences.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function act(label: string, fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fn();
      setNotice(label);
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Action failed.");
    } finally {
      setBusy(false);
    }
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!prefs) return;
    await act("Notification preferences saved.", () =>
      mutate("/api/v1/notifications/preferences", {
        method: "PUT",
        json: {
          channels: {
            in_app: true,
            telegram: Boolean(prefs.channels.telegram),
            email: Boolean(prefs.channels.email),
          },
          quiet_start: quietStart || "",
          quiet_end: quietEnd || "",
          dedup_window_minutes: prefs.dedup_window_minutes,
          enabled: prefs.enabled,
        },
      }),
    );
  }

  function toggleChannel(channel: "telegram" | "email") {
    setPrefs((prev) => (prev ? { ...prev, channels: { ...prev.channels, [channel]: !prev.channels[channel] } } : prev));
  }

  return (
    <div className="space-y-4">
      {error ? <p className="rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger" role="alert">{error}</p> : null}
      {notice ? <p className="rounded-lg bg-ok-soft px-3 py-2 text-xs text-ok" role="status">{notice}</p> : null}
      {prefs ? (
        <form className="space-y-3" onSubmit={(event) => void save(event)}>
          <div className="flex flex-wrap gap-2">
            {(["telegram", "email"] as const).map((channel) => (
              <label key={channel} className="flex items-center gap-1.5 rounded-lg border border-line px-2 py-1 text-xs">
                <input type="checkbox" checked={Boolean(prefs.channels[channel])} onChange={() => toggleChannel(channel)} />
                {channel} channel
                {channel === "email" ? <Badge tone="warn">not configured</Badge> : null}
              </label>
            ))}
            <span className="text-[11px] text-muted">External sends need opt-in here + credentials configured; otherwise deliveries record “blocked” honestly. In-app always works.</span>
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <label className="text-xs text-muted">Quiet hours start (UTC, HH:MM)
              <input className="input mt-1 block w-28" value={quietStart} onChange={(e) => setQuietStart(e.target.value)} placeholder="22:00" />
            </label>
            <label className="text-xs text-muted">Quiet hours end (UTC, HH:MM)
              <input className="input mt-1 block w-28" value={quietEnd} onChange={(e) => setQuietEnd(e.target.value)} placeholder="07:00" />
            </label>
            <label className="text-xs text-muted">Dedup window (minutes)
              <input className="input mt-1 block w-28" type="number" min={0} max={10080} value={prefs.dedup_window_minutes}
                onChange={(e) => setPrefs((prev) => (prev ? { ...prev, dedup_window_minutes: Number(e.target.value) } : prev))} />
            </label>
            <Button type="submit" size="sm" disabled={busy}>Save preferences</Button>
          </div>
        </form>
      ) : (
        <p className="text-xs text-muted">Loading preferences…</p>
      )}

      <div className="border-t border-line pt-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-medium">Recent deliveries</h3>
          <Button
            size="sm"
            variant="secondary"
            disabled={busy}
            onClick={() => void act("Delivery pass finished (see statuses below).", () => mutate("/api/v1/notifications/deliveries/run", { method: "POST", json: {} }))}
          >
            Process queued now
          </Button>
        </div>
        {deliveries.length === 0 ? (
          <p className="mt-2 text-xs text-muted">No delivery attempts yet.</p>
        ) : (
          <ul className="mt-2 space-y-1 text-xs">
            {deliveries.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center gap-2 rounded-lg border border-line px-2 py-1.5">
                <Badge tone={d.status === "sent" ? "ok" : d.status === "blocked" || d.status === "failed" ? "warn" : "neutral"}>{d.channel}: {d.status}</Badge>
                <span className="text-muted">attempts {d.attempts}</span>
                {d.error ? <span className="text-muted">{d.error}</span> : null}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
