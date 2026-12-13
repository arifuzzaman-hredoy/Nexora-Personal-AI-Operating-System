"use client";

import { ApiRequestError, apiFetch } from "./api";
import { getCsrfToken, mutate } from "./client";
import type {
  DocumentRecord,
  MemoryConflictRecord,
  MemoryFilters,
  MemoryGraphRecord,
  MemoryItemRecord,
  MemoryOnboardingResult,
  MemorySearchResultRecord,
  MemoryStats,
  MemoryVersionRecord,
  MemoryLinkRecord,
  MemoryDocumentChunkRecord,
} from "./types";

type Json = Record<string, unknown>;

export async function getMemoryStats(): Promise<MemoryStats> {
  return apiFetch<MemoryStats>("/api/v1/memory/stats");
}

export async function listMemories(filters: MemoryFilters): Promise<MemoryItemRecord[]> {
  const params: Record<string, string> = {};
  if (filters.category) params.category = filters.category;
  if (filters.kind) params.kind = filters.kind;
  if (filters.source_type) params.source_type = filters.source_type;
  if (filters.verification_status) params.verification_status = filters.verification_status;
  if (filters.sensitivity) params.sensitivity = filters.sensitivity;
  if (filters.status) params.status = filters.status;
  if (filters.confidence_min !== undefined)
    params.confidence_min = String(filters.confidence_min);
  if (filters.confidence_max !== undefined)
    params.confidence_max = String(filters.confidence_max);
  if (filters.include_sensitive) params.include_sensitive = "true";
  if (filters.cursor) params.cursor = filters.cursor;
  if (filters.limit !== undefined) params.limit = String(filters.limit);
  return apiFetch<MemoryItemRecord[]>(`/api/v1/memory?${new URLSearchParams(params)}`);
}

export async function searchMemories(
  q: string,
  filters: MemoryFilters,
  includeSensitive = false,
  topK = 8
): Promise<MemorySearchResultRecord[]> {
  const params: Record<string, string> = {
    q,
    include_sensitive: String(Boolean(includeSensitive || filters.include_sensitive)),
    top_k: String(topK),
  };
  if (filters.category) params.category = filters.category;
  if (filters.kind) params.kind = filters.kind;
  if (filters.source_type) params.source_type = filters.source_type;
  if (filters.verification_status) params.verification_status = filters.verification_status;
  if (filters.sensitivity) params.sensitivity = filters.sensitivity;
  return apiFetch<MemorySearchResultRecord[]>(`/api/v1/memory/search?${new URLSearchParams(params)}`);
}

export async function getMemory(
  id: string,
  includeSensitive = false
): Promise<MemoryItemRecord> {
  const suffix = includeSensitive ? "?include_sensitive=true" : "";
  return apiFetch<MemoryItemRecord>(`/api/v1/memory/${id}${suffix}`);
}

export async function getMemoryVersions(id: string): Promise<MemoryVersionRecord[]> {
  return apiFetch<MemoryVersionRecord[]>(`/api/v1/memory/${id}/versions`);
}

export async function getMemoryLinks(id: string): Promise<MemoryLinkRecord[]> {
  return apiFetch<MemoryLinkRecord[]>(`/api/v1/memory/${id}/links`);
}

export async function getMemoryConflicts(id: string): Promise<MemoryConflictRecord[]> {
  return apiFetch<MemoryConflictRecord[]>(`/api/v1/memory/${id}/conflicts`);
}

export async function createMemory(payload: Json): Promise<MemoryItemRecord> {
  return mutate<MemoryItemRecord>("/api/v1/memory", { method: "POST", json: payload });
}

export interface MemoryExportRecord {
  version: number;
  exported_at: string;
  item_count: number;
  items: Array<{
    category: string;
    kind: string;
    content: string;
    verification_status: string;
    sensitivity: string;
    [key: string]: unknown;
  }>;
}

export async function exportMemories(includeSensitive = false): Promise<MemoryExportRecord> {
  return apiFetch<MemoryExportRecord>(
    `/api/v1/memory/export?include_sensitive=${includeSensitive ? "true" : "false"}`
  );
}

export interface MemoryImportResult {
  imported_count: number;
  skipped_count: number;
  skipped: Array<{ index: string; reason: string; message: string }>;
  dry_run: boolean;
}

export async function importMemories(
  items: Array<{ category: string; content: string; kind?: string }>,
  dryRun = false
): Promise<MemoryImportResult> {
  return mutate<MemoryImportResult>("/api/v1/memory/import", {
    method: "POST",
    json: { items, dry_run: dryRun },
  });
}

export async function submitMemoryOnboarding(payload: Json): Promise<MemoryOnboardingResult> {
  return mutate<MemoryOnboardingResult>("/api/v1/memory/onboarding", {
    method: "POST",
    json: payload,
  });
}

export async function getMemoryGraph(limit = 200): Promise<MemoryGraphRecord> {
  return apiFetch<MemoryGraphRecord>(`/api/v1/memory/graph?limit=${limit}`);
}

export async function updateMemory(id: string, payload: Json): Promise<MemoryItemRecord> {
  return mutate<MemoryItemRecord>(`/api/v1/memory/${id}`, { method: "PATCH", json: payload });
}

export async function archiveMemory(id: string): Promise<MemoryItemRecord> {
  return mutate<MemoryItemRecord>(`/api/v1/memory/${id}/archive`, { method: "POST" });
}

export async function restoreMemory(id: string): Promise<MemoryItemRecord> {
  return mutate<MemoryItemRecord>(`/api/v1/memory/${id}/restore`, { method: "POST" });
}

export async function deleteMemory(id: string, force = false): Promise<void> {
  return mutate<void>(
    `/api/v1/memory/${id}/delete?force=${force ? "true" : "false"}`,
    { method: "POST" }
  );
}

export async function confirmMemory(id: string): Promise<MemoryItemRecord> {
  return mutate<MemoryItemRecord>(`/api/v1/memory/${id}/confirm`, { method: "POST" });
}

export async function disputeMemory(id: string): Promise<MemoryItemRecord> {
  return mutate<MemoryItemRecord>(`/api/v1/memory/${id}/dispute`, { method: "POST" });
}

export async function rejectMemory(id: string): Promise<MemoryItemRecord> {
  return mutate<MemoryItemRecord>(`/api/v1/memory/${id}/reject`, { method: "POST" });
}

export async function resolveConflict(
  conflictId: string,
  resolution: string,
  note?: string,
  mergedContent?: string
): Promise<MemoryConflictRecord> {
  return mutate<MemoryConflictRecord>(
    `/api/v1/memory/conflicts/${conflictId}/resolve`,
    {
      method: "POST",
      json: {
        resolution,
        note: note || undefined,
        merged_content: mergedContent || undefined,
      },
    }
  );
}

export async function listConflicts(status?: string): Promise<MemoryConflictRecord[]> {
  const params = status ? `?status=${status}` : "";
  return apiFetch<MemoryConflictRecord[]>(`/api/v1/memory/conflicts${params}`);
}

export async function uploadDocument(file: File): Promise<DocumentRecord> {
  const formData = new FormData();
  formData.append("file", file);
  const csrf = await getCsrfToken();
  const response = await fetch(`/api/v1/memory/documents`, {
    method: "POST",
    credentials: "include",
    headers: { Accept: "application/json", "X-CSRF-Token": csrf },
    body: formData,
  });
  if (!response.ok) {
    const text = await response.text();
    let payload: unknown = null;
    try { payload = text ? JSON.parse(text) : null; } catch { /* ignore */ }
    throw new ApiRequestError(
      payload && typeof payload === "object" && "error" in payload
        ? (payload as { error: { message: string } }).error.message
        : "Upload failed",
      response.status,
      "UNKNOWN",
      null
    );
  }
  return response.json();
}

export async function listDocuments(): Promise<DocumentRecord[]> {
  return apiFetch<DocumentRecord[]>("/api/v1/memory/documents");
}

export async function getDocumentChunks(documentId: string) {
  return apiFetch<{ id: string; document_id: string; user_id: string; seq: number; content: string; content_redacted: string; location: string | null; embedding_model: string | null; embedding_dim: number | null; created_at: string }[]>(
    `/api/v1/memory/documents/${documentId}/chunks`
  );
}

export async function deleteDocument(documentId: string): Promise<void> {
  return mutate<void>(`/api/v1/memory/documents/${documentId}`, { method: "DELETE" });
}

export type {
  MemoryItemRecord,
  MemoryVersionRecord,
  MemoryLinkRecord,
  MemoryConflictRecord,
  MemorySearchResultRecord,
  MemoryStats,
  MemoryGraphRecord,
  MemoryOnboardingResult,
  DocumentRecord,
  MemoryDocumentChunkRecord,
  MemoryFilters,
} from "./types";
