"use client";

import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
import { mutate } from "@/lib/client";

interface ConsentState {
  consented: boolean;
  scope: string[];
  consented_at: string | null;
  revoked_at: string | null;
}

export function HealthConsentPanel() {
  const [state, setState] = useState<ConsentState | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    try {
      setState(await apiFetch<ConsentState>("/api/v1/health/consent"));
    } catch {
      setError("Could not check consent.");
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function grant() {
    setBusy(true);
    setError(null);
    try {
      setState(await mutate<ConsentState>("/api/v1/health/consent", { method: "POST", json: { consent: true, scope: ["fitness", "wellness"] } }));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not record consent.");
    } finally {
      setBusy(false);
    }
  }

  async function revoke() {
    setBusy(true);
    setError(null);
    try {
      setState(await mutate<ConsentState>("/api/v1/health/consent/revoke", { method: "POST", json: {} }));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not revoke.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader title="Explicit consent" description="Health information is highly sensitive. It is only collected after explicit consent; retrieval is restricted; nothing crosses domains; no medical conclusions." />
      <CardBody className="space-y-3">
        <p className="text-sm text-muted">{state?.consented ? "Consent recorded." : "No active consent. Health records cannot be added until you consent."}</p>
        {error ? <p className="text-xs text-danger" role="alert">{error}</p> : null}
        <div className="flex gap-2">
          <Button size="sm" onClick={() => void grant()} disabled={busy || state?.consented === true}>Grant consent</Button>
          <Button size="sm" variant="secondary" onClick={() => void revoke()} disabled={busy || !state?.consented}>Revoke</Button>
        </div>
      </CardBody>
    </Card>
  );
}
