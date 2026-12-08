"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApiRequestError } from "@/lib/api";
import { mutate } from "@/lib/client";
import type { TotpSetup } from "@/lib/types";

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof ApiRequestError ? err.message : fallback;
}

export function SecurityPanel({ totpEnabled }: { totpEnabled: boolean }) {
  const router = useRouter();

  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [pwBusy, setPwBusy] = useState(false);
  const [pwError, setPwError] = useState<string | null>(null);
  const [pwMessage, setPwMessage] = useState<string | null>(null);

  const [setup, setSetup] = useState<TotpSetup | null>(null);
  const [code, setCode] = useState("");
  const [totpBusy, setTotpBusy] = useState(false);
  const [totpError, setTotpError] = useState<string | null>(null);
  const [disabling, setDisabling] = useState(false);
  const [disablePassword, setDisablePassword] = useState("");

  async function changePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (next !== confirm) {
      setPwError("New passwords do not match.");
      return;
    }
    setPwBusy(true);
    setPwError(null);
    setPwMessage(null);
    try {
      await mutate<void>("/api/v1/auth/password", {
        method: "POST",
        json: { current_password: current, new_password: next },
      });
      setCurrent("");
      setNext("");
      setConfirm("");
      setPwMessage("Password updated. Every other session was signed out.");
      router.refresh();
    } catch (err) {
      setPwError(errorMessage(err, "Could not change the password."));
    } finally {
      setPwBusy(false);
    }
  }

  async function beginTotp() {
    setTotpBusy(true);
    setTotpError(null);
    try {
      const data = await mutate<TotpSetup>("/api/v1/auth/totp/setup", { method: "POST" });
      setSetup(data);
    } catch (err) {
      setTotpError(errorMessage(err, "Could not start two-factor setup."));
    } finally {
      setTotpBusy(false);
    }
  }

  async function enableTotp(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setTotpBusy(true);
    setTotpError(null);
    try {
      await mutate("/api/v1/auth/totp/enable", { method: "POST", json: { code } });
      setSetup(null);
      setCode("");
      router.refresh();
    } catch (err) {
      setTotpError(errorMessage(err, "That code did not work."));
    } finally {
      setTotpBusy(false);
    }
  }

  async function disableTotp(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setTotpBusy(true);
    setTotpError(null);
    try {
      await mutate("/api/v1/auth/totp/disable", {
        method: "POST",
        json: {
          password: disablePassword,
          ...(code ? { totp_code: code } : {}),
        },
      });
      setDisabling(false);
      setDisablePassword("");
      setCode("");
      router.refresh();
    } catch (err) {
      setTotpError(errorMessage(err, "Could not disable two-factor authentication."));
    } finally {
      setTotpBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <form onSubmit={changePassword} className="space-y-3">
        <p className="text-sm font-medium">Change password</p>
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <label className="label" htmlFor="current-password">
              Current
            </label>
            <input
              id="current-password"
              type="password"
              autoComplete="current-password"
              required
              className="input"
              value={current}
              onChange={(event) => setCurrent(event.target.value)}
            />
          </div>
          <div>
            <label className="label" htmlFor="new-password">
              New
            </label>
            <input
              id="new-password"
              type="password"
              autoComplete="new-password"
              minLength={12}
              required
              className="input"
              value={next}
              onChange={(event) => setNext(event.target.value)}
            />
          </div>
          <div>
            <label className="label" htmlFor="confirm-password">
              Confirm
            </label>
            <input
              id="confirm-password"
              type="password"
              autoComplete="new-password"
              minLength={12}
              required
              className="input"
              value={confirm}
              onChange={(event) => setConfirm(event.target.value)}
            />
          </div>
        </div>
        {pwError ? <p className="text-xs text-danger">{pwError}</p> : null}
        {pwMessage ? <p className="text-xs text-ok">{pwMessage}</p> : null}
        <div className="flex justify-end">
          <Button type="submit" size="sm" variant="secondary" disabled={pwBusy}>
            {pwBusy ? "Updating…" : "Update password"}
          </Button>
        </div>
      </form>

      <div className="border-t border-line pt-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-sm font-medium">Two-factor authentication</p>
            <p className="text-xs text-muted">Time-based codes from an authenticator app.</p>
          </div>
          <Badge tone={totpEnabled ? "ok" : "neutral"}>{totpEnabled ? "Enabled" : "Off"}</Badge>
        </div>

        {totpError ? <p className="mt-2 text-xs text-danger">{totpError}</p> : null}

        {!totpEnabled && !setup ? (
          <Button size="sm" variant="secondary" className="mt-3" onClick={beginTotp} disabled={totpBusy}>
            {totpBusy ? "Starting…" : "Set up two-factor"}
          </Button>
        ) : null}

        {!totpEnabled && setup ? (
          <form onSubmit={enableTotp} className="mt-3 space-y-3 rounded-lg border border-line p-3">
            <p className="text-xs text-muted">
              Add this secret to your authenticator app, then enter the current code.
            </p>
            <code className="block break-all rounded bg-elevated px-2 py-1.5 font-mono text-xs">
              {setup.secret}
            </code>
            <a
              href={setup.otpauth_url}
              className="inline-block text-xs font-medium text-accent underline-offset-2 hover:underline"
            >
              Open in authenticator app
            </a>
            <div>
              <label className="label" htmlFor="enable-code">
                Current code
              </label>
              <input
                id="enable-code"
                inputMode="numeric"
                maxLength={6}
                required
                className="input font-mono tracking-[0.3em]"
                value={code}
                onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))}
                placeholder="000000"
              />
            </div>
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={totpBusy}>
                {totpBusy ? "Verifying…" : "Enable"}
              </Button>
              <Button type="button" size="sm" variant="ghost" onClick={() => setSetup(null)}>
                Cancel
              </Button>
            </div>
          </form>
        ) : null}

        {totpEnabled ? (
          disabling ? (
            <form onSubmit={disableTotp} className="mt-3 space-y-3 rounded-lg border border-line p-3">
              <p className="text-xs text-warn">
                Disabling weakens account security. Confirm with your password.
              </p>
              <div>
                <label className="label" htmlFor="disable-password">
                  Password
                </label>
                <input
                  id="disable-password"
                  type="password"
                  autoComplete="current-password"
                  required
                  className="input"
                  value={disablePassword}
                  onChange={(event) => setDisablePassword(event.target.value)}
                />
              </div>
              <div>
                <label className="label" htmlFor="disable-code">
                  Current code
                </label>
                <input
                  id="disable-code"
                  inputMode="numeric"
                  maxLength={6}
                  required
                  className="input font-mono tracking-[0.3em]"
                  value={code}
                  onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))}
                  placeholder="000000"
                />
              </div>
              <div className="flex gap-2">
                <Button type="submit" size="sm" variant="danger" disabled={totpBusy}>
                  {totpBusy ? "Disabling…" : "Disable"}
                </Button>
                <Button type="button" size="sm" variant="ghost" onClick={() => setDisabling(false)}>
                  Cancel
                </Button>
              </div>
            </form>
          ) : (
            <Button
              size="sm"
              variant="ghost"
              className="mt-3"
              onClick={() => setDisabling(true)}
            >
              Disable two-factor
            </Button>
          )
        ) : null}
      </div>
    </div>
  );
}
