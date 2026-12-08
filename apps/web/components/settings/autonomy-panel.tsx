"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApiRequestError } from "@/lib/api";
import { mutate } from "@/lib/client";
import type { SettingsResponse } from "@/lib/types";

export function AutonomyPanel({ paused, totpEnabled }: { paused: boolean; totpEnabled: boolean }) {
  const router = useRouter();
  const [resuming, setResuming] = useState(false);
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function pause() {
    setBusy(true);
    setError(null);
    try {
      await mutate<SettingsResponse>("/api/v1/settings/autonomy/pause", { method: "POST" });
      router.refresh();
    } catch {
      setError("Could not pause autonomy.");
    } finally {
      setBusy(false);
    }
  }

  async function resume(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const grant = await mutate<{ reauth_token: string }>("/api/v1/auth/reauth", {
        method: "POST",
        json: { password, ...(totp ? { totp_code: totp } : {}) },
      });
      await mutate<SettingsResponse>("/api/v1/settings/autonomy/resume", {
        method: "POST",
        headers: { "X-Reauth-Token": grant.reauth_token },
      });
      setPassword("");
      setTotp("");
      setResuming(false);
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Could not resume autonomy.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="text-sm font-medium">Autonomous execution</p>
          <p className="text-xs text-muted">
            {paused
              ? "Stopped. No autonomous action will run."
              : "Active within your operating mode and limits."}
          </p>
        </div>
        <Badge tone={paused ? "warn" : "ok"}>{paused ? "Paused" : "Running"}</Badge>
      </div>

      {paused ? (
        resuming ? (
          <form onSubmit={resume} className="space-y-3 rounded-lg border border-line p-3">
            <p className="text-xs text-muted">
              Re-authenticate to resume. This grant is single-use and expires quickly.
            </p>
            <div>
              <label className="label" htmlFor="resume-password">
                Password
              </label>
              <input
                id="resume-password"
                type="password"
                autoComplete="current-password"
                required
                className="input"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </div>
            {totpEnabled ? (
              <div>
                <label className="label" htmlFor="resume-totp">
                  Authentication code
                </label>
                <input
                  id="resume-totp"
                  inputMode="numeric"
                  maxLength={6}
                  className="input font-mono tracking-[0.3em]"
                  value={totp}
                  onChange={(event) => setTotp(event.target.value.replace(/\D/g, "").slice(0, 6))}
                  placeholder="000000"
                />
              </div>
            ) : null}
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={busy}>
                {busy ? "Resuming…" : "Confirm resume"}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => setResuming(false)}
                disabled={busy}
              >
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <Button size="sm" onClick={() => setResuming(true)}>
            Resume autonomy
          </Button>
        )
      ) : (
        <Button size="sm" variant="danger" onClick={pause} disabled={busy}>
          {busy ? "Pausing…" : "Pause autonomy now"}
        </Button>
      )}

      {error ? <p className="text-xs text-danger">{error}</p> : null}
    </div>
  );
}
