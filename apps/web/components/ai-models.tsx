"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
import { mutate } from "@/lib/client";
import type {
  AgentAssignmentRecord,
  AIProviderRecord,
  FreePolicyRecord,
  ModelRecord,
} from "@/lib/types";

const ROLES = [
  "orchestrator", "research", "coding", "devops", "academic", "memory",
  "planning", "document", "vision", "voice", "classification", "verification",
] as const;

function billingTone(billing: string, verified: boolean): "ok" | "warn" | "danger" | "neutral" {
  if (billing === "free_local") return "ok";
  if (billing === "free_tier") return verified ? "ok" : "warn";
  if (billing === "paid") return "danger";
  return "neutral";
}

export function AiModelsPanel({
  initialProviders,
  initialModels,
  initialPolicy,
  initialAssignments,
}: {
  initialProviders: AIProviderRecord[];
  initialModels: ModelRecord[];
  initialPolicy: FreePolicyRecord | null;
  initialAssignments: AgentAssignmentRecord[];
}) {
  const [providers, setProviders] = useState(initialProviders);
  const [models, setModels] = useState(initialModels);
  const [policy, setPolicy] = useState(initialPolicy);
  const [assignments, setAssignments] = useState(initialAssignments);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [newModel, setNewModel] = useState({ provider_name: "groq", model_id: "", display_name: "", billing: "free_tier" });

  const reload = useCallback(async () => {
    try {
      const [p, m, pol, a] = await Promise.all([
        apiFetch<AIProviderRecord[]>("/api/v1/ai/providers"),
        apiFetch<ModelRecord[]>("/api/v1/ai/models"),
        apiFetch<FreePolicyRecord>("/api/v1/ai/free-policy"),
        apiFetch<AgentAssignmentRecord[]>("/api/v1/ai/agent-models"),
      ]);
      setProviders(p);
      setModels(m);
      setPolicy(pol);
      setAssignments(a);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not reload AI configuration.");
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  async function act(label: string, key: string, fn: () => Promise<unknown>) {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      await fn();
      setNotice(label);
      await reload();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Action failed.");
    } finally {
      setBusy(null);
    }
  }

  async function saveKey(event: FormEvent, name: string) {
    event.preventDefault();
    const key = (keys[name] ?? "").trim();
    await act(`Saved credentials for ${name} (encrypted; never shown again).`, `key-${name}`, () =>
      mutate(`/api/v1/ai/providers/${name}`, { method: "PUT", json: { api_key: key } }),
    );
    setKeys((prev) => ({ ...prev, [name]: "" }));
  }

  async function createModel(event: FormEvent) {
    event.preventDefault();
    await act("Model registered. It stays blocked until a live verify succeeds.", "create-model", () =>
      mutate("/api/v1/ai/models", {
        method: "POST",
        json: {
          provider_name: newModel.provider_name,
          model_id: newModel.model_id.trim(),
          display_name: newModel.display_name.trim() || newModel.model_id.trim(),
          billing: newModel.billing,
          hosting: newModel.provider_name === "ollama" ? "local" : "hosted",
          is_enabled: true,
        },
      }),
    );
  }

  const modelOptions = models.filter((m) => m.is_enabled);

  return (
    <div className="space-y-4">
      {error ? <p className="rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger" role="alert">{error}</p> : null}
      {notice ? <p className="rounded-lg bg-ok-soft px-3 py-2 text-xs text-ok" role="status">{notice}</p> : null}

      <Card>
        <CardHeader
          title="Free-only policy"
          description={policy?.note ?? "FREE AI FIRST. ZERO AUTOMATIC PAID API SPENDING."}
          action={<Badge tone={policy?.free_only ? "ok" : "warn"}>{policy?.free_only ? "FREE-ONLY ON" : "FREE-ONLY OFF"}</Badge>}
        />
        <CardBody className="space-y-2 text-sm">
          {policy ? (
            <>
              <p className="text-xs text-muted">
                Paid providers: {String(policy.paid_providers_enabled)} · Paid fallback: {String(policy.paid_fallback_enabled)} ·
                Max paid spend: ${policy.max_paid_spend_usd.toFixed(2)}
              </p>
              <p className="text-xs"><span className="text-muted">Routable now:</span>{" "}
                {policy.routable_models.length ? policy.routable_models.join(", ") : "none — add a verified free key or a local model"}</p>
              <p className="text-xs"><span className="text-muted">Blocked (paid / unknown / unverified):</span>{" "}
                {policy.blocked_models.length ? policy.blocked_models.join(", ") : "none"}</p>
            </>
          ) : (
            <p className="text-xs text-muted">Loading policy…</p>
          )}
          <p className="text-[11px] text-muted">
            A free-tier model becomes routable only after a successful live <strong>Verify</strong> (or passing benchmark) with your key.
            The deterministic fake provider is used only in development/tests and is never presented as a live model.
          </p>
        </CardBody>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        {providers.map((provider) => (
          <Card key={provider.name}>
            <CardHeader
              title={provider.name}
              description={provider.free_tier_note ?? provider.data_policy_note ?? undefined}
              action={
                <Badge tone={provider.billing_class === "paid" ? "danger" : provider.is_enabled ? "ok" : "neutral"}>
                  {provider.billing_class === "paid" ? "paid · locked" : provider.is_enabled ? "enabled" : "disabled"} · {provider.hosting}
                </Badge>
              }
            />
            <CardBody className="space-y-3">
              <p className="text-xs text-muted">
                {provider.configured ? `Key stored ${provider.key_hint ?? ""}` : "No key stored"}
                {provider.base_url ? ` · ${provider.base_url}` : ""} · {provider.model_count} model(s) · health: {provider.health_status}
              </p>
              {provider.name !== "fake" && provider.name !== "ollama" ? (
                <form className="flex gap-2" onSubmit={(event) => void saveKey(event, provider.name)}>
                  <input
                    type="password"
                    className="input w-full max-w-xs"
                    placeholder="API key (stored encrypted, never returned)"
                    autoComplete="off"
                    value={keys[provider.name] ?? ""}
                    onChange={(e) => setKeys((prev) => ({ ...prev, [provider.name]: e.target.value }))}
                    aria-label={`API key for ${provider.name}`}
                  />
                  <Button type="submit" size="sm" disabled={busy === `key-${provider.name}`}>Save key</Button>
                </form>
              ) : null}
              {provider.name === "ollama" ? (
                <p className="text-[11px] text-muted">Local inference needs no key. Install Ollama + one small model (e.g. llama3.2:3b) on this machine, then enable.</p>
              ) : null}
              <div className="flex flex-wrap gap-2">
                {provider.name !== "fake" ? (
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={busy !== null}
                    onClick={() => void act(`${provider.name} ${provider.is_enabled ? "disabled" : "enabled"}.`, `toggle-${provider.name}`, () =>
                      mutate(`/api/v1/ai/providers/${provider.name}`, { method: "PUT", json: { is_enabled: !provider.is_enabled } }),
                    )}
                  >
                    {provider.is_enabled ? "Disable" : "Enable"}
                  </Button>
                ) : null}
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={busy !== null || provider.name === "fake"}
                  onClick={() => void act("Discovery finished (rows land as unknown/disabled).", `discover-${provider.name}`, () =>
                    mutate("/api/v1/ai/models/discover", { method: "POST", json: { provider_name: provider.name } }),
                  )}
                >
                  Discover models
                </Button>
              </div>
            </CardBody>
          </Card>
        ))}
      </div>

      <Card>
        <CardHeader title="Model registry" description="Capabilities, billing, verification and latency. Benchmarks record real runs; failures stay visible." />
        <CardBody className="space-y-3">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead><tr className="text-muted">
                <th className="py-1 pr-2">Model</th><th className="py-1 pr-2">Billing</th><th className="py-1 pr-2">Host</th>
                <th className="py-1 pr-2">Caps</th><th className="py-1 pr-2">Verified</th><th className="py-1 pr-2">Actions</th>
              </tr></thead>
              <tbody>
                {models.map((model) => (
                  <tr key={model.id} className="border-t border-line align-top">
                    <td className="py-2 pr-2">
                      <span className="font-mono">{model.provider_name}:{model.model_id}</span>
                      <span className="block text-muted">{model.display_name} · ctx {model.context_window.toLocaleString()}{model.is_default ? " · default" : ""}{model.is_enabled ? "" : " · disabled"}</span>
                      {model.quota_note ? <span className="block text-muted">{model.quota_note}</span> : null}
                    </td>
                    <td className="py-2 pr-2"><Badge tone={billingTone(model.billing, model.is_verified_free)}>{model.billing}{model.billing === "free_tier" && !model.is_verified_free ? "?" : ""}</Badge></td>
                    <td className="py-2 pr-2">{model.hosting}</td>
                    <td className="py-2 pr-2 text-muted">
                      {[model.supports_tools && "tools", model.supports_json && "json", model.supports_coding && "code", model.supports_reasoning && "reasoning", model.supports_vision && "vision", model.supports_audio && "audio", model.supports_embedding && "embed"].filter(Boolean).join(" · ") || "—"}
                    </td>
                    <td className="py-2 pr-2 text-muted">
                      {model.last_verified_at ? `${new Date(model.last_verified_at).toLocaleString()}${model.avg_latency_ms != null ? ` · ${model.avg_latency_ms}ms` : ""}` : "not verified"}
                    </td>
                    <td className="py-2 pr-2">
                      <div className="flex flex-wrap gap-1">
                        <Button size="sm" variant="secondary" disabled={busy !== null} onClick={() => void act("Verification passed; model is now routable if free.", `verify-${model.id}`, () => mutate(`/api/v1/ai/models/${model.id}/verify`, { method: "POST", json: {} }))}>Verify</Button>
                        <Button size="sm" variant="secondary" disabled={busy !== null} onClick={() => void act("Benchmark recorded.", `bench-${model.id}`, () => mutate(`/api/v1/ai/models/${model.id}/benchmark`, { method: "POST", json: {} }))}>Benchmark</Button>
                        <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => void act("Model updated.", `model-${model.id}`, () => mutate(`/api/v1/ai/models/${model.id}`, { method: "PATCH", json: { is_enabled: !model.is_enabled } }))}>{model.is_enabled ? "Disable" : "Enable"}</Button>
                        {!model.is_default ? (
                          <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => void act("Default model updated.", `default-${model.id}`, () => mutate(`/api/v1/ai/models/${model.id}`, { method: "PATCH", json: { is_default: true } }))}>Make default</Button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <form className="flex flex-wrap items-end gap-2 border-t border-line pt-3" onSubmit={(event) => void createModel(event)}>
            <label className="text-xs text-muted">Provider
              <select className="input mt-1 block" value={newModel.provider_name} onChange={(e) => setNewModel((prev) => ({ ...prev, provider_name: e.target.value }))}>
                {providers.map((p) => <option key={p.name} value={p.name}>{p.name}</option>)}
              </select>
            </label>
            <label className="text-xs text-muted">Model ID
              <input className="input mt-1 block" required value={newModel.model_id} onChange={(e) => setNewModel((prev) => ({ ...prev, model_id: e.target.value }))} placeholder="model-id" />
            </label>
            <label className="text-xs text-muted">Billing
              <select className="input mt-1 block" value={newModel.billing} onChange={(e) => setNewModel((prev) => ({ ...prev, billing: e.target.value }))}>
                <option value="free_tier">free tier (unverified)</option>
                <option value="free_local">free local</option>
                <option value="unknown">unknown</option>
                <option value="paid">paid</option>
              </select>
            </label>
            <Button type="submit" size="sm" disabled={busy === "create-model"}>Register model</Button>
          </form>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Agent → model assignments" description="Logical roles share the one orchestrator. Assignments only order the fallback chain — permissions and approvals never change, and paid entries are skipped under free-only." />
        <CardBody className="space-y-2">
          {ROLES.map((role) => {
            const current = assignments.find((a) => a.role === role);
            const value = current?.provider_name && current?.model_id ? `${current.provider_name}:${current.model_id}` : "";
            return (
              <div key={role} className="flex flex-wrap items-center gap-2 text-sm">
                <span className="w-36 font-mono text-xs">{role}</span>
                <select
                  className="input max-w-xs flex-1"
                  value={value}
                  aria-label={`Model for ${role}`}
                  onChange={(event) => {
                    const qualified = event.target.value;
                    const [providerName, ...rest] = qualified.split(":");
                    const modelId = rest.join(":");
                    void act(`${role} assignment saved.`, `assign-${role}`, () =>
                      mutate(`/api/v1/ai/agent-models/${role}`, {
                        method: "PUT",
                        json: { provider_name: providerName || null, model_id: modelId || null, fallback_chain: [], is_enabled: true },
                      }),
                    );
                  }}
                >
                  <option value="">Auto (tier order)</option>
                  {modelOptions.map((m) => (
                    <option key={m.id} value={`${m.provider_name}:${m.model_id}`}>
                      {m.provider_name}:{m.model_id}{m.is_verified_free ? "" : " (blocked)"}
                    </option>
                  ))}
                </select>
                {current?.fallback_chain?.length ? <span className="text-[11px] text-muted">fallback: {current.fallback_chain.join(", ")}</span> : null}
              </div>
            );
          })}
        </CardBody>
      </Card>
    </div>
  );
}
