import assert from "node:assert/strict";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { createJiti } from "jiti";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(__dirname, "..");

const jiti = createJiti(import.meta.url, {
  alias: { "@": webRoot },
  jsx: true,
});

// Provide minimal next/navigation & next/link mocks for SSR component rendering.
globalThis.React = React;

test("MemoryDashboard renders overview stats, explorer, and empty state", async () => {
  const { default: MemoryDashboard } = await jiti.import("../components/memory/memory-dashboard.tsx");
  const html = renderToStaticMarkup(
    React.createElement(MemoryDashboard, {
      initialStats: {
        total: 12,
        confirmed: 8,
        unverified: 3,
        disputed: 1,
        archived: 2,
        documents: 4,
        open_conflicts: 1,
      },
      statsReachable: true,
    })
  );
  assert.match(html, /Memory/);
  assert.match(html, /Confirmed/);
  assert.match(html, /Disputed/);
  assert.match(html, /Conflicts \(1\)/);
  assert.match(html, /Documents \(4\)/);
  assert.match(html, /Include sensitive \(audited\)/);
  assert.match(html, /No memories found\./);
});

test("MemoryDashboard renders gracefully when stats are unreachable", async () => {
  const { default: MemoryDashboard } = await jiti.import("../components/memory/memory-dashboard.tsx");
  const html = renderToStaticMarkup(
    React.createElement(MemoryDashboard, {
      initialStats: null,
      statsReachable: false,
    })
  );
  assert.match(html, /Memory explorer/);
  assert.doesNotMatch(html, /NaN/);
});

test("MemoryConflictsPage and MemoryDocumentsPage render loading states cleanly", async () => {
  const { default: ConflictsPage } = await jiti.import("../app/(app)/memory/conflicts/page.tsx");
  const { default: DocumentsPage } = await jiti.import("../app/(app)/memory/documents/page.tsx");
  const conflictsHtml = renderToStaticMarkup(React.createElement(ConflictsPage));
  const docsHtml = renderToStaticMarkup(React.createElement(DocumentsPage));
  assert.match(conflictsHtml, /Conflicts/);
  assert.match(conflictsHtml, /Reveal sensitive pairs/);
  assert.match(docsHtml, /Documents/);
  assert.match(docsHtml, /Upload a document/);
});

test("AIEmbeddingsPanel renders provider credentials and model switching controls", async () => {
  const { AIEmbeddingsPanel } = await jiti.import("../components/settings/ai-embeddings-panel.tsx");
  const html = renderToStaticMarkup(
    React.createElement(AIEmbeddingsPanel, {
      initialProviders: [
        {
          name: "openai",
          configured: false,
          is_enabled: false,
          base_url: null,
          health_status: "unknown",
          last_checked_at: null,
          key_hint: null,
          model_count: 0,
        },
      ],
      initialEmbedding: {
        provider: "fake",
        model: "nexora-fake-embed-1",
        dimension: 384,
        openai_configured: false,
        available_models: [
          { provider: "fake", model: "nexora-fake-embed-1", dimension: 384, requires_key: false },
          { provider: "openai", model: "text-embedding-3-small", dimension: 384, requires_key: true },
        ],
        indexed_counts: { "nexora-fake-embed-1": 5 },
      },
    })
  );
  assert.match(html, /OpenAI credentials/);
  assert.match(html, /Active: fake:nexora-fake-embed-1/);
  assert.match(html, /nexora-fake-embed-1: 5/);
  assert.match(html, /Re-embed mismatched memories/);
});

test("lib/memory.ts builds filter queries, CSRF mutations, and surfaces 401/403 errors", async () => {
  const memoryClient = await jiti.import("../lib/memory.ts");
  const { ApiRequestError } = await jiti.import("../lib/api.ts");
  const calls = [];
  const originalFetch = globalThis.fetch;

  try {
    globalThis.fetch = async (url, init = {}) => {
      calls.push({ url: String(url), init });
      if (String(url).includes("/auth/session")) {
        return new Response(
          JSON.stringify({ csrf_token: "test-csrf-token" }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      if (String(url).includes("unauthorized")) {
        return new Response(
          JSON.stringify({
            error: {
              code: "SENSITIVE_ACCESS_REQUIRED",
              message: "Explicit authorization required",
              request_id: "req-1",
              details: {},
            },
          }),
          { status: 403, headers: { "content-type": "application/json" } }
        );
      }
      return new Response(JSON.stringify([]), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    };

    await memoryClient.listMemories({
      category: "health",
      confidence_min: 0.7,
      include_sensitive: true,
      limit: 20,
    });
    const listCall = calls.find((c) => c.url.startsWith("/api/v1/memory?"));
    assert.ok(listCall);
    assert.match(listCall.url, /category=health/);
    assert.match(listCall.url, /confidence_min=0\.7/);
    assert.match(listCall.url, /include_sensitive=true/);

    await memoryClient.resolveConflict("c-1", "merged", "note-1", "Merged text");
    const resolveCall = calls.find((c) => c.url.includes("/conflicts/c-1/resolve"));
    assert.ok(resolveCall);
    assert.equal(resolveCall.init.headers["X-CSRF-Token"], "test-csrf-token");
    assert.match(String(resolveCall.init.body), /"merged_content":"Merged text"/);

    await assert.rejects(
      () => memoryClient.getMemory("unauthorized-id"),
      (err) => err instanceof ApiRequestError && err.status === 403 && err.code === "SENSITIVE_ACCESS_REQUIRED"
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});
