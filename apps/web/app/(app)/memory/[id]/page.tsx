"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ApiRequestError } from "@/lib/api";
import {
  archiveMemory,
  confirmMemory,
  deleteMemory,
  disputeMemory,
  getMemory,
  getMemoryConflicts,
  getMemoryLinks,
  getMemoryVersions,
  rejectMemory,
  restoreMemory,
  updateMemory,
  type MemoryConflictRecord,
  type MemoryItemRecord,
  type MemoryLinkRecord,
  type MemoryVersionRecord,
} from "@/lib/memory";

export default function MemoryDetailPage() {
  const params = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const id = params.id;
  const initialSensitive = searchParams.get("sensitive") === "1";

  const [includeSensitive, setIncludeSensitive] = useState(initialSensitive);
  const [item, setItem] = useState<MemoryItemRecord | null>(null);
  const [versions, setVersions] = useState<MemoryVersionRecord[]>([]);
  const [links, setLinks] = useState<MemoryLinkRecord[]>([]);
  const [conflicts, setConflicts] = useState<MemoryConflictRecord[]>([]);
  const [counterparts, setCounterparts] = useState<Record<string, MemoryItemRecord>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [needsSensitiveAuth, setNeedsSensitiveAuth] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  // Edit state
  const [editing, setEditing] = useState(false);
  const [editContent, setEditContent] = useState("");
  const [editCategory, setEditCategory] = useState("");
  const [editSensitivity, setEditSensitivity] = useState("normal");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    setNeedsSensitiveAuth(false);
    try {
      const [itemRow, versionRows, linkRows, conflictRows] = await Promise.all([
        getMemory(id, includeSensitive),
        getMemoryVersions(id),
        getMemoryLinks(id),
        getMemoryConflicts(id),
      ]);
      setItem(itemRow);
      setEditContent(itemRow.content);
      setEditCategory(itemRow.category);
      setEditSensitivity(itemRow.sensitivity);
      setVersions(versionRows);
      setLinks(linkRows);
      setConflicts(conflictRows);

      const otherIds = Array.from(
        new Set(
          conflictRows.map((c) => (c.memory_a_id === id ? c.memory_b_id : c.memory_a_id))
        )
      );
      if (otherIds.length > 0) {
        const fetched = await Promise.allSettled(
          otherIds.map((otherId) => getMemory(otherId, includeSensitive))
        );
        const map: Record<string, MemoryItemRecord> = {};
        for (const result of fetched) {
          if (result.status === "fulfilled") {
            map[result.value.id] = result.value;
          }
        }
        setCounterparts(map);
      } else {
        setCounterparts({});
      }
    } catch (err) {
      if (err instanceof ApiRequestError && err.code === "SENSITIVE_ACCESS_REQUIRED") {
        setNeedsSensitiveAuth(true);
      }
      setError(err instanceof ApiRequestError ? err.message : "Failed to load memory");
    } finally {
      setLoading(false);
    }
  }, [id, includeSensitive]);

  useEffect(() => {
    load();
  }, [load]);

  const handleAction = async (fn: () => Promise<unknown>, onSuccess: string) => {
    setError(null);
    setMessage(null);
    try {
      await fn();
      setMessage(onSuccess);
      await load();
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Action failed");
    }
  };

  async function handleSaveEdit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!item) return;
    setSaving(true);
    setError(null);
    setMessage(null);
    try {
      await updateMemory(item.id, {
        content: editContent,
        category: editCategory,
        sensitivity: editSensitivity,
      });
      setEditing(false);
      setMessage("Memory updated and new version snapshotted.");
      await load();
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Update failed");
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div className="flex h-[400px] items-center justify-center text-muted">Loading…</div>
    );
  }

  if (needsSensitiveAuth) {
    return (
      <div className="space-y-4">
        <Link href="/memory" className="text-xs text-muted hover:text-ink">
          ← Back to Memory
        </Link>
        <Card>
          <CardHeader
            title="Sensitive memory access"
            description="This memory is marked sensitive and hidden by default."
          />
          <CardBody className="space-y-3">
            <p className="text-sm text-muted">
              Viewing this record requires explicit authorization and will write an entry to the
              audit log.
            </p>
            <Button
              size="sm"
              onClick={() => setIncludeSensitive(true)}
            >
              Authorize & reveal memory
            </Button>
          </CardBody>
        </Card>
      </div>
    );
  }

  if (error && !item) {
    return (
      <div className="space-y-3 p-6">
        <Link href="/memory" className="text-xs text-muted hover:text-ink">
          ← Back to Memory
        </Link>
        <p className="text-danger">{error}</p>
      </div>
    );
  }

  if (!item) {
    return (
      <div className="p-6">
        <p className="text-danger">Memory not found</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Link href="/memory" className="text-xs text-muted hover:text-ink">
            ← Back to Memory
          </Link>
          <h1 className="mt-1 text-xl font-semibold tracking-tight">Memory detail</h1>
          <p className="mt-1 text-xs text-muted font-mono">ID {item.id}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button onClick={() => setEditing((v) => !v)} variant="ghost" size="sm">
            {editing ? "Cancel edit" : "Edit"}
          </Button>
          {item.source_type === "user" ? (
            <Button
              onClick={() => handleAction(() => confirmMemory(item.id), "Confirmed.")}
              disabled={item.verification_status === "confirmed"}
              size="sm"
            >
              Confirm
            </Button>
          ) : null}
          <Button
            onClick={() => handleAction(() => disputeMemory(item.id), "Disputed.")}
            disabled={item.verification_status === "disputed"}
            variant="danger"
            size="sm"
          >
            Dispute
          </Button>
          <Button
            onClick={() => handleAction(() => rejectMemory(item.id), "Rejected.")}
            variant="ghost"
            size="sm"
          >
            Reject
          </Button>
          {item.status === "archived" ? (
            <Button
              onClick={() => handleAction(() => restoreMemory(item.id), "Restored.")}
              size="sm"
            >
              Restore
            </Button>
          ) : (
            <Button
              onClick={() => handleAction(() => archiveMemory(item.id), "Archived.")}
              variant="ghost"
              size="sm"
            >
              Archive
            </Button>
          )}
          <Button
            onClick={() => {
              if (!window.confirm("Permanently delete this memory?")) return;
              handleAction(() => deleteMemory(item.id, true), "Deleted.");
            }}
            variant="danger"
            size="sm"
          >
            Delete
          </Button>
        </div>
      </div>

      {message ? (
        <div className="rounded-lg border border-ok-soft bg-ok-soft p-3 text-sm text-ok">
          {message}
        </div>
      ) : null}
      {error ? (
        <div className="rounded-lg border border-danger-soft bg-danger-soft p-3 text-sm text-danger">
          {error}
        </div>
      ) : null}

      {editing ? (
        <Card>
          <CardHeader
            title="Edit memory"
            description="Every update writes a snapshot to memory_versions before saving."
          />
          <CardBody>
            <form onSubmit={handleSaveEdit} className="space-y-3">
              <div>
                <label className="label" htmlFor="edit-content">
                  Content
                </label>
                <textarea
                  id="edit-content"
                  rows={3}
                  className="input w-full"
                  value={editContent}
                  onChange={(e) => setEditContent(e.target.value)}
                  required
                />
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="label" htmlFor="edit-category">
                    Category
                  </label>
                  <input
                    id="edit-category"
                    className="input w-full"
                    value={editCategory}
                    onChange={(e) => setEditCategory(e.target.value)}
                  />
                </div>
                <div>
                  <label className="label" htmlFor="edit-sensitivity">
                    Sensitivity
                  </label>
                  <select
                    id="edit-sensitivity"
                    className="input w-full"
                    value={editSensitivity}
                    onChange={(e) => setEditSensitivity(e.target.value)}
                  >
                    <option value="normal">normal</option>
                    <option value="private">private</option>
                    <option value="sensitive">sensitive</option>
                  </select>
                </div>
              </div>
              <Button type="submit" size="sm" disabled={saving}>
                {saving ? "Saving…" : "Save new version"}
              </Button>
            </form>
          </CardBody>
        </Card>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-12">
        <div className="lg:col-span-8 space-y-6">
          <Card>
            <CardBody>
              <div className="mb-4">
                <span className="text-[11px] uppercase tracking-wide text-muted">Content</span>
                <div className="mt-1 whitespace-pre-wrap text-sm">{item.content}</div>
              </div>
              <div className="grid gap-3 sm:grid-cols-2 text-sm">
                <div>
                  <span className="text-[11px] uppercase tracking-wide text-muted">Category</span>
                  <div className="font-medium">{item.category}</div>
                </div>
                <div>
                  <span className="text-[11px] uppercase tracking-wide text-muted">Type</span>
                  <div className="font-medium">{item.kind}</div>
                </div>
                <div>
                  <span className="text-[11px] uppercase tracking-wide text-muted">Source type</span>
                  <div className="font-medium">{item.source_type}</div>
                </div>
                <div>
                  <span className="text-[11px] uppercase tracking-wide text-muted">Source ref</span>
                  <div className="font-medium">{item.source_ref ?? "—"}</div>
                </div>
                <div>
                  <span className="text-[11px] uppercase tracking-wide text-muted">Confidence</span>
                  <div className="font-medium tabular-nums">
                    {item.confidence == null ? "—" : item.confidence.toFixed(2)}
                  </div>
                </div>
                <div>
                  <span className="text-[11px] uppercase tracking-wide text-muted">Sensitivity</span>
                  <div>
                    <Badge
                      tone={
                        item.sensitivity === "sensitive"
                          ? "danger"
                          : item.sensitivity === "private"
                            ? "warn"
                            : "neutral"
                      }
                    >
                      {item.sensitivity}
                    </Badge>
                  </div>
                </div>
                <div>
                  <span className="text-[11px] uppercase tracking-wide text-muted">Verification</span>
                  <div>
                    <Badge
                      tone={
                        item.verification_status === "confirmed"
                          ? "ok"
                          : item.verification_status === "disputed"
                            ? "warn"
                            : "neutral"
                      }
                    >
                      {item.verification_status}
                    </Badge>
                  </div>
                </div>
                <div>
                  <span className="text-[11px] uppercase tracking-wide text-muted">Lifecycle</span>
                  <div className="font-medium">{item.status}</div>
                </div>
                <div>
                  <span className="text-[11px] uppercase tracking-wide text-muted">Version</span>
                  <div className="font-medium tabular-nums">v{item.version}</div>
                </div>
                <div>
                  <span className="text-[11px] uppercase tracking-wide text-muted">Created</span>
                  <div className="font-medium">{new Date(item.created_at).toLocaleString()}</div>
                </div>
                <div>
                  <span className="text-[11px] uppercase tracking-wide text-muted">Updated</span>
                  <div className="font-medium">{new Date(item.updated_at).toLocaleString()}</div>
                </div>
                {item.source_at ? (
                  <div>
                    <span className="text-[11px] uppercase tracking-wide text-muted">Source at</span>
                    <div className="font-medium">{new Date(item.source_at).toLocaleString()}</div>
                  </div>
                ) : null}
              </div>
              {item.metadata && Object.keys(item.metadata).length > 0 ? (
                <div className="mt-4">
                  <span className="text-[11px] uppercase tracking-wide text-muted">Metadata</span>
                  <pre className="mt-1 text-xs text-muted break-all whitespace-pre-wrap">
                    {JSON.stringify(item.metadata, null, 2)}
                  </pre>
                </div>
              ) : null}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Version history"
              description="Every mutation is snapshotted; nothing is silently overwritten."
            />
            <CardBody>
              {versions.length === 0 ? (
                <p className="text-sm text-muted">No versions recorded.</p>
              ) : (
                <table className="w-full text-sm border-collapse divide-y divide-line">
                  <thead>
                    <tr className="border-b border-line text-left text-[11px] uppercase tracking-wide text-muted">
                      <th className="pb-2">Ver</th>
                      <th className="pb-2">Reason</th>
                      <th className="pb-2">Content</th>
                      <th className="pb-2">Verification</th>
                      <th className="pb-2">Created</th>
                    </tr>
                  </thead>
                  <tbody>
                    {versions.map((v) => (
                      <tr key={`${v.memory_id}-${v.version}`} className="hover:bg-elevated">
                        <td className="py-2 pr-2 font-medium tabular-nums">v{v.version}</td>
                        <td className="py-2 pr-2 text-xs">{v.reason ?? "—"}</td>
                        <td className="py-2 pr-2 text-xs max-w-[20rem] truncate">{v.content}</td>
                        <td className="py-2 pr-2">
                          <Badge tone={v.verification_status === "confirmed" ? "ok" : "neutral"}>
                            {v.verification_status}
                          </Badge>
                        </td>
                        <td className="py-2 text-[11px] text-muted">
                          {new Date(v.created_at).toLocaleString()}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </CardBody>
          </Card>
        </div>

        <div className="lg:col-span-4 space-y-6">
          <Card>
            <CardHeader
              title="Contradicting memories"
              description="Conflicts involving this memory."
            />
            <CardBody>
              {conflicts.length === 0 ? (
                <p className="text-sm text-muted">No contradictions recorded.</p>
              ) : (
                <ul className="space-y-3">
                  {conflicts.map((conflict) => {
                    const otherId =
                      conflict.memory_a_id === item.id
                        ? conflict.memory_b_id
                        : conflict.memory_a_id;
                    const other = counterparts[otherId];
                    return (
                      <li
                        key={conflict.id}
                        className="rounded-lg border border-line p-3 text-xs space-y-1.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <Badge tone={conflict.status === "open" ? "warn" : "ok"}>
                            {conflict.status}
                            {conflict.resolution ? ` · ${conflict.resolution}` : ""}
                          </Badge>
                          <Link
                            href="/memory/conflicts"
                            className="text-accent hover:underline"
                          >
                            Resolve →
                          </Link>
                        </div>
                        <p className="font-medium text-ink">
                          {other ? other.content : `Memory ${otherId.slice(-8)}`}
                        </p>
                        {other ? (
                          <p className="text-muted">
                            {other.source_type} · {other.verification_status} ·{" "}
                            {new Date(other.created_at).toLocaleString()}
                          </p>
                        ) : null}
                      </li>
                    );
                  })}
                </ul>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Related memories"
              description="Links between this memory and others."
            />
            <CardBody>
              {links.length === 0 ? (
                <p className="text-sm text-muted">No relationships recorded.</p>
              ) : (
                <ul className="space-y-2">
                  {links.map((link) => (
                    <li key={link.id} className="text-sm">
                      <span className="font-medium">{link.relation}</span>{" → "}
                      <Link
                        href={`/memory/${link.target_memory_id}`}
                        className="text-accent hover:underline font-mono text-xs"
                      >
                        {link.target_memory_id}
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}
