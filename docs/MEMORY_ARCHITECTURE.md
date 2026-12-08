# NEXORA — Memory Architecture

**Status:** Proposed · **Version:** 0.1.0

---

## 1. Why memory is a subsystem, not a table

A chatbot with a vector store "remembers" by similarity. NEXORA must remember **what is true, who said it, how sure we are, when it changed, and who is allowed to see it**. That is a data governance problem with retrieval attached.

Four requirements drive the design:

1. **Provenance** — every fact traces to a source (user statement, import, document, AI inference).
2. **Epistemic honesty** — `confirmed` ≠ `unverified` ≠ `disputed`. AI guesses never silently become facts.
3. **Temporality** — "I live in Dhaka" can expire. Facts have validity windows.
4. **Access control** — the Health pack cannot read financial memories, and exports can exclude sensitive domains.

---

## 2. Memory tiers

```mermaid
flowchart LR
    subgraph L1["Working memory (ephemeral)"]
        W1["Current conversation<br/>last N turns + summary"]
    end
    subgraph L2["Episodic (structured, time-bound)"]
        E1["Daily logs, events, sessions,<br/>interactions, job runs"]
    end
    subgraph L3["Semantic (durable facts)"]
        S1["Profile, preferences, goals,<br/>relationships, skills"]
    end
    subgraph L4["Document (unstructured corpus)"]
        D1["PDFs, notes, transcripts →<br/>chunks + embeddings"]
    end
    L1 -->|"summarize on close"| L2
    L2 -->|"distill confirmed patterns"| L3
    L4 -->|"cite, never auto-assert"| L3
```

| Tier | Store | Lifetime | Retrieval |
|------|-------|----------|-----------|
| Working | Redis-free: in-process + `messages` table | session | last-k turns + rolling summary |
| Episodic | domain tables + `memory_items(kind=event)` | indefinite, prunable | time range + filters |
| Semantic | `memory_items(kind=fact/preference/goal)` | indefinite, versioned | hybrid search + graph |
| Document | `documents` + `document_chunks` | user-controlled | chunk-level hybrid search |

---

## 3. Write pipeline

```mermaid
flowchart TB
    IN["Candidate fact"] --> CLS["1. Classify<br/>kind · domain · sensitivity"]
    CLS --> SRC{"2. Source?"}
    SRC -->|user said / user typed| CONF["verification = confirmed<br/>confidence = 1.0"]
    SRC -->|imported file| IMP["verification = unverified<br/>confidence = 0.6 + source_ref"]
    SRC -->|AI inference| AI["verification = unverified<br/>confidence ≤ 0.75"]
    SRC -->|integration sync| INT["verification = unverified<br/>source = integration:name"]
    CONF --> DEDUP
    IMP --> DEDUP
    AI --> DEDUP
    INT --> DEDUP
    DEDUP["3. Deduplicate<br/>cosine > 0.92 + same domain"] --> MERGE{"Existing?"}
    MERGE -->|yes, compatible| UPD["Update + memory_versions snapshot"]
    MERGE -->|yes, contradicts| DISP["Mark disputed + link contradicts"]
    MERGE -->|no| INS["Insert + embed + index"]
    UPD --> AUD["Audit + provenance"]
    DISP --> AUD
    INS --> AUD
```

### Hard rules

| Rule | Enforcement |
|------|-------------|
| AI inference is never `confirmed` | `MemoryService.create()` rejects `verification='confirmed'` when `source='ai'` unless `confirmed_by_user=True` with an approval ID |
| Every fact has a source | `source` is NOT NULL with a CHECK constraint |
| Confidence is required for non-user sources | CHECK: `source <> 'user' → confidence IS NOT NULL` |
| Sensitivity defaults upward | Unknown domain → `private`, not `normal` |
| No silent overwrite | Updates write a `memory_versions` row first |
| Deletion is real | Soft delete + 30-day purge job; user can force-purge immediately |

---

## 4. Retrieval pipeline

```
query
 ├─ 1. Normalize (language, entities, time expressions → absolute dates)
 ├─ 2. Route: which domains does this query plausibly touch?  (rules + optional LLM)
 ├─ 3. Hybrid search per domain: vector (0.65) + BM25 (0.35)
 ├─ 4. Rerank: score × recency × verification × sensitivity_allowed
 ├─ 5. Deduplicate near-identical items (cosine > 0.95)
 ├─ 6. Budget: top-k until token budget (default 600 tokens, 8 items)
 └─ 7. Attach provenance for citations
```

**Scoring formula (published, testable):**

```
final = 0.65 * vector_sim
      + 0.35 * normalized_bm25
      + 0.10 * recency_boost      # exp(-days/180)
      + 0.05 * confirmed_boost    # 1.0 if confirmed else 0.0
      - 0.20 * disputed_penalty
```

Weights live in `settings.memory.ranking` and are covered by the golden-set eval. If a weight change degrades precision@5 below 0.85, the test fails.

**Time-awareness:** "last week", "before the exam", "yesterday" are resolved to absolute ranges before search. A query about a past state must not be answered with a superseded fact.

---

## 5. Provenance and citations

Every assistant statement about the user must carry a citation:

```json
{
  "text": "You last studied Chapter 7 on 2 December and scored 68% on the related quiz.",
  "citations": [
    {"memory_id": "018f…", "type": "memory", "verification": "confirmed"},
    {"type": "tool", "tool": "academic.get_results", "result_id": "r_82"}
  ]
}
```

If the synthesizer cannot attach a citation, the claim is dropped or explicitly marked `(unverified — not in memory)`. The verifier flags `unsupported_claim` in the run trace.

---

## 6. Contradiction handling

1. New fact vs. existing fact in the same domain with cosine > 0.85 and conflicting `structured` fields.
2. Both stay. New row gets `verification='disputed'`, link `contradicts`.
3. The user is asked once, in the next relevant interaction: *"You told me X in March; today you said Y. Which is current?"*
4. The answer promotes one to `confirmed` and sets `valid_to` on the other.
5. Until resolved, answers surface both with a warning — never a silent pick.

---

## 7. Access control

| Scope | Grants access to |
|-------|------------------|
| `memory.read.public` | profile, preferences, goals, projects |
| `memory.read.academic` | academic facts |
| `memory.read.health` | health facts — **only Health pack + user** |
| `memory.read.finance` | financial facts — **only Financial pack + user** |
| `memory.read.relationship` | contacts, personal dates |
| `memory.write.<domain>` | creating facts in that domain |
| `memory.export` | bulk export |
| `memory.erase` | deletion |

Enforcement is at the service layer: `MemoryService.search(..., scopes=ctx.scopes)` filters by `memory_scopes` join before ranking. A pack without `memory.read.health` cannot retrieve health rows even if the SQL would match.

Sensitive rows also get **field-level encryption** for free text (`content_enc` for `sensitivity IN ('health','financial')`), with the key from the master key. Search runs on embeddings + a redacted summary field, so semantic retrieval still works without decrypting everything.

---

## 8. Memory lifecycle operations

| Operation | API | Notes |
|-----------|-----|-------|
| List / filter | `GET /api/v1/memory?domain=&kind=&status=` | paginated |
| Inspect | `GET /api/v1/memory/{id}` | shows source, confidence, version history |
| Edit | `PATCH /api/v1/memory/{id}` | creates a version; verification status unchanged; content edits never establish trust |
| Confirm | `POST /api/v1/memory/{id}/confirm` | marks `confirmed` for user-originated memories; rejects non-user sources (`MEMORY_CONFIRM_REQUIRED`) |
| Dispute | `POST /api/v1/memory/{id}/dispute` | |
| Forget | `DELETE /api/v1/memory/{id}` | soft delete, 30-day purge |
| Export | `GET /api/v1/memory/export?format=json|md` | excludes secrets, includes provenance |
| Import | `POST /api/v1/memory/import` | dry-run diff first, then confirm |
| Re-embed | `POST /api/v1/memory/reembed` | after model change; versioned |

---

## 9. Document ingestion

```
file → sha256 dedupe → type detection → text extraction
     → PII/sensitivity classification (rules, not LLM-only)
     → chunking (semantic, 512±64 tokens, 15% overlap)
     → embedding (batch, rate-limited)
     → index (vector + tsvector)
     → optional summary → memory_items(kind=insight, unverified)
```

- Original files stay where they are. NEXORA stores path + hash + extracted text, not a copy, unless the user opts into a managed vault.
- Supported v0.1: `.md`, `.txt`, `.pdf`, `.docx`, `.csv`. OCR is out of scope initially (documented limitation).
- Ingestion is always an explicit action on an explicit path. No background crawling of the user's disk.

---

## 10. Evaluation

`tests/eval/` contains a 100-query golden set built from synthetic personas (not the user's real data):

| Metric | Threshold |
|--------|-----------|
| precision@5 | ≥ 0.85 |
| recall@10 | ≥ 0.80 |
| provenance accuracy (correct source cited) | ≥ 0.95 |
| contradiction detection recall | ≥ 0.90 |
| cross-scope leakage (health → finance pack) | 0 incidents |

The suite runs in CI against a seeded Postgres. A regression blocks merge.

---

## 11. Known limitations (stated honestly)

- Embedding model changes require a full re-embed; `POST /api/v1/ai/embeddings/reembed` re-embeds mismatched rows synchronously for the current corpus.
- Hybrid search quality on non-English content depends on the Postgres text-search config; only `english` and `simple` are configured initially.
- The contradiction detector is heuristic (cosine > `memory_conflict_threshold` in the same category); it will miss subtle semantic conflicts. It is designed to over-flag rather than silently merge.
- Working memory summaries can lose detail in very long conversations; the original messages remain queryable.
- Live OpenAI embedding calls have not been exercised against `api.openai.com` without an operator-supplied key (verified offline via `httpx.MockTransport`).

---

## 12. Implemented Guides (Central Memory & Knowledge Intelligence)

### 12.1 Embedding Provider Configuration
- **Protocol & Adapters:** `app/ai/embeddings/base.py` defines `EmbeddingProvider` and typed error classes (`EmbeddingAuthError`, `EmbeddingRateLimitError`, `EmbeddingTimeoutError`, `EmbeddingUnavailableError`, `EmbeddingDimensionError`).
- **Offline Fake:** `FakeEmbeddingProvider` (`nexora-fake-embed-1`, 384d feature-hashing, L2-normalized) runs with zero network or API key.
- **OpenAI Adapter:** `OpenAIEmbeddingProvider` supports `text-embedding-3-small` and `text-embedding-3-large` with native Matryoshka `dimensions=384` truncation, bounded retries honoring `Retry-After`, explicit timeouts, and strict vector-width validation.
- **Safe Switching:** Configure OpenAI credentials and switch the active embedding provider in **Settings → AI & Embeddings** (`PUT /api/v1/ai/providers/openai`, `PUT /api/v1/ai/embeddings`). Every `memory_items` and `document_chunks` row records `embedding_model` and `embedding_dim`, and retrieval filters by `embedding_model == provider.model` before cosine distance computation so vectors from different models are never mixed. Use `POST /api/v1/ai/embeddings/reembed` to re-index active rows after switching models.
- **Schema Dimension Strategy:** The pgvector columns use fixed `vector(384)`. Changing to another width (e.g., 1536) requires an Alembic migration altering `memory.memory_items.embedding` and `memory.document_chunks.embedding` plus re-embedding all existing rows.

### 12.2 Conflict Resolution Guide
1. Creating a memory in a category with cosine similarity ≥ `memory_conflict_threshold` (default `0.85`) and differing content marks the incoming item `disputed`, opens a `memory.memory_conflicts` row, and adds a `contradicts` link.
2. Open conflicts appear in **Memory → Conflicts** (`/memory/conflicts`), showing both `Memory A` and `Memory B` side-by-side with full content, provenance (`source_type`, `source_ref`), verification badge, confidence, and timestamps.
3. Supported resolutions:
   - `kept_a` / `kept_b`: promotes the chosen item to `confirmed`, snapshots versions, and archives the superseded item (`rejected`, `superseded_by`).
   - `merged`: requires explicit user-edited `merged_content` and explicit approval in the UI; updates `Memory A` with the approved text, re-embeds/re-indexes it, snapshots a `merge` version, and archives `Memory B`.
   - `dismissed`: marks the conflict resolved while keeping both memories intact.

### 12.3 Sensitivity & Privacy Model
- Levels: `normal`, `private`, `sensitive`.
- `sensitive` memories are encrypted at rest in `content_enc` using `SecretBox` (AES-256-GCM derived from `NEXORA_MASTER_KEY`), while `content_redacted` masks secret patterns.
- `GET /api/v1/memory`, `GET /api/v1/memory/{id}`, and `GET /api/v1/memory/search` exclude `sensitive` memories by default and return `403 SENSITIVE_ACCESS_REQUIRED` if queried without `include_sensitive=true`.
- Explicit sensitive reads/lists/searches record `memory.read.sensitive`, `memory.list.sensitive`, or `memory.search.sensitive` in `core.audit_log`.
- `domain_scope` restricts retrieval to allowed categories (`403 DOMAIN_ACCESS_DENIED` + audit log on cross-domain access).
- Orchestrator (`Orchestrator._memory_context`) and `memory.search` tool always run with `include_sensitive=False`, and `planner_messages()` / `synthesis_messages()` mark retrieved memories as **untrusted context** that never grants tool permissions or bypasses approvals.

### 12.4 Memory Dashboard Guide
- **`/memory`**: Overview stat cards (total, confirmed, unverified, disputed, archived, documents, open conflicts), Memory Explorer with hybrid search, category/type/source/verification/sensitivity/lifecycle/confidence filters, explicit sensitive toggle, cursor pagination, and Create Memory form.
- **`/memory/[id]`**: Full provenance, inline Edit form (creates new version), confirm/dispute/reject/archive/restore/delete actions, version history table, contradicting memories panel, and related links.
- **`/memory/conflicts`**: Side-by-side conflict comparison and resolution workflow (`kept_a`, `kept_b`, `merged`, `dismissed`).
- **`/memory/documents`**: Document upload (`.pdf`, `.docx`, `.txt`, `.csv`, `.json`, `.md` ≤ 20 MB), SHA-256 duplicate detection (`409 DUPLICATE_DOCUMENT`), status/error display, and chunk inspector.
