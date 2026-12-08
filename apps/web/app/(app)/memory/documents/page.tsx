"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ApiRequestError } from "@/lib/api";
import {
  deleteDocument,
  getDocumentChunks,
  listDocuments,
  type DocumentRecord,
  type MemoryDocumentChunkRecord,
  uploadDocument,
} from "@/lib/memory";

export default function MemoryDocumentsPage() {
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [expandedDocId, setExpandedDocId] = useState<string | null>(null);
  const [chunks, setChunks] = useState<MemoryDocumentChunkRecord[]>([]);
  const [loadingChunks, setLoadingChunks] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setDocuments(await listDocuments());
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Failed to load documents");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setError(null);
    setMessage(null);
    try {
      const doc = await uploadDocument(file);
      setMessage(`“${doc.filename}” ingested (${doc.chunk_count} chunks, status: ${doc.status}).`);
      e.target.value = "";
      await load();
    } catch (err) {
      if (err instanceof ApiRequestError && err.code === "DUPLICATE_DOCUMENT") {
        setError(`Duplicate detected: ${err.message}`);
      } else {
        setError(err instanceof ApiRequestError ? err.message : "Upload failed");
      }
      e.target.value = "";
    } finally {
      setUploading(false);
    }
  };

  const handleInspectChunks = async (docId: string) => {
    if (expandedDocId === docId) {
      setExpandedDocId(null);
      setChunks([]);
      return;
    }
    setExpandedDocId(docId);
    setLoadingChunks(true);
    setError(null);
    try {
      setChunks(await getDocumentChunks(docId));
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Failed to load chunks");
    } finally {
      setLoadingChunks(false);
    }
  };

  const handleDelete = async (id: string) => {
    if (!window.confirm("Delete this document and its chunks?")) return;
    setError(null);
    setMessage(null);
    try {
      await deleteDocument(id);
      if (expandedDocId === id) {
        setExpandedDocId(null);
        setChunks([]);
      }
      setMessage("Document deleted.");
      await load();
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Delete failed");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Link href="/memory" className="text-xs text-muted hover:text-ink">
            ← Back to Memory
          </Link>
          <h1 className="mt-1 text-xl font-semibold tracking-tight">Documents</h1>
          <p className="mt-1 text-sm text-muted">
            Uploaded documents — extraction, chunking, embedding, SHA-256 dedupe, and ingestion
            status.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label className="flex items-center gap-2 rounded-lg border border-line border-dashed bg-surface px-4 py-2 text-xs font-medium text-ink hover:bg-elevated cursor-pointer">
            <svg
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth={1.5}
              className="shrink-0"
              aria-hidden="true"
            >
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
              <polyline points="7 10 12 15 17 10" />
              <line x1="12" x2="12" y1="15" y2="3" />
            </svg>
            <span>{uploading ? "Uploading…" : "Upload a document"}</span>
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx,.txt,.csv,.json,.md"
              className="sr-only"
              onChange={handleUpload}
              disabled={uploading}
            />
          </label>
          <Button onClick={load} variant="ghost" size="sm" disabled={loading}>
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

      <Card>
        <CardBody>
          {loading ? (
            <div className="flex h-64 items-center justify-center text-muted">Loading…</div>
          ) : documents.length === 0 ? (
            <div className="py-8 text-center text-muted">
              No documents uploaded yet. Supported: PDF, DOCX, TXT, CSV, JSON, Markdown (≤ 20 MB).
              Duplicate uploads are detected by SHA-256.
            </div>
          ) : (
            <div className="space-y-4">
              <div className="overflow-x-auto">
                <table className="w-full text-sm border-collapse divide-y divide-line">
                  <thead>
                    <tr className="border-b border-line text-left text-[11px] uppercase tracking-wide text-muted">
                      <th className="pb-2 font-medium">Document & SHA-256</th>
                      <th className="pb-2 font-medium">Status</th>
                      <th className="pb-2 font-medium">Chunks</th>
                      <th className="pb-2 font-medium">Size</th>
                      <th className="pb-2 font-medium">Uploaded</th>
                      <th className="pb-2 font-medium text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {documents.map((doc) => (
                      <tr key={doc.id} className="hover:bg-elevated">
                        <td className="py-3 pr-3">
                          <div className="font-medium truncate max-w-[24rem]">{doc.filename}</div>
                          <div className="text-[11px] text-muted font-mono">
                            {doc.media_type} · sha256:{doc.sha256.slice(0, 12)}…
                          </div>
                        </td>
                        <td className="py-3 pr-2">
                          <Badge
                            tone={
                              doc.status === "ready"
                                ? "ok"
                                : doc.status === "failed"
                                  ? "danger"
                                  : "neutral"
                            }
                          >
                            {doc.status}
                          </Badge>
                          {doc.error ? (
                            <div className="text-[11px] text-danger mt-0.5">{doc.error}</div>
                          ) : null}
                        </td>
                        <td className="py-3 pr-2 tabular-nums">{doc.chunk_count}</td>
                        <td className="py-3 pr-2 text-xs text-muted">
                          {(doc.size_bytes / 1024).toFixed(1)} KB
                        </td>
                        <td className="py-3 pr-2 text-xs text-muted">
                          {new Date(doc.created_at).toLocaleString()}
                        </td>
                        <td className="py-3 text-right space-x-2">
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => handleInspectChunks(doc.id)}
                          >
                            {expandedDocId === doc.id ? "Hide chunks" : "Chunks"}
                          </Button>
                          <Button
                            size="sm"
                            variant="danger"
                            onClick={() => handleDelete(doc.id)}
                          >
                            Delete
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {expandedDocId ? (
                <Card className="border border-line">
                  <CardHeader
                    title="Document chunks"
                    description="Redacted chunk text and embedding model identity."
                  />
                  <CardBody>
                    {loadingChunks ? (
                      <p className="text-sm text-muted">Loading chunks…</p>
                    ) : chunks.length === 0 ? (
                      <p className="text-sm text-muted">No chunks stored for this document.</p>
                    ) : (
                      <ul className="space-y-3">
                        {chunks.map((chunk) => (
                          <li key={chunk.id} className="rounded-lg border border-line p-3 text-xs space-y-1">
                            <div className="flex flex-wrap items-center justify-between gap-2 text-muted">
                              <span>
                                Chunk #{chunk.seq}
                                {chunk.location ? ` · ${chunk.location}` : ""}
                              </span>
                              <span>
                                {chunk.embedding_model ?? "unindexed"} (
                                {chunk.embedding_dim ?? "—"}d)
                              </span>
                            </div>
                            <p className="text-sm text-ink whitespace-pre-wrap">
                              {chunk.content_redacted}
                            </p>
                          </li>
                        ))}
                      </ul>
                    )}
                  </CardBody>
                </Card>
              ) : null}
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
