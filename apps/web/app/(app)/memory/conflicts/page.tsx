"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ApiRequestError } from "@/lib/api";
import {
  getMemory,
  listConflicts,
  resolveConflict,
  type MemoryConflictRecord,
  type MemoryItemRecord,
} from "@/lib/memory";

const RESOLUTIONS = [
  { value: "kept_a", label: "Keep Memory A (archive B)" },
  { value: "kept_b", label: "Keep Memory B (archive A)" },
  { value: "merged", label: "Merge into approved statement" },
  { value: "dismissed", label: "Dismiss (keep both)" },
];

type EnrichedConflict = {
  conflict: MemoryConflictRecord;
  memoryA: MemoryItemRecord | null;
  memoryB: MemoryItemRecord | null;
  restricted: boolean;
};

export default function MemoryConflictsPage() {
  const [items, setItems] = useState<EnrichedConflict[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [resolvingId, setResolvingId] = useState<string | null>(null);
  const [includeSensitive, setIncludeSensitive] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const conflicts = await listConflicts("open");
      const enriched = await Promise.all(
        conflicts.map(async (conflict) => {
          const [resA, resB] = await Promise.allSettled([
            getMemory(conflict.memory_a_id, includeSensitive),
            getMemory(conflict.memory_b_id, includeSensitive),
          ]);
          const restricted =
            (resA.status === "rejected" &&
              resA.reason instanceof ApiRequestError &&
              resA.reason.code === "SENSITIVE_ACCESS_REQUIRED") ||
            (resB.status === "rejected" &&
              resB.reason instanceof ApiRequestError &&
              resB.reason.code === "SENSITIVE_ACCESS_REQUIRED");
          return {
            conflict,
            memoryA: resA.status === "fulfilled" ? resA.value : null,
            memoryB: resB.status === "fulfilled" ? resB.value : null,
            restricted,
          };
        })
      );
      setItems(enriched);
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Failed to load conflicts");
    } finally {
      setLoading(false);
    }
  }, [includeSensitive]);

  useEffect(() => {
    load();
  }, [load]);

  const handleResolve = async (
    conflictId: string,
    resolution: string,
    note: string,
    mergedContent: string
  ) => {
    setResolvingId(conflictId);
    setError(null);
    setMessage(null);
    try {
      await resolveConflict(
        conflictId,
        resolution,
        note || undefined,
        resolution === "merged" ? mergedContent : undefined
      );
      setMessage(`Conflict resolved (${resolution}). Version history and audit log updated.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Resolution failed");
    } finally {
      setResolvingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Link href="/memory" className="text-xs text-muted hover:text-ink">
            ← Back to Memory
          </Link>
          <h1 className="mt-1 text-xl font-semibold tracking-tight">Conflicts</h1>
          <p className="mt-1 text-sm text-muted">
            Inspect both contradicting memories, compare provenance and timestamps, and choose an
            explicit resolution. Nothing is discarded silently.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-2 rounded-lg border border-line bg-surface px-3 py-1.5 text-xs cursor-pointer">
            <input
              type="checkbox"
              checked={includeSensitive}
              onChange={(e) => setIncludeSensitive(e.target.checked)}
            />
            <span>Reveal sensitive pairs (audited)</span>
          </label>
          <Button size="sm" variant="ghost" onClick={load} disabled={loading}>
            Refresh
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

      {loading ? (
        <div className="flex h-48 items-center justify-center text-muted">Loading…</div>
      ) : items.length === 0 ? (
        <Card>
          <CardBody className="py-8 text-center text-muted">
            No open conflicts. All contradictions have been resolved.
          </CardBody>
        </Card>
      ) : (
        <div className="space-y-4">
          {items.map((entry) => (
            <ConflictCard
              key={entry.conflict.id}
              entry={entry}
              resolving={resolvingId === entry.conflict.id}
              onResolve={handleResolve}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function ConflictCard({
  entry,
  resolving,
  onResolve,
}: {
  entry: EnrichedConflict;
  resolving: boolean;
  onResolve: (
    conflictId: string,
    resolution: string,
    note: string,
    mergedContent: string
  ) => Promise<void>;
}) {
  const { conflict, memoryA, memoryB, restricted } = entry;
  const [resolution, setResolution] = useState("");
  const [note, setNote] = useState("");
  const [mergedContent, setMergedContent] = useState(
    memoryA && memoryB ? `${memoryA.content}\n${memoryB.content}` : ""
  );
  const [mergeApproved, setMergeApproved] = useState(false);

  const canApply =
    Boolean(resolution) &&
    !resolving &&
    (resolution !== "merged" || (Boolean(mergedContent.trim()) && mergeApproved));

  return (
    <Card>
      <CardHeader
        title={`Conflict #${conflict.id.slice(-8)}`}
        description={`Opened ${new Date(conflict.created_at).toLocaleString()}`}
        action={<Badge tone="warn">{conflict.status}</Badge>}
      />
      <CardBody className="space-y-4">
        {restricted ? (
          <p className="text-xs text-danger">
            One or both memories are sensitive. Enable “Reveal sensitive pairs (audited)” above to
            inspect them.
          </p>
        ) : null}

        <div className="grid gap-4 md:grid-cols-2">
          <MemoryComparisonBox label="Memory A (existing)" item={memoryA} fallbackId={conflict.memory_a_id} />
          <MemoryComparisonBox label="Memory B (incoming)" item={memoryB} fallbackId={conflict.memory_b_id} />
        </div>

        <div className="border-t border-line pt-4 space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="label">Resolution</label>
              <select
                value={resolution}
                onChange={(e) => {
                  setResolution(e.target.value);
                  setMergeApproved(false);
                }}
                disabled={resolving}
                className="input w-full text-sm"
              >
                <option value="">Choose resolution…</option>
                {RESOLUTIONS.map((r) => (
                  <option key={r.value} value={r.value}>
                    {r.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">Audit note (optional)</label>
              <input
                value={note}
                onChange={(e) => setNote(e.target.value)}
                disabled={resolving}
                className="input w-full text-sm"
                placeholder="Reason for this decision…"
              />
            </div>
          </div>

          {resolution === "merged" ? (
            <div className="space-y-2 rounded-lg border border-line bg-surface p-3">
              <label className="label">Merged memory content (required)</label>
              <textarea
                value={mergedContent}
                onChange={(e) => setMergedContent(e.target.value)}
                rows={3}
                className="input w-full text-sm"
                placeholder="Write the exact combined statement to preserve…"
              />
              <label className="flex items-center gap-2 text-xs cursor-pointer">
                <input
                  type="checkbox"
                  checked={mergeApproved}
                  onChange={(e) => setMergeApproved(e.target.checked)}
                />
                <span>
                  I explicitly approve this merged content (previous versions remain in history).
                </span>
              </label>
            </div>
          ) : null}

          <div className="flex justify-end">
            <Button
              size="sm"
              disabled={!canApply}
              onClick={() => onResolve(conflict.id, resolution, note, mergedContent)}
            >
              {resolving ? "Resolving…" : "Apply resolution"}
            </Button>
          </div>
        </div>
      </CardBody>
    </Card>
  );
}

function MemoryComparisonBox({
  label,
  item,
  fallbackId,
}: {
  label: string;
  item: MemoryItemRecord | null;
  fallbackId: string;
}) {
  return (
    <div className="rounded-lg border border-line p-3 space-y-2">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] font-semibold uppercase tracking-wide text-muted">
          {label}
        </span>
        <Link href={`/memory/${fallbackId}`} className="text-xs text-accent hover:underline font-mono">
          {fallbackId.slice(-8)}
        </Link>
      </div>
      {item ? (
        <>
          <p className="text-sm whitespace-pre-wrap">{item.content}</p>
          <div className="flex flex-wrap gap-2 text-[11px] text-muted">
            <Badge tone={item.verification_status === "confirmed" ? "ok" : "warn"}>
              {item.verification_status}
            </Badge>
            <span>src: {item.source_type}</span>
            {item.source_ref ? <span>ref: {item.source_ref}</span> : null}
            <span>conf: {item.confidence != null ? item.confidence.toFixed(2) : "—"}</span>
            <span>updated: {new Date(item.updated_at).toLocaleString()}</span>
          </div>
        </>
      ) : (
        <p className="text-xs text-muted">Details restricted or unavailable.</p>
      )}
    </div>
  );
}
