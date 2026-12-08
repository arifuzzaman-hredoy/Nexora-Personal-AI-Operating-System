"use client";

import { useCallback, useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { apiFetch, ApiRequestError } from "@/lib/api";
import { mutate } from "@/lib/client";

interface Proposal { id: string; tool: string; level: number; risk: string; preview_md: string; expires_at: string; status?: string }
interface Checkpoint { id: string; execution_id: string; title: string; description: string; kind: string; level: number; risk: string; expires_at: string }

export function ApprovalCenter() {
  const [proposals, setProposals] = useState<Proposal[]>([]);
  const [checkpoints, setCheckpoints] = useState<Checkpoint[]>([]);
  const [approveTarget, setApproveTarget] = useState<{ kind: "proposal" | "checkpoint"; id: string; title: string } | null>(null);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [approvalError, setApprovalError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [rejectingId, setRejectingId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [p, c] = await Promise.all([
        apiFetch<Proposal[]>("/api/v1/approvals"),
        apiFetch<Checkpoint[]>("/api/v1/workflows/approvals?status=pending"),
      ]);
      setProposals(p);
      setCheckpoints(c);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load approvals.");
    } finally { setLoading(false); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  async function reject(kind: "proposal" | "checkpoint", id: string) {
    setRejectingId(id); setError(null);
    try {
      if (kind === "proposal") await mutate(`/api/v1/approvals/${id}/reject`, { method: "POST", json: { note: "Rejected from Approval Center" } });
      else await mutate(`/api/v1/workflows/approvals/${id}/reject`, { method: "POST", json: { note: "Rejected from Approval Center" } });
      await load();
    } catch (caught) { setError(caught instanceof Error ? caught.message : "Could not reject."); } finally { setRejectingId(null); }
  }

  async function confirmApproval() {
    if (!approveTarget || busy) return;
    setBusy(true); setApprovalError(null);
    try {
      const grant = await mutate<{ reauth_token: string }>("/api/v1/auth/reauth", { method: "POST", json: { password } });
      if (approveTarget.kind === "proposal") {
        await mutate(`/api/v1/approvals/${approveTarget.id}/approve`, { method: "POST", json: {}, headers: { "X-Reauth-Token": grant.reauth_token } });
      } else {
        await mutate(`/api/v1/workflows/approvals/${approveTarget.id}/approve`, { method: "POST", json: {}, headers: { "X-Reauth-Token": grant.reauth_token } });
      }
      setApproveTarget(null); setPassword("");
      await load();
    } catch (caught) {
      setApprovalError(caught instanceof ApiRequestError ? caught.message : caught instanceof Error ? caught.message : "Approval failed.");
    } finally { setBusy(false); }
  }

  const total = proposals.length + checkpoints.length;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-2"><Badge tone={total > 0 ? "warn" : "neutral"}>{total}</Badge><p className="text-sm text-muted">Pending approvals. Nothing mutating runs without you. Single-use + expiration + replay protection + re-authentication.</p></div>
      {error ? <p className="rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger" role="alert">{error}</p> : null}
      {loading ? <p className="text-sm text-muted">Loading…</p> : null}

      <Card>
        <CardHeader title="Orchestrator proposals" />
        <CardBody className="space-y-3">
          {proposals.length === 0 ? <p className="text-sm text-muted">No actions waiting.</p> : proposals.map((proposal) => (
            <article key={proposal.id} className="rounded-lg border border-line p-3">
              <div className="flex items-center justify-between gap-3">
                <code className="truncate text-xs">{proposal.tool}</code>
                <Badge tone={proposal.risk === "critical" ? "danger" : proposal.risk === "high" ? "warn" : "neutral"}>{proposal.risk} · L{proposal.level}</Badge>
              </div>
              <pre className="mt-2 max-h-32 overflow-auto whitespace-pre-wrap break-words text-[10px] text-muted">{proposal.preview_md}</pre>
              <p className="mt-1 text-[11px] text-muted">Expires {new Date(proposal.expires_at).toLocaleString()}</p>
              <div className="mt-2 flex gap-2">
                <Button size="sm" onClick={() => { setApproveTarget({ kind: "proposal", id: proposal.id, title: proposal.tool }); setPassword(""); setApprovalError(null); }}>Approve</Button>
                <Button size="sm" variant="secondary" disabled={rejectingId === proposal.id} onClick={() => void reject("proposal", proposal.id)}>Reject</Button>
              </div>
            </article>
          ))}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Workflow checkpoints" />
        <CardBody className="space-y-3">
          {checkpoints.length === 0 ? <p className="text-sm text-muted">No checkpoints waiting.</p> : checkpoints.map((checkpoint) => (
            <article key={checkpoint.id} className="rounded-lg border border-line p-3">
              <div className="flex items-center justify-between gap-3"><span className="truncate text-sm font-medium">{checkpoint.title}</span><Badge tone="warn">{checkpoint.kind}</Badge></div>
              <p className="mt-1 text-xs text-muted">{checkpoint.description}</p>
              <p className="mt-1 text-[11px] text-muted">Expires {new Date(checkpoint.expires_at).toLocaleString()}</p>
              <div className="mt-2 flex gap-2">
                <Button size="sm" onClick={() => { setApproveTarget({ kind: "checkpoint", id: checkpoint.id, title: checkpoint.title }); setPassword(""); setApprovalError(null); }}>Approve</Button>
                <Button size="sm" variant="secondary" disabled={rejectingId === checkpoint.id} onClick={() => void reject("checkpoint", checkpoint.id)}>Reject</Button>
              </div>
            </article>
          ))}
        </CardBody>
      </Card>

      {approveTarget ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" role="dialog" aria-modal="true" aria-labelledby="approval-title">
          <form className="card w-full max-w-md p-5" onSubmit={(event) => { event.preventDefault(); void confirmApproval(); }}>
            <h2 id="approval-title" className="text-base font-semibold">Confirm with your password</h2>
            <p className="mt-1 text-xs text-muted">You are about to approve <code>{approveTarget.title}</code>. This grant is single-use; approval is bound to exact arguments.</p>
            <label className="label mt-4 mb-1 block" htmlFor="approval-password">Password</label>
            <input id="approval-password" type="password" className="input" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required disabled={busy} />
            {approvalError ? <p className="mt-2 text-xs text-danger" role="alert">{approvalError}</p> : null}
            <div className="mt-4 flex justify-end gap-2">
              <Button type="button" variant="secondary" onClick={() => setApproveTarget(null)} disabled={busy}>Cancel</Button>
              <Button type="submit" disabled={busy || !password}>{busy ? "Approving…" : "Approve and run"}</Button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  );
}
