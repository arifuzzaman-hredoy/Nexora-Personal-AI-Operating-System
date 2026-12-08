"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { ApiRequestError, apiFetch } from "@/lib/api";
import { clearCsrfCache } from "@/lib/client";
import type { LoginResponse } from "@/lib/types";

export function LoginForm() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [needsTotp, setNeedsTotp] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await apiFetch<LoginResponse>("/api/v1/auth/login", {
        method: "POST",
        json: {
          email,
          password,
          ...(totp ? { totp_code: totp } : {}),
        },
      });
      clearCsrfCache();
      router.replace("/dashboard");
      router.refresh();
    } catch (err) {
      if (err instanceof ApiRequestError) {
        if (err.code === "INVALID_TOTP") {
          setNeedsTotp(true);
          setError("Enter the 6-digit code from your authenticator app.");
        } else if (typeof err.details.locked_until === "string") {
          setError(`Too many attempts. Try again after ${new Date(err.details.locked_until).toLocaleTimeString()}.`);
        } else {
          setError(err.message);
        }
      } else {
        setError("Could not reach the server. Is the API running?");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      <div>
        <label className="label" htmlFor="email">
          Email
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
          Password
        </label>
        <input
          id="password"
          type="password"
          autoComplete="current-password"
          required
          className="input"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          placeholder="Your passphrase"
        />
      </div>

      {needsTotp ? (
        <div>
          <label className="label" htmlFor="totp">
            Authentication code
          </label>
          <input
            id="totp"
            inputMode="numeric"
            pattern="[0-9]*"
            maxLength={6}
            autoComplete="one-time-code"
            className="input font-mono tracking-[0.3em]"
            value={totp}
            onChange={(event) => setTotp(event.target.value.replace(/\D/g, "").slice(0, 6))}
            placeholder="000000"
          />
        </div>
      ) : null}

      {error ? (
        <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger">
          {error}
        </p>
      ) : null}

      <Button type="submit" disabled={busy} className="w-full">
        {busy ? "Signing in…" : "Sign in"}
      </Button>
    </form>
  );
}
