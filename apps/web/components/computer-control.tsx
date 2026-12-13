"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
import { mutate } from "@/lib/client";

interface ComputerStatus {
  enabled: boolean;
  autonomy_paused: boolean;
  emergency_stop: boolean;
  permission_levels: { level: number; name: string }[];
  providers: Record<string, unknown>;
  tools: string[];
  safety: Record<string, boolean>;
}

interface ProcessRow {
  id?: string;
  name?: string;
  kind?: string;
  status?: string;
  command_display?: string;
}

interface AgentDeviceRow {
  id: string;
  name: string;
  paired: boolean;
  revoked: boolean;
  paused: boolean;
  online: boolean;
  agent_version: string | null;
  last_seen_at: string | null;
}

interface AgentTaskRow {
  id: string;
  capability: string;
  level: number;
  status: string;
  created_at: string | null;
  error_code: string | null;
  result?: Record<string, unknown> | null;
}

export function ComputerControlConsole() {
  const [status, setStatus] = useState<ComputerStatus | null>(null);
  const [allowedDirs, setAllowedDirs] = useState<string[]>([]);
  const [processes, setProcesses] = useState<ProcessRow[]>([]);
  const [agentDevices, setAgentDevices] = useState<AgentDeviceRow[]>([]);
  const [agentTasks, setAgentTasks] = useState<AgentTaskRow[]>([]);
  const [level3Target, setLevel3Target] = useState<AgentTaskRow | null>(null);
  const [password, setPassword] = useState("");
  const [approvalError, setApprovalError] = useState<string | null>(null);
  const [tool, setTool] = useState("fs.browse");
  const [argsJson, setArgsJson] = useState("{}");
  const [output, setOutput] = useState<unknown>(null);
  const [error, setError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [statusRow, dirs, processRows, agentDeviceRows, agentTaskRows] = await Promise.all([
        apiFetch<ComputerStatus>("/api/v1/computer/status"),
        apiFetch<{ allowed_roots: string[] }>("/api/v1/computer/allowed-directories"),
        apiFetch<{ nexora_runs: ProcessRow[] }>("/api/v1/computer/processes"),
        apiFetch<AgentDeviceRow[]>("/api/v1/computer/agent/devices").catch(() => []),
        apiFetch<AgentTaskRow[]>("/api/v1/computer/agent/tasks?limit=30").catch(() => []),
      ]);
      setStatus(statusRow);
      setAllowedDirs(dirs.allowed_roots);
      setProcesses(processRows.nexora_runs ?? []);
      setAgentDevices(agentDeviceRows);
      setAgentTasks(agentTaskRows);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load computer status.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function invoke(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    setError(null);
    let args: Record<string, unknown>;
    try {
      args = JSON.parse(argsJson || "{}");
      if (typeof args !== "object" || args === null || Array.isArray(args)) throw new Error();
    } catch {
      setFormError("Arguments must be a JSON object.");
      return;
    }
    if (!tool.trim()) {
      setFormError("Tool name is required.");
      return;
    }
    setBusy(true);
    try {
      const result = await mutate<unknown>("/api/v1/computer/invoke", { method: "POST", json: { tool: tool.trim(), args } });
      setOutput(result);
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Invocation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function emergencyStop() {
    if (!window.confirm("Emergency stop: pause autonomy, cancel active workflows, stop NEXORA-launched processes. Continue?")) return;
    setBusy(true);
    setError(null);
    try {
      const result = await mutate<unknown>("/api/v1/computer/emergency-stop", { method: "POST", json: {} });
      setOutput(result);
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Emergency stop failed.");
    } finally {
      setBusy(false);
    }
  }

  async function taskAction(taskId: string, action: "approve" | "reject" | "cancel") {
    setBusy(true);
    setError(null);
    try {
      await mutate<unknown>(`/api/v1/computer/agent/tasks/${taskId}/${action}`, { method: "POST", json: {} });
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : `Could not ${action} the task.`);
    } finally {
      setBusy(false);
    }
  }

  async function approveLevel3() {
    if (!level3Target || busy) return;
    setBusy(true);
    setApprovalError(null);
    try {
      // Fresh single-use reauth grant; consumed by the approval.
      const grant = await mutate<{ reauth_token: string }>("/api/v1/auth/reauth", {
        method: "POST",
        json: { password },
      });
      await mutate<unknown>(`/api/v1/computer/agent/tasks/${level3Target.id}/approve`, {
        method: "POST",
        json: {},
        headers: { "X-Reauth-Token": grant.reauth_token },
      });
      setLevel3Target(null);
      setPassword("");
      await load();
    } catch (caught) {
      setApprovalError(caught instanceof Error ? caught.message : "Level-3 approval failed.");
    } finally {
      setBusy(false);
    }
  }

  async function browserCommand(capability: string) {
    setBusy(true);
    setError(null);
    try {
      await mutate<unknown>("/api/v1/computer/agent/tasks", {
        method: "POST",
        json: { capability, args: {} },
      });
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Browser command failed.");
    } finally {
      setBusy(false);
    }
  }

  async function toggleAgentPause(device: AgentDeviceRow) {    setBusy(true);
    setError(null);
    try {
      await mutate<unknown>(`/api/v1/computer/agent/devices/${device.id}/pause`, {
        method: "POST",
        json: { paused: !device.paused },
      });
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not change the agent state.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">        <Badge tone={status?.autonomy_paused ? "warn" : "ok"}>{status?.autonomy_paused ? "Autonomy paused" : "Autonomy active"}</Badge>
        <Button variant="danger" onClick={() => void emergencyStop()} disabled={busy}>Emergency stop</Button>
      </div>

      {error ? <p className="rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger" role="alert">{error}</p> : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Safety posture" description="Restrictions that stay on." />
          <CardBody className="space-y-1 text-xs text-muted">
            {status?.safety ? Object.entries(status.safety).map(([key, value]) => (
              <div key={key} className="flex items-center justify-between gap-3">
                <span>{key.replace(/_/g, " ")}</span>
                <Badge tone={value ? "ok" : "warn"}>{value ? "yes" : "no"}</Badge>
              </div>
            )) : <p>Loading…</p>}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Permission levels" description="L0–L5; mutating actions require approval + re-auth." />
          <CardBody className="space-y-1 text-xs">
            {(status?.permission_levels ?? []).map((level) => (
              <div key={level.level} className="flex justify-between"><span>L{level.level}</span><span className="text-muted">{level.name}</span></div>
            ))}
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title="Allowlisted directories" description="Only these roots are reachable. No arbitrary private scanning. Protected system + secret files are blocked." />
        <CardBody>
          {allowedDirs.length === 0 ? <p className="text-sm text-muted">No directories listed.</p> : (
            <ul className="space-y-1 text-xs">{allowedDirs.map((dir) => <li key={dir} className="rounded bg-elevated px-2 py-1">{dir}</li>)}</ul>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Provider status" />
        <CardBody>
          <pre className="max-h-64 overflow-auto rounded-lg bg-elevated p-3 text-[11px]">{JSON.stringify(status?.providers ?? {}, null, 2)}</pre>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Computer-control console" description="Operations route through the central tool registry. Mutating operations create approval proposals; nothing runs without explicit approval." />
        <CardBody>
          <form className="space-y-3" onSubmit={(event) => void invoke(event)}>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="label mb-1 block" htmlFor="computer-tool">Tool</label>
                <input id="computer-tool" className="input w-full" value={tool} onChange={(e) => setTool(e.target.value)} list="computer-tools" required />
                <datalist id="computer-tools">{(status?.tools ?? []).map((name) => <option key={name} value={name} />)}</datalist>
              </div>
              <div>
                <label className="label mb-1 block" htmlFor="computer-args">Arguments (JSON)</label>
                <input id="computer-args" className="input w-full font-mono" value={argsJson} onChange={(e) => setArgsJson(e.target.value)} />
              </div>
            </div>
            <div className="flex items-center gap-3">
              <Button type="submit" size="sm" disabled={busy}>{busy ? "Working…" : "Invoke"}</Button>
              {formError ? <p className="text-xs text-danger" role="alert">{formError}</p> : null}
            </div>
          </form>
        </CardBody>
      </Card>

      {output ? (
        <Card>
          <CardHeader title="Result" />
          <CardBody><pre className="max-h-80 overflow-auto rounded-lg bg-elevated p-3 text-[11px]">{JSON.stringify(output, null, 2)}</pre></CardBody>
        </Card>
      ) : null}

      <Card>
        <CardHeader
          title="Windows Local Agent"
          description="Runs on your computer and executes only typed, approved tasks. The cloud never acts directly; pause or revoke any time."
        />
        <CardBody className="space-y-3">
          {agentDevices.length === 0 ? (
            <p className="text-sm text-muted">
              No agent paired yet. Pair one with <code>POST /api/v1/computer/agent/pair</code> and run{" "}
              <code>apps/local-agent/nexora_agent.py</code> on your Windows machine.
            </p>
          ) : (
            <ul className="space-y-2 text-sm">
              {agentDevices.map((device) => (
                <li key={device.id} className="flex flex-wrap items-center gap-2 border-t border-line pt-2">
                  <span className="font-medium">{device.name}</span>
                  <Badge tone={device.online ? "ok" : "neutral"}>{device.online ? "online" : "offline"}</Badge>
                  {device.paused ? <Badge tone="warn">paused</Badge> : null}
                  {device.revoked ? <Badge tone="danger">revoked</Badge> : null}
                  {device.agent_version ? <span className="text-xs text-muted">v{device.agent_version}</span> : null}
                  <span className="text-xs text-muted">
                    last seen {device.last_seen_at ? new Date(device.last_seen_at).toLocaleString() : "never"}
                  </span>
                  {!device.revoked ? (
                    <Button size="sm" variant="ghost" disabled={busy} onClick={() => void toggleAgentPause(device)}>
                      {device.paused ? "Resume" : "Pause"}
                    </Button>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
          <div className="border-t border-line pt-3">
            <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Recent tasks</h4>
            {agentTasks.length === 0 ? (
              <p className="text-sm text-muted">No tasks yet. Ask NEXORA: “Open YouTube” or “Check my computer RAM”.</p>
            ) : (
              <ul className="space-y-1.5 text-xs">
                {agentTasks.map((task) => (
                  <li key={task.id} className="flex flex-wrap items-center gap-2">
                    <span className="font-mono">{task.capability}</span>
                    <Badge tone={task.status === "completed" ? "ok" : task.status === "failed" ? "danger" : task.status === "pending_approval" ? "warn" : "neutral"}>
                      {task.status}
                    </Badge>
                    <span className="text-muted">L{task.level}</span>
                    {task.error_code ? <span className="text-danger">{task.error_code}</span> : null}
                    {task.status === "pending_approval" ? (
                      <>
                        <Button
                          size="sm"
                          disabled={busy}
                          onClick={() => {
                            if (task.level >= 3) {
                              setLevel3Target(task);
                              setPassword("");
                              setApprovalError(null);
                            } else {
                              void taskAction(task.id, "approve");
                            }
                          }}
                        >
                          Approve{task.level >= 3 ? " (re-auth)" : ""}
                        </Button>
                        <Button size="sm" variant="ghost" disabled={busy} onClick={() => void taskAction(task.id, "reject")}>Reject</Button>
                      </>
                    ) : null}
                    {task.status === "queued" ? (
                      <Button size="sm" variant="ghost" disabled={busy} onClick={() => void taskAction(task.id, "cancel")}>Cancel</Button>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </CardBody>
      </Card>

      {level3Target ? (
        <Card>
          <CardHeader
            title="High-impact approval (Level 3)"
            description={`${level3Target.capability} · task ${level3Target.id}`}
          />
          <CardBody className="space-y-3">
            <p className="text-xs text-muted">
              This operation is sensitive or destructive. Confirm with your password. The grant is
              single-use and expires quickly.
            </p>
            <input
              className="input w-full"
              type="password"
              autoComplete="current-password"
              placeholder="Owner password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              aria-label="Owner password for Level-3 approval"
            />
            {approvalError ? <p className="text-xs text-danger" role="alert">{approvalError}</p> : null}
            <div className="flex gap-2">
              <Button size="sm" disabled={busy || password.length === 0} onClick={() => void approveLevel3()}>
                {busy ? "Confirming…" : "Confirm & approve"}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => { setLevel3Target(null); setPassword(""); }}>
                Cancel
              </Button>
            </div>
          </CardBody>
        </Card>
      ) : null}

      <Card>
        <CardHeader
          title="Browser session"
          description="Controlled Edge/Chrome session with a NEXORA-only profile. Actions run on your Windows computer through the Local Agent."
        />
        <CardBody className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={busy} onClick={() => void browserCommand("browser.session_start")}>Start session</Button>
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => void browserCommand("browser.session_status")}>Check status</Button>
            <Button size="sm" variant="danger" disabled={busy} onClick={() => void browserCommand("browser.session_stop")}>Stop browsing</Button>
          </div>
          {(() => {
            const rows = agentTasks.filter((task) => task.capability.startsWith("browser.")).slice(0, 6);
            if (rows.length === 0) return <p className="text-sm text-muted">No browser activity yet.</p>;
            return (
              <ul className="space-y-1.5 text-xs">
                {rows.map((task) => {
                  const result = (task.result ?? {}) as { url?: string; title?: string; running?: boolean };
                  return (
                    <li key={task.id} className="flex flex-wrap items-center gap-2 border-t border-line pt-1.5">
                      <span className="font-mono">{task.capability.replace("browser.", "")}</span>
                      <Badge tone={task.status === "completed" ? "ok" : task.status === "failed" ? "danger" : task.status === "pending_approval" ? "warn" : "neutral"}>{task.status}</Badge>
                      {result.url ? <span className="truncate text-muted">{result.title || result.url}</span> : null}
                      {typeof result.running === "boolean" ? <span className="text-muted">running={String(result.running)}</span> : null}
                      {task.error_code ? <span className="text-danger">{task.error_code}</span> : null}
                    </li>
                  );
                })}
              </ul>
            );
          })()}
          <p className="text-[11px] text-muted">
            Downloads go to an approved folder. Uploads, typing and other sensitive actions always wait for your approval.
          </p>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Process tracking" description="Recorded NEXORA-launched runs + system process names/pids; secrets not exposed." />
        <CardBody>
          {loading ? <p className="text-sm text-muted">Loading…</p> : processes.length === 0 ? <p className="text-sm text-muted">No recorded processes.</p> : (
            <ul className="space-y-1 text-xs">
              {processes.map((proc, index) => (
                <li key={proc.id ?? index} className="flex justify-between border-t border-line py-1.5"><span className="truncate">{proc.name ?? proc.command_display ?? "process"}</span><Badge tone="neutral">{proc.status ?? proc.kind ?? ""}</Badge></li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
