"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader, Stat } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
import { mutate } from "@/lib/client";
import type { DeviceRecord, SyncStatusRecord } from "@/lib/types";

export function DevicesPanel() {
  const [devices, setDevices] = useState<DeviceRecord[]>([]);
  const [sync, setSync] = useState<SyncStatusRecord | null>(null);
  const [name, setName] = useState("");
  const [kind, setKind] = useState("web");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [d, s] = await Promise.all([
        apiFetch<DeviceRecord[]>("/api/v1/devices"),
        apiFetch<SyncStatusRecord>("/api/v1/devices/sync-status"),
      ]);
      setDevices(d);
      setSync(s);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load devices.");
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

  async function register(event: FormEvent) {
    event.preventDefault();
    await act("Device registered.", () =>
      mutate("/api/v1/devices", { method: "POST", json: { name: name.trim(), kind } }),
    );
    setName("");
  }

  return (
    <div className="space-y-4">
      {error ? <p className="rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger" role="alert">{error}</p> : null}
      {notice ? <p className="rounded-lg bg-ok-soft px-3 py-2 text-xs text-ok" role="status">{notice}</p> : null}

      <Card>
        <CardHeader title="Cross-device synchronization" description="One central backend and memory serve web, desktop, mobile (PWA) and Telegram. Devices hold no divergent data copies." />
        <CardBody>
          {sync ? (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Stat label="Active devices" value={sync.active_devices} />
              <Stat label="Conversations" value={sync.conversations} />
              <Stat label="Active memories" value={sync.active_memories} />
              <Stat label="Unread notifications" value={sync.unread_notifications} />
              <p className="col-span-full text-[11px] text-muted">
                Database: {sync.database_primary}{sync.neon_configured ? " (Neon)" : " (local — Neon pending your sign-in)"} · {sync.note}
              </p>
            </div>
          ) : (
            <p className="text-xs text-muted">Loading sync status…</p>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Register this surface" description="Name each browser/app once so you can revoke it later. Revoking never deletes central data." />
        <CardBody>
          <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => void register(event)}>
            <label className="text-xs text-muted">Device name
              <input className="input mt-1 block" required value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Work laptop (desktop app)" />
            </label>
            <label className="text-xs text-muted">Kind
              <select className="input mt-1 block" value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="web">Web</option>
                <option value="desktop">Desktop</option>
                <option value="mobile">Mobile (PWA)</option>
                <option value="telegram">Telegram</option>
                <option value="api">API client</option>
              </select>
            </label>
            <Button type="submit" size="sm" disabled={busy || !name.trim()}>Register device</Button>
          </form>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Your devices" description="Presence is a heartbeat timestamp only — no location or content is collected." />
        <CardBody className="space-y-2">
          {devices.length === 0 ? (
            <p className="text-xs text-muted">No registered devices yet. Your current browser session still works; registering is for inventory/revocation.</p>
          ) : (
            devices.map((device) => (
              <div key={device.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line px-3 py-2">
                <div>
                  <span className="text-sm font-medium">{device.name}</span>{" "}
                  <Badge tone={device.revoked ? "danger" : "ok"}>{device.revoked ? "revoked" : device.kind}</Badge>
                  <span className="ml-2 text-[11px] text-muted">
                    {device.platform ? `${device.platform} · ` : ""}
                    {device.last_seen_at ? `seen ${new Date(device.last_seen_at).toLocaleString()}` : "never seen"}
                  </span>
                </div>
                {!device.revoked ? (
                  <div className="flex gap-2">
                    <Button size="sm" variant="secondary" disabled={busy} onClick={() => void act("Heartbeat recorded.", () => mutate(`/api/v1/devices/${device.id}/heartbeat`, { method: "POST", json: {} }))}>Heartbeat</Button>
                    <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act("Device revoked.", () => mutate(`/api/v1/devices/${device.id}/revoke`, { method: "POST", json: {} }))}>Revoke</Button>
                  </div>
                ) : null}
              </div>
            ))
          )}
        </CardBody>
      </Card>
    </div>
  );
}
