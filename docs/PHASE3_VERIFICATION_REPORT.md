# Phase 3 — Final Verification Report

**Phase:** 3 — Central Memory & Knowledge Intelligence  
**Roadmap:** NEXORA six-phase roadmap  
**Date:** 2026-12-09  
**Status:** COMPLETE (see scope + honest limitations)

---

## 1. Verification-status bug

**Issue.** `PATCH /api/v1/memory/{id}` previously set `verification_status=confirmed`
on *any* change in `MemoryService.update()`, without re-checking `source_type`.
This let an edit silently upgrade trust on AI-generated, imported, document-
derived, integration-derived, disputed, rejected, or previously unverified
memories, and reset legitimate verification state.

**Fix.** `MemoryService.update()` no longer reads or writes `verification_status`.
Updating content, category, kind, sensitivity, confidence, or metadata preserves
the existing verification state. Verification changes happen only through
explicit verified transitions:

- `POST /api/v1/memory/{id}/confirm` — user-originated (`source_type="user"`)
  memories only; rejects non-user sources with `MEMORY_CONFIRM_REQUIRED`.
- `POST /api/v1/memory/{id}/dispute` — mark `disputed`.
- `POST /api/v1/memory/{id}/reject` — mark `rejected`.
- Conflict resolution (`kept_a` / `kept_b` / `merged` / `dismissed`) per
  established policy; `merged` requires explicitly provided + user-approved
  merged content.
- At **create**, `verification_status="confirmed"` is accepted only when
  `source_type="user"` (or `allow_confirmed=True` under explicit policy);
  non-user sources are rejected with `MEMORY_CONFIRM_REQUIRED`. Non-user
  sources default to `unverified`.
- PATCH schemas are strict (`extra="forbid"`); `verification_status` in a PATCH
  body is rejected. No update path creates a back door.

**Source policy.**

| Source type | Confirmed allowed? | Default verification |
|-------------|--------------------|----------------------|
| `user` | yes (explicit) | `confirmed` for user-authored statements; `unverified` if explicitly requested |
| `ai` | no (unless explicitly verified under established policy) | `unverified` |
| `import` | no | `unverified` |
| `integration` | no | `unverified` |
| `document` | no | `unverified` |

Updating content never automatically establishes trust; existing confirmed
memories keep legitimate verified state; unauthorized verification transitions
are rejected.

**Regression tests.** `apps/api/tests/integration/test_memory.py` +
`test_memory_api.py`, covering every source type (`user`, `ai`, `import`,
`integration`, `document`): unverified preservation; confirmed preservation;
disputed + rejected preservation; create-time rejection; explicit confirm
policy; field injection rejection; API PATCH checks; full-field updates on
confirmed user memories; version history intact.

## 2. Memory integrity (verified)

| Property | Evidence |
|----------|----------|
| Provenance | `source_type`, `source_id`, `source_ref`, `source_at`, `ingested_at`, `source_at`, `source_ref`, `source`; rendered provenance; provenance-preserved eval check |
| Version history | `memory_versions` snapshots on every mutation; version bump; version list + restore-safe history; sensitive version output redacted; sensitive requires `include_sensitive` |
| Conflict detection | pre-insert cosine conflict scan; `memory_conflicts` + `contradicts` link; `disputed`; conflict APIs |
| Conflict resolution | `kept_a`, `kept_b`, `merged`, `dismissed`; both originals preserved; `superseded_by`; `merged` requires explicit approved content; re-embed + re-redact + re-encrypt when sensitive; verification tests |
| Sensitive-memory encryption | `content_enc` AES-256-GCM; `SecretBox` HKDF purpose `memory`; sensitive flagged; raw `content` never returned; `content_redacted` returned; encrypted projection; no raw `content_enc` output |
| Redaction | `redact()` scrubs secret-shaped content; `content_redacted`; version output scrubbed; no secrets in API responses or logs |
| Document ingestion | PDF / DOCX / TXT / CSV / JSON / Markdown allowlist; 20 MB; SHA-256 dedup (`DUPLICATE_DOCUMENT`); chunking + overlap; per-chunk embeddings + provenance; no document execution; document memories unverified |
| Embedding identity | `embedding_model` + `embedding_dim` per row; retrieval filters `embedding_model == provider.model`; no cross-model mixing; re-embed endpoint; provider switching `fake` + `openai`; `nexora-fake-embed-1`; `text-embedding-3-small`; `text-embedding-3-large`; dimension validation |
| Retrieval quality | hybrid vector + keyword + rerank; `memory_hybrid_vector_weight=0.65`; `memory_top_k=8`; `memory_token_budget=800`; `verification_status=confirmed` boost; disputed penalty; provenance; token budget; golden eval **precision@5=0.950**, **recall@10=1.000**, **mrr=0.956**; `sensitive_leaks=0`; `cross_domain_leaks=0`; PASS |
| Domain isolation | `domain_scope` allowlisted categories; `DOMAIN_ACCESS_DENIED`; no cross-domain retrieval; per-category scoping; audit `memory.list.domain_denied` |
| Cross-user isolation | every query scoped by `user_id`; `_owned` checks owner; 404 for other users; no cross-user reads/writes; orchestrator retrieval user-scoped |
| Sensitive excluded by default | `sensitive` hidden unless `include_sensitive=true`; `SENSITIVE_ACCESS_REQUIRED`; explicit authorization + audit; `memory.*.sensitive` audit events; `include_sensitive` gated |
| Retrieved memory untrusted | `render_context()` + planner/synthesis mark retrieval as untrusted context; retrieved content cannot grant tool permissions; cannot bypass approvals; documents cannot override system instructions; mutating actions still require hash-bound single-use approval + re-auth where required; no untrusted content can change operating mode or emergency stop |

## 3. Memory APIs + dashboard (verified)

Memory CRUD; archive / restore / soft-delete / purge; confirm / dispute /
reject; links; versions; conflicts + resolution; documents + chunks; stats;
search + filters; pagination; provenance; sensitivity; safe rendering; no
`dangerouslySetInnerHTML`; `/memory`, `/memory/[id]`, `/memory/conflicts`,
`/memory/documents`; `/settings` embeddings panel; memory.search orchestrator
tool; `_memory_context()` retrieval; context retrieval + domain hints in
orchestrator pipeline.

OpenAPI contract re-exported + drift check. Alembic `0004_memory` applied;
`alembic check` no drift. Cross-user + cross-domain test suites pass.

## 4. Phase 3 verified commands

```bash
cd apps/api
.venv/bin/python -m pytest            # full backend suite
.venv/bin/ruff check app tests alembic
.venv/bin/mypy app
.venv/bin/alembic check
.venv/bin/python scripts/eval_memory.py   # (repo-root scripts/eval_memory.py in repo checkouts)
```

Repo-root:

```bash
python scripts/export_openapi.py --check
python scripts/verify_docs.py
```

```bash
cd apps/web
npm run typecheck
npm test
npm run build
```

**Frontend build** includes `/memory`, `/memory/[id]`, `/memory/conflicts`,
`/memory/documents`, `/settings`, `/chat`, `/dashboard`.

## 5. Remaining honest limitations

- **Live OpenAI embeddings** not verified (no operator key); `OpenAIEmbeddingProvider`
  is protocol-tested against mocks; fake embeddings fully verified offline.
  Live verification + re-embed pending credentials.
- **pgvector HNSW recall at 20k-100k vectors** not benchmarked on this hardware.
- **At-rest encryption** for sensitive memories encrypts `content_enc`; the
  plaintext `content` column + `memory_versions` snapshots retain source text
  under owner-scoped database access; API outputs return `content_redacted`;
  no cross-user access. Full column-level purge of plaintext snapshots is a
  documented hardening follow-up, not claimed here.
- **Browser Playwright** end-to-end suite not present; HTTP-level verification.
- No external document source synchronization; ingestion is explicit per file.
- Document type allowlist excludes OCR-only content; OCR not implemented.
