"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
import { mutate } from "@/lib/client";

interface Provider {
  name: string;
  display_name: string;
  auth_strategy: string;
  available_scopes: string[];
  read_scopes: string[];
  write_scopes: string[];
  write_operations_require_approval: boolean;
  read_only_first: boolean;
  homepage?: string;
  notes?: string;
  status: string;
  connection?: {
    id: string;
    status: string;
    scopes: string[];
    granted_scopes: string[];
    has_access_token: boolean;
    has_refresh_token: boolean;
    last_health_status?: string;
    last_error?: string | null;
    synced_at?: string | null;
    account_label?: string;
  } | null;
}

export function IntegrationManagement() {
  const [providers, setProviders] = useState<Provider[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [accountLabel, setAccountLabel] = useState("default");
  const [secret, setSecret] = useState(""); // authenticated Settings page only; never chat
  const [scopes, setScopes] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [linkCode, setLinkCode] = useState<string | null>(null);
  const [telegramLinked, setTelegramLinked] = useState<boolean | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setProviders(await apiFetch<Provider[]>("/api/v1/integrations"));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load integrations.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const loadTelegramLink = useCallback(async () => {
    try {
      const status = await apiFetch<{ linked: boolean }>("/api/v1/integrations/telegram/link");
      setTelegramLinked(status.linked);
    } catch {
      setTelegramLinked(null);
    }
  }, []);

  useEffect(() => {
    void loadTelegramLink();
  }, [loadTelegramLink]);

  async function mintTelegramCode() {
    setBusy(true);
    setError(null);
    try {
      const result = await mutate<{ code: string }>("/api/v1/integrations/telegram/link-code", {
        method: "POST",
        json: {},
      });
      setLinkCode(result.code);
      setNotice("Linking code minted. Send /link <code> to the NEXORA bot within 10 minutes.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not mint a linking code.");
    } finally {
      setBusy(false);
    }
  }

  async function unlinkTelegram() {
    await action("Telegram unlinked.", async () => {
      await mutate("/api/v1/integrations/telegram/link", { method: "DELETE", json: {} });
      setLinkCode(null);
      await loadTelegramLink();
    });
  }

  const current = providers.find((provider) => provider.name === selected) ?? null;

  async function action(label: string, fn: () => Promise<unknown>) {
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

  async function connect(provider: Provider, mock = false) {
    const body: Record<string, unknown> = { account_label: accountLabel || "default", mock };
    // Credentials are submitted only to this authenticated API - never in chat.
    if (secret.trim()) body.access_token = secret.trim();
    if (scopes.length) body.scopes = scopes;
    await action(mock ? "Mock connection ready." : "Connected.", () => mutate(`/api/v1/integrations/${provider.name}/credentials`, { method: "POST", json: body }));
    setSecret("");
  }

  async function onCredentialSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!current) return;
    await connect(current);
  }

  return (
    <div className="space-y-4">
      {error ? <p className="rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger" role="alert">{error}</p> : null}
      {notice ? <p className="rounded-lg bg-ok-soft px-3 py-2 text-xs text-ok" role="status">{notice}</p> : null}
      {loading ? <p className="text-sm text-muted">Loading…</p> : null}
      <div className="grid gap-4 lg:grid-cols-2">
        {providers.map((provider) => {
          const connection = provider.connection;
          const connected = provider.status === "connected" || provider.status === "mocked";
          return (
            <Card key={provider.name}>
              <CardHeader
                title={provider.display_name}
                description={provider.notes}
                action={<Badge tone={connected ? "ok" : provider.status === "error" ? "danger" : "neutral"}>{provider.status}</Badge>}
              />
              <CardBody className="space-y-3">
                <p className="text-xs text-muted">Auth: {provider.auth_strategy}</p>
                <p className="text-xs text-muted">Read-only first · write operations require explicit approval · secrets encrypted · no secrets returned</p>
                {connection?.last_error ? <p className="text-xs text-danger">{connection.last_error}</p> : null}
                {connection?.synced_at ? <p className="text-xs text-muted">Last synced {new Date(connection.synced_at).toLocaleString()}</p> : null}
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="secondary" disabled={busy} onClick={() => { setSelected(provider.name); setScopes(provider.read_scopes); }}>Configure</Button>
                  <Button size="sm" variant="secondary" disabled={busy} onClick={() => void connect(provider, true)}>Connect (mock)</Button>
                  <Button size="sm" variant="secondary" disabled={busy || !connected} onClick={() => void action("Health check done.", () => mutate(`/api/v1/integrations/${provider.name}/health-check`, { method: "POST", json: {} }))}>Health check</Button>
                  <Button size="sm" variant="secondary" disabled={busy || !connected} onClick={() => void action("Read-only sync done.", () => mutate(`/api/v1/integrations/${provider.name}/sync`, { method: "POST", json: {} }))}>Sync</Button>
                  <Button size="sm" variant="ghost" disabled={busy || !connected} onClick={() => void action("Disconnected + revoked.", () => mutate(`/api/v1/integrations/${provider.name}/disconnect`, { method: "POST", json: {} }))}>Disconnect / revoke</Button>
                </div>
              </CardBody>
            </Card>
          );
        })}
      </div>

      <Card>
        <CardHeader
          title="Telegram bot — owner linking"
          description="Only your linked Telegram account can talk to NEXORA. Unlinked users get a refusal and no data. Approvals still require web re-authentication; Telegram can only record intent."
          action={<Badge tone={telegramLinked ? "ok" : "neutral"}>{telegramLinked === null ? "unknown" : telegramLinked ? "linked" : "not linked"}</Badge>}
        />
        <CardBody className="space-y-3">
          {linkCode ? (
            <p className="text-sm">
              Send this one-time code to the bot: <code className="rounded bg-elevated px-2 py-0.5 font-mono text-sm">/link {linkCode}</code>
              <span className="ml-2 text-[11px] text-muted">Expires in 10 minutes; shown once.</span>
            </p>
          ) : (
            <p className="text-xs text-muted">Mint a code, then send <code className="rounded bg-elevated px-1">/link &lt;code&gt;</code> to your NEXORA bot. Commands: /status · /tasks · /pause · /chat · /help.</p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => void mintTelegramCode()}>Mint linking code</Button>
            <Button size="sm" variant="ghost" disabled={busy || !telegramLinked} onClick={() => void unlinkTelegram()}>Unlink Telegram</Button>
          </div>
          <p className="text-[11px] text-muted">
            Requires TELEGRAM_BOT_TOKEN + TELEGRAM_WEBHOOK_SECRET on the server and a public HTTPS webhook URL pointed at
            <code className="rounded bg-elevated px-1">/api/v1/integrations/telegram/webhook</code>. Without them the bot stays honestly unconfigured (no fake sends).
          </p>
        </CardBody>
      </Card>

      {current ? (
        <Card>
          <CardHeader title={`Configure ${current.display_name}`} description="Credentials are stored encrypted at rest on this server. Never paste secrets into chat. Leave token blank to connect in mock mode." />
          <CardBody>
            <form className="space-y-3" onSubmit={(event) => void onCredentialSubmit(event)}>
              <div>
                <label className="label mb-1 block" htmlFor="integration-account">Account label</label>
                <input id="integration-account" className="input w-full max-w-sm" value={accountLabel} onChange={(e) => setAccountLabel(e.target.value)} />
              </div>
              <div>
                <label className="label mb-1 block" htmlFor="integration-token">API token / access token</label>
                <input id="integration-token" type="password" className="input w-full max-w-sm" value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="off" placeholder="Stored encrypted; never returned" />
              </div>
              <fieldset>
                <legend className="label mb-1">Scopes (read-only first)</legend>
                <div className="flex flex-wrap gap-2">
                  {current.available_scopes.map((scope) => (
                    <label key={scope} className="flex items-center gap-1.5 rounded-lg border border-line px-2 py-1 text-xs">
                      <input type="checkbox" checked={scopes.includes(scope)} onChange={(e) => setScopes((prev) => e.target.checked ? [...prev, scope] : prev.filter((s) => s !== scope))} />
                      {scope}
                      {current.write_scopes.includes(scope) ? <Badge tone="warn">approval</Badge> : null}
                    </label>
                  ))}
                </div>
              </fieldset>
              <div className="flex gap-2">
                <Button type="submit" size="sm" disabled={busy}>Save connection</Button>
                <Button type="button" size="sm" variant="secondary" onClick={() => setSelected(null)}>Cancel</Button>
              </div>
            </form>
          </CardBody>
        </Card>
      ) : null}
    </div>
  );
}
