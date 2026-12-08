"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { ApiRequestError, apiFetch } from "@/lib/api";
import { clearCsrfCache } from "@/lib/client";
import type { LoginResponse } from "@/lib/types";

export function SetupForm() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (password !== confirm) {
      setError("Passwords do not match.");
      return;
    }
    if (password.length < 12) {
      setError("Use at least 12 characters. A passphrase is ideal.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await apiFetch<LoginResponse>("/api/v1/auth/bootstrap", {
        method: "POST",
        json: { email, password },
      });
      clearCsrfCache();
      router.replace("/dashboard");
      router.refresh();
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Could not reach the server.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      <div>
        <label className="label" htmlFor="email">
          Owner email
        </label>
        <input
          id="email"
          type="email"
          autoComplete="username"
          required
          className="input"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          placeholder="you@example.com"
        />
      </div>
      <div>
        <label className="label" htmlFor="password">
          Passphrase
        </label>
        <input
          id="password"
          type="password"
          autoComplete="new-password"
          required
          minLength={12}
          className="input"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          placeholder="At least 12 characters"
        />
      </div>
      <div>
        <label className="label" htmlFor="confirm">
          Confirm passphrase
        </label>
        <input
          id="confirm"
          type="password"
          autoComplete="new-password"
          required
          minLength={12}
          className="input"
          value={confirm}
          onChange={(event) => setConfirm(event.target.value)}
        />
      </div>

      {error ? (
        <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger">
          {error}
        </p>
      ) : null}

      <Button type="submit" disabled={busy} className="w-full">
        {busy ? "Creating account…" : "Create owner account"}
      </Button>
      <p className="text-[11px] leading-relaxed text-muted">
        This is a single-owner system. There is no sign-up beyond this step, and no password
        recovery: store your passphrase in a password manager.
      </p>
    </form>
  );
}
