"use client";

import { type FormEvent, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApiRequestError } from "@/lib/api";
import { mutate } from "@/lib/client";
import type {
  AIProviderRecord,
  EmbeddingConfigRecord,
  EmbeddingReembedResult,
} from "@/lib/types";

export function AIEmbeddingsPanel({
  initialProviders,
  initialEmbedding,
}: {
  initialProviders: AIProviderRecord[];
  initialEmbedding: EmbeddingConfigRecord | null;
}) {
  const [providers, setProviders] = useState<AIProviderRecord[]>(initialProviders);
  const [embedding, setEmbedding] = useState<EmbeddingConfigRecord | null>(initialEmbedding);

  const [openAiKey, setOpenAiKey] = useState("");
  const [openAiBaseUrl, setOpenAiBaseUrl] = useState(
    initialProviders.find((p) => p.name === "openai")?.base_url ?? ""
  );
  const [selectedProvider, setSelectedProvider] = useState<"fake" | "openai">(
    initialEmbedding?.provider ?? "fake"
  );
  const [selectedModel, setSelectedModel] = useState<string>(
    initialEmbedding?.model ?? "nexora-fake-embed-1"
  );

  const [busyKey, setBusyKey] = useState(false);
  const [busyEmbed, setBusyEmbed] = useState(false);
  const [busyReembed, setBusyReembed] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const openAiRow = providers.find((p) => p.name === "openai");
  const modelOptions = (embedding?.available_models ?? []).filter(
    (m) => m.provider === selectedProvider
  );

  async function saveOpenAiCredentials(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusyKey(true);
    setError(null);
    setMessage(null);
    try {
      const updated = await mutate<AIProviderRecord>("/api/v1/ai/providers/openai", {
        method: "PUT",
        json: {
          api_key: openAiKey.trim() ? openAiKey.trim() : undefined,
          base_url: openAiBaseUrl.trim() ? openAiBaseUrl.trim() : undefined,
        },
      });
      setProviders((prev) => prev.map((row) => (row.name === "openai" ? updated : row)));
      setOpenAiKey("");
      setEmbedding((prev) => (prev ? { ...prev, openai_configured: updated.configured } : prev));
      setMessage("OpenAI credentials saved encrypted at rest.");
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Could not update provider.");
    } finally {
      setBusyKey(false);
    }
  }

  async function removeOpenAiKey() {
    setBusyKey(true);
    setError(null);
    setMessage(null);
    try {
      const updated = await mutate<AIProviderRecord>("/api/v1/ai/providers/openai", {
        method: "DELETE",
      });
      setProviders((prev) => prev.map((row) => (row.name === "openai" ? updated : row)));
      setEmbedding((prev) => (prev ? { ...prev, openai_configured: false } : prev));
      setMessage("OpenAI key removed.");
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Could not remove key.");
    } finally {
      setBusyKey(false);
    }
  }

  async function saveEmbeddingConfig(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusyEmbed(true);
    setError(null);
    setMessage(null);
    try {
      const updated = await mutate<EmbeddingConfigRecord>("/api/v1/ai/embeddings", {
        method: "PUT",
        json: { provider: selectedProvider, model: selectedModel },
      });
      setEmbedding(updated);
      setMessage(
        `Embedding model switched to ${updated.provider}:${updated.model} (${updated.dimension}d).`
      );
    } catch (err) {
      setError(
        err instanceof ApiRequestError ? err.message : "Could not update embedding provider."
      );
    } finally {
      setBusyEmbed(false);
    }
  }

  async function runReembed() {
    setBusyReembed(true);
    setError(null);
    setMessage(null);
    try {
      const res = await mutate<EmbeddingReembedResult>("/api/v1/ai/embeddings/reembed", {
        method: "POST",
      });
      setMessage(
        `Re-embedded ${res.memories_updated} memories and ${res.chunks_updated} chunks using ${res.model}.`
      );
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Re-embedding failed.");
    } finally {
      setBusyReembed(false);
    }
  }

  return (
    <div className="space-y-6">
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

      <form onSubmit={saveOpenAiCredentials} className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-sm font-medium">OpenAI credentials</p>
            <p className="text-xs text-muted">
              Encrypted with AES-256-GCM. Keys are never logged or returned in API responses.
            </p>
          </div>
          <Badge tone={openAiRow?.configured ? "ok" : "neutral"}>
            {openAiRow?.configured ? `Configured (${openAiRow.key_hint ?? "••••"})` : "Not configured"}
          </Badge>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="label" htmlFor="openai-api-key">
              API key
            </label>
            <input
              id="openai-api-key"
              type="password"
              autoComplete="off"
              className="input"
              value={openAiKey}
              onChange={(e) => setOpenAiKey(e.target.value)}
              placeholder={openAiRow?.configured ? "Leave blank to keep existing key" : "sk-..."}
            />
          </div>
          <div>
            <label className="label" htmlFor="openai-base-url">
              Custom base URL (optional)
            </label>
            <input
              id="openai-base-url"
              type="url"
              className="input"
              value={openAiBaseUrl}
              onChange={(e) => setOpenAiBaseUrl(e.target.value)}
              placeholder="https://api.openai.com/v1"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" size="sm" disabled={busyKey}>
            {busyKey ? "Saving…" : "Save OpenAI credentials"}
          </Button>
          {openAiRow?.configured ? (
            <Button
              type="button"
              size="sm"
              variant="danger"
              onClick={removeOpenAiKey}
              disabled={busyKey}
            >
              Remove key
            </Button>
          ) : null}
        </div>
      </form>

      <form onSubmit={saveEmbeddingConfig} className="space-y-4 border-t border-line pt-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-sm font-medium">Memory embedding provider</p>
            <p className="text-xs text-muted">
              Vectors are stored in pgvector vector({embedding?.dimension ?? 384}) and scoped by
              model identity so vectors from different models are never mixed.
            </p>
          </div>
          {embedding ? (
            <Badge tone="neutral">
              Active: {embedding.provider}:{embedding.model}
            </Badge>
          ) : null}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="label" htmlFor="embedding-provider">
              Provider
            </label>
            <select
              id="embedding-provider"
              className="input"
              value={selectedProvider}
              onChange={(e) => {
                const next = e.target.value as "fake" | "openai";
                setSelectedProvider(next);
                const first = (embedding?.available_models ?? []).find(
                  (m) => m.provider === next
                );
                if (first) setSelectedModel(first.model);
              }}
            >
              <option value="fake">fake (offline deterministic)</option>
              <option value="openai">openai (API key required)</option>
            </select>
          </div>
          <div>
            <label className="label" htmlFor="embedding-model">
              Model
            </label>
            <select
              id="embedding-model"
              className="input"
              value={selectedModel}
              onChange={(e) => setSelectedModel(e.target.value)}
            >
              {modelOptions.length > 0 ? (
                modelOptions.map((option) => (
                  <option key={option.model} value={option.model}>
                    {option.model} ({option.dimension}d)
                  </option>
                ))
              ) : (
                <option value={selectedModel}>{selectedModel}</option>
              )}
            </select>
          </div>
        </div>

        {embedding && Object.keys(embedding.indexed_counts).length > 0 ? (
          <div className="text-xs text-muted">
            Indexed active memories:{" "}
            {Object.entries(embedding.indexed_counts)
              .map(([modelName, count]) => `${modelName}: ${count}`)
              .join(" · ")}
          </div>
        ) : null}

        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" size="sm" disabled={busyEmbed}>
            {busyEmbed ? "Updating…" : "Apply embedding model"}
          </Button>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            onClick={runReembed}
            disabled={busyReembed}
          >
            {busyReembed ? "Re-embedding…" : "Re-embed mismatched memories"}
          </Button>
        </div>
      </form>
    </div>
  );
}
