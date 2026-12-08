"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
import { mutate } from "@/lib/client";

interface WorkflowDef { id: string; name: string; status: string; version?: number; steps?: number }
interface Execution { id: string; workflow_name: string; status: string; started_at: string; error?: string | null }
interface Schedule { id: string; name: string; schedule_type: string; status: string; next_run_at: string | null; last_status?: string | null }
interface Template { name: string; title: string }

export function WorkflowMonitor() {
  const [definitions, setDefinitions] = useState<WorkflowDef[]>([]);
  const [executions, setExecutions] = useState<Execution[]>([]);
  const [schedules, setSchedules] = useState<Schedule[]>([]);
  const [templates, setTemplates] = useState<Template[]>([]);
  const [name, setName] = useState("");
  const [definitionJson, setDefinitionJson] = useState(JSON.stringify({ steps: [{ id: "health", type: "tool", tool: "system.health" }] }, null, 2));
  const [error, setError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [defs, execs, scheds, temps] = await Promise.all([
        apiFetch<WorkflowDef[]>("/api/v1/workflows/definitions"),
        apiFetch<Execution[]>("/api/v1/workflows/executions?limit=30"),
        apiFetch<Schedule[]>("/api/v1/workflows/schedules"),
        apiFetch<Template[]>("/api/v1/workflows/templates"),
      ]);
      setDefinitions(defs);
      setExecutions(execs);
      setSchedules(scheds);
      setTemplates(temps);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load workflows.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  async function createWorkflow(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    if (!name.trim()) { setFormError("Name is required."); return; }
    let definition: unknown;
    try { definition = JSON.parse(definitionJson); } catch { setFormError("Definition must be valid JSON."); return; }
    setBusy(true);
    try {
      await mutate<WorkflowDef>("/api/v1/workflows/definitions", { method: "POST", json: { name: name.trim(), definition } });
      setName("");
      await load();
    } catch (caught) {
      setFormError(caught instanceof Error ? caught.message : "Could not create workflow.");
    } finally { setBusy(false); }
  }

  async function run(id: string) { await action(() => mutate(`/api/v1/workflows/definitions/${id}/run`, { method: "POST", json: { input: {} } })); }
  async function runTemplate(template: string) { await action(() => mutate(`/api/v1/workflows/templates/${template}/run`, { method: "POST", json: { input: {} } })); }
  async function cancel(id: string) { await action(() => mutate(`/api/v1/workflows/executions/${id}/cancel`, { method: "POST", json: {} })); }
  async function pause(id: string) { await action(() => mutate(`/api/v1/workflows/executions/${id}/pause`, { method: "POST", json: {} })); }
  async function resume(id: string) { await action(() => mutate(`/api/v1/workflows/executions/${id}/resume`, { method: "POST", json: {} })); }
  async function retry(id: string) { await action(() => mutate(`/api/v1/workflows/executions/${id}/retry`, { method: "POST", json: {} })); }
  async function scheduleTick() { await action(() => mutate(`/api/v1/workflows/scheduler/tick`, { method: "POST", json: {} })); }
  async function proactiveScan() { await action(() => mutate(`/api/v1/workflows/proactive/scan`, { method: "POST", json: {} })); }

  async function action(fn: () => Promise<unknown>) {
    setBusy(true); setError(null);
    try { await fn(); await load(); } catch (caught) { setError(caught instanceof Error ? caught.message : "Action failed."); } finally { setBusy(false); }
  }

  async function emergencyStop() {
    if (!window.confirm("Cancel all active workflows + pause autonomy?")) return;
    await action(() => mutate(`/api/v1/workflows/emergency-stop`, { method: "POST", json: {} }));
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap justify-end gap-2">
        <Button size="sm" variant="secondary" onClick={() => void proactiveScan()} disabled={busy}>Proactive scan</Button>
        <Button size="sm" variant="secondary" onClick={() => void scheduleTick()} disabled={busy}>Run due schedules</Button>
        <Button size="sm" variant="danger" onClick={() => void emergencyStop()} disabled={busy}>Emergency stop</Button>
      </div>
      {error ? <p className="rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger" role="alert">{error}</p> : null}

      <Card>
        <CardHeader title="Workflow templates" />
        <CardBody className="flex flex-wrap gap-2">
          {templates.map((template) => <Button key={template.name} size="sm" variant="secondary" onClick={() => void runTemplate(template.name)} title={template.title}>{template.name}</Button>)}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Create workflow" description="Steps: tool | approval. depends_on. condition. retry. timeout. on_failure. Mutating steps require approval." />
        <CardBody>
          <form className="space-y-3" onSubmit={(event) => void createWorkflow(event)}>
            <input className="input w-full" placeholder="Workflow name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={300} />
            <textarea className="input min-h-40 w-full font-mono text-xs" value={definitionJson} onChange={(e) => setDefinitionJson(e.target.value)} />
            {formError ? <p className="text-xs text-danger" role="alert">{formError}</p> : null}
            <Button type="submit" size="sm" disabled={busy}>Create</Button>
          </form>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Definitions" />
        <CardBody>
          {loading ? <p className="text-sm text-muted">Loading…</p> : definitions.length === 0 ? <p className="text-sm text-muted">No workflows.</p> : (
            <ul className="space-y-2">
              {definitions.map((def) => (
                <li key={def.id} className="flex items-center justify-between gap-3 border-t border-line py-2">
                  <span className="truncate text-sm">{def.name} <span className="text-xs text-muted">v{def.version ?? 1}</span></span>
                  <span className="flex gap-2"><Badge tone="neutral">{def.status}</Badge><Button size="sm" onClick={() => void run(def.id)} disabled={busy}>Run</Button></span>
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Workflow monitor" description="Execution state + history; cancellation; retry; approval checkpoints in Approvals." />
        <CardBody>
          {executions.length === 0 ? <p className="text-sm text-muted">No executions.</p> : (
            <ul className="space-y-2">
              {executions.map((execution) => (
                <li key={execution.id} className="rounded-lg border border-line p-3">
                  <div className="flex items-center justify-between gap-3">
                    <span className="truncate text-sm font-medium">{execution.workflow_name}</span>
                    <Badge tone={execution.status === "completed" ? "ok" : execution.status === "failed" || execution.status === "cancelled" ? "danger" : execution.status === "awaiting_approval" ? "warn" : "neutral"}>{execution.status}</Badge>
                  </div>
                  <p className="mt-1 text-[11px] text-muted">{new Date(execution.started_at).toLocaleString()}</p>
                  {execution.error ? <p className="mt-1 text-xs text-danger">{execution.error}</p> : null}
                  <div className="mt-2 flex gap-2">
                    {(execution.status === "running" || execution.status === "awaiting_approval" || execution.status === "paused") ? <Button size="sm" variant="secondary" onClick={() => void cancel(execution.id)}>Cancel</Button> : null}
                    {execution.status === "running" || execution.status === "awaiting_approval" ? <Button size="sm" variant="secondary" onClick={() => void pause(execution.id)}>Pause</Button> : null}
                    {execution.status === "paused" ? <Button size="sm" onClick={() => void resume(execution.id)}>Resume</Button> : null}
                    {execution.status === "failed" || execution.status === "cancelled" ? <Button size="sm" variant="secondary" onClick={() => void retry(execution.id)}>Retry</Button> : null}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Scheduled automation" description="Once / interval / cron / event; persistent; reminders; recurring; project monitoring; integration sync." />
        <CardBody>
          {schedules.length === 0 ? <p className="text-sm text-muted">No schedules.</p> : (
            <ul className="space-y-1 text-xs">
              {schedules.map((schedule) => (
                <li key={schedule.id} className="flex items-center justify-between border-t border-line py-1.5">
                  <span className="truncate">{schedule.name} <span className="text-muted">({schedule.schedule_type})</span></span>
                  <span className="flex items-center gap-2"><Badge tone={schedule.status === "active" ? "ok" : "neutral"}>{schedule.status}</Badge><span className="text-muted">{schedule.next_run_at ? new Date(schedule.next_run_at).toLocaleString() : "—"}</span></span>
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
