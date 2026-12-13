"use client";

import Link from "next/link";
import { type ChangeEvent, type FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader, Stat } from "@/components/ui/card";
import MemoryGraphPanel from "@/components/memory/memory-graph-panel";
import MemoryOnboardingPanel from "@/components/memory/memory-onboarding";
import { ApiRequestError } from "@/lib/api";
import {
  archiveMemory,
  confirmMemory,
  createMemory,
  deleteMemory,
  disputeMemory,
  exportMemories,
  getMemoryStats,
  importMemories,
  listMemories,
  restoreMemory,
  searchMemories,
  type MemoryFilters,
  type MemoryItemRecord,
  type MemorySearchResultRecord,
  type MemoryStats,
} from "@/lib/memory";

const PAGE_SIZE = 20;

const CATEGORIES = [
  "identity", "personal", "education", "academic", "career", "skills", "projects",
  "tasks", "goals", "long_term", "routines", "activities", "finance", "health",
  "relationships", "events", "preferences", "decisions", "conversations",
  "documents", "technical", "general",
];
const KINDS = [
  "fact", "preference", "event", "decision", "conversation", "insight", "note", "goal", "document",
];
const SOURCE_TYPES = ["user", "import", "ai", "integration", "document"];
const VERIFICATION_STATUSES = ["unverified", "confirmed", "disputed", "rejected"];
const SENSITIVITIES = ["normal", "private", "sensitive"];
const STATUSES = ["active", "archived"];

export default function MemoryDashboard({
  initialStats,
  statsReachable,
}: {
  initialStats: MemoryStats | null;
  statsReachable: boolean;
}) {
  const [stats, setStats] = useState<MemoryStats | null>(initialStats ?? null);
  const [query, setQuery] = useState("");
  const [filters, setFilters] = useState<MemoryFilters>({
    status: "active",
    include_sensitive: false,
  });
  const [results, setResults] = useState<MemoryItemRecord[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [searchResults, setSearchResults] = useState<MemorySearchResultRecord[]>([]);
  const [mode, setMode] = useState<"list" | "search">("list");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [graphRefreshKey, setGraphRefreshKey] = useState(0);
  const importInputRef = useRef<HTMLInputElement | null>(null);
  const [transferring, setTransferring] = useState(false);

  // Create form state
  const [showCreate, setShowCreate] = useState(false);
  const [newContent, setNewContent] = useState("");
  const [newCategory, setNewCategory] = useState("personal");
  const [newKind, setNewKind] = useState("fact");
  const [newSensitivity, setNewSensitivity] = useState("normal");
  const [newSourceRef, setNewSourceRef] = useState("");
  const [creating, setCreating] = useState(false);

  const refreshStats = useCallback(async () => {
    try {
      setStats(await getMemoryStats());
    } catch {
      if (!statsReachable) setStats(null);
    }
  }, [statsReachable]);

  const handleList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setMode("list");
      const rows = await listMemories({ ...filters, limit: PAGE_SIZE, cursor: undefined });
      setResults(rows);
      setHasMore(rows.length === PAGE_SIZE);
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Failed to load memories");
    } finally {
      setLoading(false);
    }
  }, [filters]);

  const handleLoadMore = useCallback(async () => {
    const last = results[results.length - 1];
    if (!last) return;
    setLoadingMore(true);
    setError(null);
    try {
      const nextRows = await listMemories({
        ...filters,
        limit: PAGE_SIZE,
        cursor: last.created_at,
      });
      setResults((prev) => [...prev, ...nextRows]);
      setHasMore(nextRows.length === PAGE_SIZE);
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Failed to load more memories");
    } finally {
      setLoadingMore(false);
    }
  }, [filters, results]);

  useEffect(() => {
    handleList();
  }, [handleList]);

  const handleSearch = useCallback(
    async (nextQuery: string) => {
      const trimmed = nextQuery.trim();
      if (!trimmed) {
        await handleList();
        return;
      }
      setLoading(true);
      setError(null);
      try {
        setMode("search");
        setSearchResults(
          await searchMemories(trimmed, filters, Boolean(filters.include_sensitive), 12)
        );
      } catch (err) {
        setError(err instanceof ApiRequestError ? err.message : "Search failed");
      } finally {
        setLoading(false);
      }
    },
    [filters, handleList]
  );

  async function handleExport() {
    setTransferring(true);
    setError(null);
    setMessage(null);
    try {
      const data = await exportMemories(Boolean(filters.include_sensitive));
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `nexora-memory-${new Date().toISOString().slice(0, 10)}.json`;
      anchor.click();
      URL.revokeObjectURL(url);
      setMessage(`Exported ${data.item_count} memories (owner-portable JSON).`);
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Export failed");
    } finally {
      setTransferring(false);
    }
  }

  async function handleImportFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setTransferring(true);
    setError(null);
    setMessage(null);
    try {
      const parsed = JSON.parse(await file.text()) as {
        items?: Array<{ category?: string; content?: string; kind?: string }>;
      };
      const rows = Array.isArray(parsed.items) ? parsed.items : [];
      const items = rows
        .filter((row) => row.category && row.content)
        .map((row) => ({
          category: String(row.category),
          content: String(row.content),
          kind: row.kind ? String(row.kind) : "fact",
        }));
      if (!items.length) {
        setError("No importable memories found in that file.");
        return;
      }
      const result = await importMemories(items);
      setMessage(
        `Imported ${result.imported_count}; skipped ${result.skipped_count} duplicate/conflicting.` +
          (result.skipped_count ? " Review the list on the next refresh." : "")
      );
      await Promise.all([handleList(), refreshStats()]);
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Import failed");
    } finally {
      setTransferring(false);
    }
  }

  async function handleCreate(event: FormEvent<HTMLFormElement>) {    event.preventDefault();
    if (!newContent.trim()) {
      setError("Memory content cannot be empty.");
      return;
    }
    setCreating(true);
    setError(null);
    setMessage(null);
    try {
      await createMemory({
        category: newCategory,
        kind: newKind,
        content: newContent.trim(),
        source_type: "user",
        source_ref: newSourceRef.trim() || undefined,
        sensitivity: newSensitivity,
      });
      setNewContent("");
      setNewSourceRef("");
      setShowCreate(false);
      setMessage("Memory saved with user provenance.");
      await Promise.all([handleList(), refreshStats()]);
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Could not create memory");
    } finally {
      setCreating(false);
    }
  }

  const runRowAction = useCallback(
    async (action: () => Promise<unknown>, successMsg: string) => {
      setError(null);
      setMessage(null);
      try {
        await action();
        setMessage(successMsg);
        await Promise.all([handleList(), refreshStats()]);
      } catch (err) {
        setError(err instanceof ApiRequestError ? err.message : "Action failed");
      }
    },
    [handleList, refreshStats]
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Memory</h1>
          <p className="mt-1 text-sm text-muted">
            Central knowledge store — provenance-first recall on pgvector.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href="/memory/conflicts"
            className="rounded-lg border border-line bg-surface px-3 py-1.5 text-xs font-medium hover:bg-elevated"
          >
            Conflicts {stats ? `(${stats.open_conflicts})` : ""}
          </Link>
          <Link
            href="/memory/documents"
            className="rounded-lg border border-line bg-surface px-3 py-1.5 text-xs font-medium hover:bg-elevated"
          >
            Documents {stats ? `(${stats.documents})` : ""}
          </Link>
          <Button onClick={() => setShowCreate((v) => !v)} size="sm">
            {showCreate ? "Close form" : "New memory"}
          </Button>
          <Button
            onClick={() => {
              handleList();
              refreshStats();
            }}
            variant="ghost"
            size="sm"
          >
            Refresh
          </Button>
          <Button onClick={handleExport} variant="ghost" size="sm" disabled={transferring}>
            Export JSON
          </Button>
          <Button
            onClick={() => importInputRef.current?.click()}
            variant="ghost"
            size="sm"
            disabled={transferring}
          >
            Import JSON
          </Button>
          <input
            ref={importInputRef}
            type="file"
            accept="application/json,.json"
            className="hidden"
            onChange={handleImportFile}
          />
        </div>
      </div>

      {stats ? (
        <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-7">
          <Card className="p-4">
            <Stat label="Total" value={stats.total} hint="active rows" />
          </Card>
          <Card className="p-4">
            <Stat label="Confirmed" value={stats.confirmed} hint="user-verified" />
          </Card>
          <Card className="p-4">
            <Stat label="Unverified" value={stats.unverified} hint="needs review" />
          </Card>
          <Card className="p-4">
            <Stat label="Disputed" value={stats.disputed} hint="conflicting" />
          </Card>
          <Card className="p-4">
            <Stat label="Archived" value={stats.archived} hint="preserved" />
          </Card>
          <Card className="p-4">
            <Stat label="Documents" value={stats.documents} hint="indexed" />
          </Card>
          <Card className="p-4">
            <Stat label="Conflicts" value={stats.open_conflicts} hint="open" />
          </Card>
        </div>
      ) : null}

      {showCreate ? (
        <Card>
          <CardHeader
            title="Create memory"
            description="User-authored memories start confirmed with confidence 1.00; near-duplicates are rejected and contradictions open a conflict."
          />
          <CardBody>
            <form onSubmit={handleCreate} className="space-y-4">
              <div>
                <label className="label" htmlFor="new-memory-content">
                  Content
                </label>
                <textarea
                  id="new-memory-content"
                  rows={3}
                  className="input w-full"
                  value={newContent}
                  onChange={(e) => setNewContent(e.target.value)}
                  placeholder="e.g., I prefer TypeScript strict mode and morning deep-work blocks."
                  required
                />
              </div>
              <div className="grid gap-3 sm:grid-cols-4">
                <div>
                  <label className="label" htmlFor="new-memory-category">
                    Category
                  </label>
                  <select
                    id="new-memory-category"
                    className="input w-full"
                    value={newCategory}
                    onChange={(e) => setNewCategory(e.target.value)}
                  >
                    {CATEGORIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="label" htmlFor="new-memory-kind">
                    Type
                  </label>
                  <select
                    id="new-memory-kind"
                    className="input w-full"
                    value={newKind}
                    onChange={(e) => setNewKind(e.target.value)}
                  >
                    {KINDS.map((k) => (
                      <option key={k} value={k}>
                        {k}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="label" htmlFor="new-memory-sensitivity">
                    Sensitivity
                  </label>
                  <select
                    id="new-memory-sensitivity"
                    className="input w-full"
                    value={newSensitivity}
                    onChange={(e) => setNewSensitivity(e.target.value)}
                  >
                    {SENSITIVITIES.map((s) => (
                      <option key={s} value={s}>
                        {s}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="label" htmlFor="new-memory-ref">
                    Source reference (optional)
                  </label>
                  <input
                    id="new-memory-ref"
                    className="input w-full"
                    value={newSourceRef}
                    onChange={(e) => setNewSourceRef(e.target.value)}
                    placeholder="e.g., manual note"
                  />
                </div>
              </div>
              <div className="flex items-center gap-2">
                <Button type="submit" size="sm" disabled={creating}>
                  {creating ? "Saving…" : "Save memory"}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => setShowCreate(false)}
                >
                  Cancel
                </Button>
              </div>
            </form>
          </CardBody>
        </Card>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-8">
          <ExplorerPanel
            query={query}
            setQuery={setQuery}
            filters={filters}
            setFilters={setFilters}
            onSearch={handleSearch}
            loading={loading}
          />
        </div>
        <div className="lg:col-span-4">
          <ActionsPanel stats={stats} onList={handleList} />
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <MemoryOnboardingPanel
          onImported={() => {
            void handleList();
            void refreshStats();
            setGraphRefreshKey((key) => key + 1);
          }}
        />
        <MemoryGraphPanel refreshKey={graphRefreshKey} />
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

      <Card>
        <CardHeader
          title={mode === "search" ? "Search results" : "Memory explorer"}
          description={
            mode === "search"
              ? `Hybrid vector + keyword results for “${query}”`
              : "Browse, filter, verify, and inspect provenance."
          }
        />
        <CardBody className="pb-4">
          {loading ? (
            <div className="flex h-48 items-center justify-center text-muted">Loading…</div>
          ) : mode === "search" ? (
            <MemorySearchRows results={searchResults} />
          ) : (
            <>
              <MemoryRows
                items={results}
                onConfirm={(id) => runRowAction(() => confirmMemory(id), "Memory confirmed.")}
                onDispute={(id) => runRowAction(() => disputeMemory(id), "Memory disputed.")}
                onArchive={(id) => runRowAction(() => archiveMemory(id), "Memory archived.")}
                onRestore={(id) => runRowAction(() => restoreMemory(id), "Memory restored.")}
                onDelete={(id) => {
                  if (!window.confirm("Permanently delete this memory?")) return;
                  runRowAction(() => deleteMemory(id, true), "Memory deleted.");
                }}
              />
              {hasMore ? (
                <div className="mt-4 flex justify-center">
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={handleLoadMore}
                    disabled={loadingMore}
                  >
                    {loadingMore ? "Loading…" : "Load more"}
                  </Button>
                </div>
              ) : null}
            </>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

function ExplorerPanel({
  query,
  setQuery,
  filters,
  setFilters,
  onSearch,
  loading,
}: {
  query: string;
  setQuery: (v: string) => void;
  filters: MemoryFilters;
  setFilters: (v: MemoryFilters) => void;
  onSearch: (q: string) => void;
  loading: boolean;
}) {
  const [debounceTimer, setDebounceTimer] = useState<ReturnType<typeof setTimeout> | null>(null);

  const handleSearchChange = useCallback(
    (next: string) => {
      setQuery(next);
      if (debounceTimer) clearTimeout(debounceTimer);
      const timer = setTimeout(() => {
        onSearch(next);
        setDebounceTimer(null);
      }, 300);
      setDebounceTimer(timer);
    },
    [debounceTimer, onSearch, setQuery]
  );

  const activeChips = useMemo(() => {
    const chips: Array<{ label: string; key: keyof MemoryFilters }> = [];
    if (filters.category) chips.push({ label: `Category: ${filters.category}`, key: "category" });
    if (filters.kind) chips.push({ label: `Type: ${filters.kind}`, key: "kind" });
    if (filters.source_type) chips.push({ label: `Source: ${filters.source_type}`, key: "source_type" });
    if (filters.verification_status) {
      chips.push({ label: `Status: ${filters.verification_status}`, key: "verification_status" });
    }
    if (filters.sensitivity) {
      chips.push({ label: `Sensitivity: ${filters.sensitivity}`, key: "sensitivity" });
    }
    if (filters.confidence_min !== undefined) {
      chips.push({ label: `Min conf: ${filters.confidence_min}`, key: "confidence_min" });
    }
    if (filters.confidence_max !== undefined) {
      chips.push({ label: `Max conf: ${filters.confidence_max}`, key: "confidence_max" });
    }
    return chips;
  }, [filters]);

  return (
    <Card>
      <CardBody className="space-y-4">
        <div className="flex gap-2">
          <input
            value={query}
            onChange={(e) => handleSearchChange(e.target.value)}
            placeholder="Search memories (semantic + keyword)…"
            className="input w-full"
            disabled={loading}
          />
          <Button size="sm" variant="ghost" onClick={() => onSearch(query)} disabled={loading}>
            Search
          </Button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {activeChips.map((chip) => (
            <button
              key={String(chip.key)}
              type="button"
              onClick={() => setFilters({ ...filters, [chip.key]: undefined })}
              className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-1 text-xs font-medium text-ink hover:bg-elevated"
            >
              {chip.label}
              <span aria-hidden="true">×</span>
            </button>
          ))}
          <button
            type="button"
            onClick={() => {
              setQuery("");
              setFilters({ status: "active", include_sensitive: false });
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-1 text-xs font-medium text-muted hover:bg-elevated"
          >
            Clear filters
          </button>
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <FilterSelect
            label="Category"
            value={filters.category ?? ""}
            options={CATEGORIES}
            onChange={(v) => setFilters({ ...filters, category: v || undefined })}
          />
          <FilterSelect
            label="Type"
            value={filters.kind ?? ""}
            options={KINDS}
            onChange={(v) => setFilters({ ...filters, kind: v || undefined })}
          />
          <FilterSelect
            label="Source"
            value={filters.source_type ?? ""}
            options={SOURCE_TYPES}
            onChange={(v) => setFilters({ ...filters, source_type: v || undefined })}
          />
          <FilterSelect
            label="Verification"
            value={filters.verification_status ?? ""}
            options={VERIFICATION_STATUSES}
            onChange={(v) => setFilters({ ...filters, verification_status: v || undefined })}
          />
          <FilterSelect
            label="Sensitivity"
            value={filters.sensitivity ?? ""}
            options={SENSITIVITIES}
            onChange={(v) =>
              setFilters({
                ...filters,
                sensitivity: v || undefined,
                include_sensitive: v === "sensitive" ? true : filters.include_sensitive,
              })
            }
          />
          <FilterSelect
            label="Lifecycle"
            value={filters.status ?? "active"}
            options={STATUSES}
            onChange={(v) => setFilters({ ...filters, status: v || "active" })}
          />
        </div>

        <div className="grid gap-3 sm:grid-cols-3 items-end">
          <div>
            <label className="text-[11px] uppercase tracking-wide text-muted">
              Confidence min (0–1)
            </label>
            <input
              type="number"
              min={0}
              max={1}
              step={0.05}
              className="input w-full text-sm"
              value={filters.confidence_min ?? ""}
              onChange={(e) =>
                setFilters({
                  ...filters,
                  confidence_min: e.target.value === "" ? undefined : Number(e.target.value),
                })
              }
              placeholder="0.0"
            />
          </div>
          <div>
            <label className="text-[11px] uppercase tracking-wide text-muted">
              Confidence max (0–1)
            </label>
            <input
              type="number"
              min={0}
              max={1}
              step={0.05}
              className="input w-full text-sm"
              value={filters.confidence_max ?? ""}
              onChange={(e) =>
                setFilters({
                  ...filters,
                  confidence_max: e.target.value === "" ? undefined : Number(e.target.value),
                })
              }
              placeholder="1.0"
            />
          </div>
          <label className="flex items-center gap-2 rounded-lg border border-line bg-surface px-3 py-2 text-xs cursor-pointer">
            <input
              type="checkbox"
              checked={Boolean(filters.include_sensitive)}
              onChange={(e) =>
                setFilters({ ...filters, include_sensitive: e.target.checked })
              }
            />
            <span>Include sensitive (audited)</span>
          </label>
        </div>
      </CardBody>
    </Card>
  );
}

function FilterSelect({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: string[];
  onChange: (v: string) => void;
}) {
  return (
    <div className="space-y-1">
      <label className="text-[11px] uppercase tracking-wide text-muted">{label}</label>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="input w-full text-sm"
      >
        <option value="">Any</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
    </div>
  );
}

function MemoryRows({
  items,
  onConfirm,
  onDispute,
  onArchive,
  onRestore,
  onDelete,
}: {
  items: MemoryItemRecord[];
  onConfirm: (id: string) => void;
  onDispute: (id: string) => void;
  onArchive: (id: string) => void;
  onRestore: (id: string) => void;
  onDelete: (id: string) => void;
}) {
  if (items.length === 0) {
    return <div className="py-8 text-center text-muted">No memories found.</div>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm border-collapse">
        <thead>
          <tr className="border-b border-line text-left text-[11px] uppercase tracking-wide text-muted">
            <th className="pb-2 font-medium">Memory</th>
            <th className="pb-2 font-medium">Category / Type</th>
            <th className="pb-2 font-medium">Provenance</th>
            <th className="pb-2 font-medium">Conf</th>
            <th className="pb-2 font-medium">Verification</th>
            <th className="pb-2 font-medium">Sensitivity</th>
            <th className="pb-2 font-medium text-right">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {items.map((item) => (
            <tr key={item.id} className="hover:bg-elevated group">
              <td className="py-3 pr-3">
                <Link
                  href={`/memory/${item.id}${item.sensitivity === "sensitive" ? "?sensitive=1" : ""}`}
                  className="font-medium truncate max-w-[28rem] block hover:text-accent hover:underline"
                >
                  {item.content}
                </Link>
                <div className="text-[11px] text-muted">
                  v{item.version} · {new Date(item.created_at).toLocaleString()}
                </div>
              </td>
              <td className="py-3 pr-2">
                <span className="text-muted">{item.category}</span> /{" "}
                <span className="font-medium">{item.kind}</span>
              </td>
              <td className="py-3 pr-2 text-xs text-muted">
                <div>{item.source_type}</div>
                {item.source_ref ? (
                  <div className="truncate max-w-[10rem] text-[11px]">{item.source_ref}</div>
                ) : null}
              </td>
              <td className="py-3 pr-2 tabular-nums text-xs">
                {item.confidence == null ? "—" : item.confidence.toFixed(2)}
              </td>
              <td className="py-3 pr-2">
                <Badge tone={verificationTone(item.verification_status)}>
                  {item.verification_status}
                </Badge>
              </td>
              <td className="py-3 pr-2">
                <Badge tone={sensitivityTone(item.sensitivity)}>{item.sensitivity}</Badge>
              </td>
              <td className="py-3 text-right">
                <ActionButtons
                  item={item}
                  onConfirm={onConfirm}
                  onDispute={onDispute}
                  onArchive={onArchive}
                  onRestore={onRestore}
                  onDelete={onDelete}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function MemorySearchRows({ results }: { results: MemorySearchResultRecord[] }) {
  if (results.length === 0) {
    return <div className="py-8 text-center text-muted">No matching memories.</div>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm border-collapse">
        <thead>
          <tr className="border-b border-line text-left text-[11px] uppercase tracking-wide text-muted">
            <th className="pb-2 font-medium">Content</th>
            <th className="pb-2 font-medium">Category / Type</th>
            <th className="pb-2 font-medium">Score</th>
            <th className="pb-2 font-medium">Match</th>
            <th className="pb-2 font-medium">Verification</th>
            <th className="pb-2 font-medium">Sensitivity</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {results.map((result) => (
            <tr key={result.memory_id} className="hover:bg-elevated">
              <td className="py-3 pr-3">
                <Link
                  href={`/memory/${result.memory_id}${result.sensitivity === "sensitive" ? "?sensitive=1" : ""}`}
                  className="font-medium truncate max-w-[28rem] block hover:text-accent hover:underline"
                >
                  {result.content}
                </Link>
                <div className="text-[11px] text-muted">
                  {result.source_type} · vec {result.vector_sim.toFixed(2)} · kw{" "}
                  {result.keyword_rank.toFixed(2)}
                </div>
              </td>
              <td className="py-3 pr-2">
                <span className="text-muted">{result.category}</span> /{" "}
                <span className="font-medium">{result.kind}</span>
              </td>
              <td className="py-3 pr-2 font-medium tabular-nums">{result.score.toFixed(2)}</td>
              <td className="py-3 pr-2 text-xs text-muted">{result.matched_by}</td>
              <td className="py-3 pr-2">
                <Badge tone={verificationTone(result.verification_status)}>
                  {result.verification_status}
                </Badge>
              </td>
              <td className="py-3">
                <Badge tone={sensitivityTone(result.sensitivity)}>{result.sensitivity}</Badge>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ActionButtons({
  item,
  onConfirm,
  onDispute,
  onArchive,
  onRestore,
  onDelete,
}: {
  item: MemoryItemRecord;
  onConfirm: (id: string) => void;
  onDispute: (id: string) => void;
  onArchive: (id: string) => void;
  onRestore: (id: string) => void;
  onDelete: (id: string) => void;
}) {
  const canConfirm = item.verification_status !== "confirmed" && item.source_type === "user";
  const canDispute = item.verification_status !== "disputed";
  const isArchived = item.status === "archived";

  return (
    <div className="inline-flex items-center gap-1">
      {canConfirm ? (
        <Button size="sm" variant="ghost" onClick={() => onConfirm(item.id)} title="Confirm">
          ✓
        </Button>
      ) : null}
      {canDispute ? (
        <Button size="sm" variant="ghost" onClick={() => onDispute(item.id)} title="Dispute">
          !
        </Button>
      ) : null}
      {!isArchived ? (
        <Button size="sm" variant="ghost" onClick={() => onArchive(item.id)} title="Archive">
          Archive
        </Button>
      ) : (
        <Button size="sm" variant="ghost" onClick={() => onRestore(item.id)} title="Restore">
          Restore
        </Button>
      )}
      <Button size="sm" variant="danger" onClick={() => onDelete(item.id)} title="Delete">
        ×
      </Button>
    </div>
  );
}

function verificationTone(status: string) {
  switch (status) {
    case "confirmed":
      return "ok";
    case "disputed":
      return "warn";
    case "rejected":
      return "danger";
    default:
      return "neutral";
  }
}

function sensitivityTone(sensitivity: string) {
  switch (sensitivity) {
    case "sensitive":
      return "danger";
    case "private":
      return "warn";
    default:
      return "neutral";
  }
}

function ActionsPanel({
  stats,
  onList,
}: {
  stats: MemoryStats | null;
  onList: () => void;
}) {
  return (
    <Card>
      <CardBody className="space-y-4">
        <div className="space-y-2">
          <h3 className="text-sm font-semibold">Knowledge workspaces</h3>
          <div className="flex flex-col gap-2">
            <Link
              href="/memory/conflicts"
              className="rounded-lg border border-line bg-surface px-3 py-2 text-xs font-medium hover:bg-elevated flex items-center justify-between"
            >
              <span>Resolve conflicts</span>
              <Badge tone={stats && stats.open_conflicts > 0 ? "warn" : "neutral"}>
                {stats?.open_conflicts ?? 0} open
              </Badge>
            </Link>
            <Link
              href="/memory/documents"
              className="rounded-lg border border-line bg-surface px-3 py-2 text-xs font-medium hover:bg-elevated flex items-center justify-between"
            >
              <span>Manage documents</span>
              <Badge tone="neutral">{stats?.documents ?? 0} indexed</Badge>
            </Link>
            <Button size="sm" variant="ghost" onClick={onList} className="w-full">
              Refresh list
            </Button>
          </div>
        </div>
        <div className="border-t border-line pt-4 space-y-2">
          <h3 className="text-sm font-semibold">Epistemic & security legend</h3>
          <div className="grid gap-1.5 text-xs text-muted">
            <div className="flex items-center gap-2">
              <Badge tone="ok">confirmed</Badge> user-verified fact
            </div>
            <div className="flex items-center gap-2">
              <Badge tone="neutral">unverified</Badge> AI / import / document claim
            </div>
            <div className="flex items-center gap-2">
              <Badge tone="warn">disputed</Badge> conflicting claim
            </div>
            <div className="flex items-center gap-2">
              <Badge tone="danger">sensitive</Badge> encrypted at rest, excluded by default
            </div>
          </div>
        </div>
      </CardBody>
    </Card>
  );
}
