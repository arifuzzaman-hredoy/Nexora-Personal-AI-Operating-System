# NEXORA — Implementation Status

**Last updated:** 2026-12-09
**Rule:** a feature is only `DONE` when it has code, tests, and recorded verification evidence. Everything else is `PLANNED`, `IN PROGRESS`, or `BLOCKED`.

---

## NEW SIX-PHASE ROADMAP — Phases 3, 4, 5 (current mission)

| Phase | Status | Evidence |
|-------|--------|----------|
| 3 - Central Memory & Knowledge Intelligence | **COMPLETE** | Verification-status bug fixed; all-source regression tests; integrity + security verified; `docs/PHASE3_VERIFICATION_REPORT.md`; checkpoint `81ee8fc`; full backend suite; `alembic check`; eval PASS; memory + frontend + contracts verified |
| 4 - Life Management & External Ecosystem | **PARTIALLY COMPLETE** | All 15 domains implemented to documented scope in `docs/PHASE4_LIFE_MANAGEMENT.md`; `0005_life_computer_workflows`; shared `life` framework; API + strict schemas + authz + audit + CSRF; `Notification`; `Analytics`; `Search`; orchestrator `LIFE_TOOLS` + `life.prepare_week`; frontend 15+ module pages + dashboard + integrations; `test_phase4_life.py`. Integrations framework + 9 providers **MOCKED** / `pending_credentials`; **no live verification**; no external writes; no paid. |
| 5 - Computer Control & Autonomous Execution | **PARTIALLY COMPLETE** | `docs/PHASE5_COMPUTER_CONTROL.md`; `ComputerProvider`; confined FS; terminal allowlist + no shell + injection block + secret redaction + backups + tracking; Browser policy + `MockBrowserProvider` + optional Playwright; App; Dev; read-only Cloud `MOCKED`; `workflow` persistent engine + checkpoints + reauth + replay + expiry + cancel + retry + emergency stop; `scheduled_jobs` + cron + interval + once + event + `SchedulerWorker`; `proactive`; `COMPUTER_TOOLS` + `WORKFLOW_TOOLS`; frontend `/computer-control` + `/workflows` + `/approvals`; `test_phase5_computer_workflows.py`. **No unrestricted remote control; no live Playwright / cloud; no paid; no remote pushes; no Docker deletion.** |
| 6 - Multi-Platform Interfaces & Production Hardening | **PARTIALLY COMPLETE** | `docs/PHASE6_IMPLEMENTATION_REPORT.md` + 12 companion reports + `docs/FINAL_NEXORA_PROJECT_REPORT.md`; migration `0006_phase6_platform`; free-only lock (config validator + registry + orchestrator `PAID_PROVIDER_BLOCKED`); model registry (billing/hosting/capabilities/quota/verification) + 7 compatible adapters (Groq/Cerebras/OpenRouter/HF/GitHub Models/Gemini/Ollama) + role assignments + benchmarks + `/ai-models` UI; PWA (manifest/SW/offline) mobile surface; Tauri desktop scaffold (`cargo check`+debug build PASS, installer `NOT VERIFIED`); Telegram runtime (secret webhook, linked-only, approval-intent only; live `BLOCKED`); voice (consent-gated Web Speech + fake-labelled server STT/TTS); `core.devices` + sync status; notification preferences/quiet-hours/dedup/deliveries; `/system/readiness` + gated `/system/metrics`; CI workflow (no deploy); encrypted backup/restore scripts + archive drill (full restore `BLOCKED` on CREATEDB). **1412 backend tests + 19 frontend tests PASS; ruff/mypy/alembic/OpenAPI/eval clean; live restart smoke PASS. Neon `BLOCKED` (owner sign-in); hosted AI `NOT VERIFIED` (no keys); no paid spend; nothing deployed.** |

**Honest status labels.** `COMPLETE` / `PARTIALLY COMPLETE` / `MOCKED` / `BLOCKED` / `NOT IMPLEMENTED` / `NOT VERIFIED`.

---

## Phase status (legacy 10-phase roadmap; superseded for this mission)

| Phase | Status | Evidence |
|-------|--------|----------|
| 0 — Environment audit | ✅ DONE | `docs/ENVIRONMENT_AUDIT.md`, commands reproduced on 2026-12-08 |
| 1 — System blueprint | ✅ DONE | 15 docs + 4 tracking files in repo |
| 2 — Core infrastructure | ✅ DONE | 92 backend tests, 32-check end-to-end smoke, `npm run build`, `docker compose config`; §Phase 2 below |
| 3 — Master AI brain | ✅ DONE | 156 backend tests, 50-check end-to-end smoke, offline fake provider, approvals enforced; §Phase 3 below |
| 4 — Central memory | ✅ DONE | `0004_memory`, 23 Memory APIs + embeddings APIs, Memory CRUD/search/conflicts/docs, OpenAI + fake embeddings, `/memory` UI, eval (`precision@5=0.950`, `recall@10=1.000`, `mrr=0.956`), **62-check E2E smoke**, **251 backend tests** |
| 5 — Life management | ⬜ NOT STARTED | — |
| 6 — Computer control | ⬜ NOT STARTED | — |
| 7 — Integrations | ⬜ NOT STARTED | — |
| 8 — Autonomous execution | ⬜ NOT STARTED | — |
| 9 — Interfaces | ⬜ NOT STARTED | — |
| 10 — Production hardening | ⬜ NOT STARTED | — |

**Overall build progress:** 4 of 11 phases complete (Phases 0–4 on the 10-phase roadmap / Phase 3 Central Memory & Knowledge Intelligence under the 6-phase MVP). The API, web shell, database, auth, AI gateway, orchestrator, tools, approvals, streaming chat, central memory, document ingestion, conflict resolution, sensitivity controls, embedding switching, and retrieval evaluation are implemented and verified.

---

## What actually exists right now

| Artifact | State |
|----------|-------|
| Documentation set | 15 files under `docs/` + README, TODO, CHANGELOG, 21 ADRs, this file |
| Backend | FastAPI 0.165.2 app, 78 source files, Python 3.12.16 venv (`apps/api`) |
| Frontend | Next.js 16.5.1 App Router, React 19.3.1, Tailwind 4.3.5, TypeScript 7.0.2 |
| Database | PostgreSQL 18.7 + pgvector 0.8.1 (native WSL2), databases `nexora` and `nexora_test` |
| Migrations | Alembic `0001_initial` + `0002_ai_core` + `0003_ai_step_status` + `0004_memory` applied; `core.*` (4 tables), `ai.*` (12 tables), `memory.*` (6 tables) |
| Running services | none (stopped after verification; start with `scripts`/docs §3) |
| Tests | **251 backend tests** green; **62-check** live end-to-end smoke green; retrieval eval PASS |
| Container packaging | `docker-compose.yml` + 2 Dockerfiles, validated with `docker compose config -q`; **not run** (disk constraint) |
| Git repository | 4 prior commits + Phase 2 commit + Phase 3 commit (this one) |
| External integrations | **none configured, none claimed** (no real provider key used) |

---

## Phase 2 — implemented and verified

### Stack choices (native path, ADR-015)

| Layer | Version | Note |
|-------|---------|------|
| PostgreSQL | 18.7 (Ubuntu 26.04 package) | native in WSL2; Compose image is `pgvector/pgvector:0.8.7-pg18` |
| pgvector | 0.8.1 native / 0.8.7 image | HNSW index type created by migration |
| Python | 3.12.16 | `uv venv`, `uv pip install -e ".[dev]"` |
| FastAPI / SQLAlchemy / psycopg | 0.165.2 / 2.1.10 / 3.3.9 | async stack |
| Next.js / React / TS | 16.5.1 / 19.3.1 / 7.0.2 | Turbopack build |
| Node | 22.22 | Windows host for the web app; WSL for API + DB |

### Backend

| Area | Implementation | Tests |
|------|----------------|-------|
| Config | `pydantic-settings`, fail-fast validation, master key ≥ 32 bytes, production guards | `test_primitives`, `test_security` |
| Crypto | Argon2id hashing, AES-256-GCM field encryption, HKDF key derivation, token hashing | `test_security` |
| Sessions | random 256-bit token, SHA-256 stored, idle + absolute expiry, rotation on login, revocation, re-auth grants (single-use) | `test_auth` |
| CSRF | synchronizer token bound to the session, explicit dependency on every mutating route | `test_route_security` (introspection test fails if a mutating route lacks it), `test_auth` |
| Authorization | role checks, `require_role`, L0–L5 scaffolding, deny-by-default | `test_route_security`, `test_primitives` |
| Rate limiting | in-process fixed window, per-IP for login, per-session elsewhere, headers | `test_auth` |
| Audit | append-only `core.audit_log`, `sha256` hash chain, UTC-normalized, tamper detection, redaction of secrets | `test_audit` (chain valid, tampering detected, redaction) |
| Logging | structlog JSON, request id, duration, secret redaction | `test_primitives` |
| Health | `/system/health` probes Postgres + pgvector version, `/system/info`, `/system/ping` | `test_settings` (health), smoke |
| Errors | single error envelope with stable codes, no stack traces leaked | `test_primitives`, `test_auth` |

Migrated tables: `core.users` (unique email, role, TOTP secret/state, failed-login counters),
`core.sessions` (token hash, CSRF hash, reauth grant, IP/UA, expiry),
`core.user_settings` (typed preferences, autonomy pause), `core.audit_log` (hash chained,
`prev_hash`, `entry_hash`, JSONB meta). `idempotency_keys` is deferred to Phase 3, where the
first idempotent mutation endpoints arrive.

### API surface (implemented today)

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/v1/system/health` | dependency health (503 with detail when down) |
| GET | `/api/v1/system/info` | version, environment, deployment scope, feature flags |
| GET | `/api/v1/system/ping` | liveness for the proxy/container healthcheck |
| GET | `/api/v1/auth/setup-status` | public: is first-run setup needed |
| POST | `/api/v1/auth/bootstrap` | create the single owner; 409 afterwards |
| POST | `/api/v1/auth/login` | password (+ TOTP when enabled) → session cookie |
| POST | `/api/v1/auth/logout` · `/logout-all` | revoke one / all sessions |
| GET | `/api/v1/auth/session` | current user, mode, CSRF token, expiry |
| POST | `/api/v1/auth/reauth` | 5-minute single-use grant for sensitive actions |
| POST | `/api/v1/auth/password` | change password, revoke other sessions |
| GET | `/api/v1/auth/sessions` · DELETE `/sessions/{id}` | session inventory |
| POST | `/api/v1/auth/totp/setup` · `/enable` · `/disable` | RFC 6238 second factor |
| GET · PATCH | `/api/v1/settings` | typed preferences (theme, timezone, locale, mode…) |
| POST | `/api/v1/settings/autonomy/pause` | emergency stop (no re-auth needed) |
| POST | `/api/v1/settings/autonomy/resume` | requires `X-Reauth-Token`; single-use |

### Frontend

| Area | State |
|------|-------|
| App shell | sidebar, header, theme toggle (system/light/dark, no flash), error/404 pages |
| `/login` | first-run "create owner" form and normal sign-in, TOTP field when enabled, error states |
| `/dashboard` | greeting, session summary, live health card (Postgres + pgvector versions), autonomy pause |
| `/settings` | preferences (theme, timezone, locale, units, week start), operating mode, autonomy pause/resume with re-auth, TOTP enrollment, password change, session list/revoke |
| API integration | same-origin `/api` rewrite to FastAPI (ADR-016); typed client with CSRF cache and one retry on `CSRF_FAILED`; SSR fetchers forward cookies |
| Hardening | `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`, `poweredByHeader: false` |
| Build | `npm run typecheck` clean; `npm run build` → 5 routes, no warnings |

### Container packaging (prepared, not run)

`docker-compose.yml` (root), `apps/api/Dockerfile`, `apps/web/Dockerfile`,
`apps/api/docker/entrypoint.sh`, `.dockerignore` files. Non-root uid 10001, loopback-only
port publishing, `alembic upgrade head` in the API entrypoint, healthchecks on db/api/web.
`docker compose config -q` passes. Running it remains blocked by the Docker disk image on
`C:` (B1/B2) — this is a machine constraint, not a code gap.

---

## Phase 3 — implemented and verified

### What it is

The AI brain: a provider abstraction with four adapters (OpenAI, Anthropic,
OpenAI-compatible, deterministic fake), a model registry, token/cost accounting,
a fallback chain with bounded retries, a typed planner, a central tool registry
with L0–L5 enforcement, hash-bound single-use approvals, and streaming chat
through the authenticated frontend.

### Backend components

| Area | Implementation | Tests |
|------|----------------|-------|
| Provider protocol | `app/ai/providers/base.py` — typed request/result/usage, error taxonomy, retryable flags | `test_ai_core` |
| Adapters | `openai.py`, `anthropic.py`, `openai.py` (`OpenAICompatibleProvider`), `fake.py` (deterministic planner + streamed synthesis) | `test_ai_core` (fake) |
| Registry | `app/ai/providers/registry.py` — DB→adapters, key decryption, fallback chain, bounded retries | `test_ai_chat` |
| Pricing/cost | `app/ai/pricing.py` — `Decimal` cost per Mtok, `None` for unpriced models | `test_ai_core` |
| Planner | `app/ai/planning.py` — strict JSON → Pydantic `Plan`; unknown tool/arg/cycle/size rejection; topological order | `test_ai_core` |
| Tool registry | `app/ai/tools/` — central `invoke()`: arg validation, level gating, pause, approval hash, single-use, timeout, audit + execution rows | `test_ai_chat` |
| Approvals | `app/modules/ai/execution.py` — create/list/approve/reject/execute with stale/expiry/replay rejection | `test_ai_chat` |
| Orchestrator | `app/ai/orchestrator.py` — direct route + LLM route, SSE events, persistence, cancellation, graceful degradation | `test_ai_chat` |
| Accounting | `app/modules/ai/usage.py` — `llm_calls` + `usage_daily` upsert, daily/run budget guards | `test_ai_chat` |

Migrations: `0002_ai_core` creates schema `ai` with 12 tables (`providers`,
`models`, `conversations`, `messages`, `agent_runs`, `agent_steps`, `llm_calls`,
`usage_daily`, `tool_definitions`, `action_proposals`, `approvals`,
`tool_executions`) and seeds provider rows plus the fake model `nexora-fake-1`
(1.00/2.00 per Mtok). `0003_ai_step_status` widens `agent_steps.status` to hold
`awaiting_approval`. `alembic check` reports no drift.

### API surface added

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/v1/chat/stream` | SSE chat (create or continue a conversation) |
| GET/POST | `/api/v1/conversations` | list / create conversations |
| GET/DELETE | `/api/v1/conversations/{id}` | read / archive a conversation |
| GET | `/api/v1/conversations/{id}/messages` | message history |
| GET | `/api/v1/runs/{id}` | run trace (steps, plan, cost) |
| POST | `/api/v1/runs/{id}/cancel` | cancel an in-flight run |
| GET | `/api/v1/approvals` | pending proposals |
| POST | `/api/v1/approvals/{id}/approve` | approve (requires `X-Reauth-Token`) and execute |
| POST | `/api/v1/approvals/{id}/reject` | reject |
| GET | `/api/v1/ai/usage` | daily/today usage + budgets |
| GET | `/api/v1/ai/models` · PATCH `/ai/models/{id}` | model registry + pricing/tier/enablement |
| GET | `/api/v1/ai/providers` · PUT/DELETE `/ai/providers/{name}` | provider config (keys encrypted, `configured`/`last4` only) |
| GET | `/api/v1/ai/tools` | tool catalogue |

### Frontend added

| Area | State |
|------|-------|
| `/chat` | conversation list, streaming thread (SSE), proposal approve/reject with password re-auth, usage + model display, warnings, stop |
| Navigation | `Chat` link in the app shell; dashboard "Now available" card links to `/chat` |
| Types | `lib/types.ts` extended with conversation/message/proposal/usage contracts; SSR fetchers for conversations + usage |

### Verified (measured on this machine, 2026-12-08)

- `python -m pytest` → **156 passed** (126 unit/integration from Phase 2 + 30 new AI tests + 20 new AI integration tests).
- `ruff check app tests alembic` clean; `mypy app` → no issues in 66 source files.
- `alembic check` against `nexora_test` → "No new upgrade operations detected".
- `npm run typecheck` clean; `npm run build` → 6 routes including `/chat`.
- 50/50 live end-to-end checks through `localhost:3000` → Next proxy → uvicorn → Postgres
  (32 Phase 2 checks + 18 Phase 3 checks): direct `/health` tool, read-tool plan with
  citation, streamed chat with `fake_provider` warning, proposal creation without
  execution, approval requiring re-auth, executed approval applying the change, replay
  rejected, usage accounting, tool catalogue, model registry, provider config with no
  key leakage.
- `python scripts/export_openapi.py --check` → "OpenAPI contract is up to date".

### Not verified (blocked on an operator-supplied key)

- A **live** OpenAI/Anthropic/compatible request. The adapters are written and
  protocol-tested against the fake provider, but no real key has been used — so no
  live streamed answer or live cost row has been observed. When a key is added in
  Settings → AI, the same pipeline (orchestrator → provider → accounting) runs
  unchanged; only the adapter's HTTP path is exercised live.

---

## Phase 4 - Central Memory & Knowledge Intelligence

### What it is

Source-aware, sensitivity-controlled permanent memory and knowledge intelligence:
memory CRUD + lifecycle, provenance, verification states, versioning, links,
contradiction detection + conflict resolution, document ingestion + chunking,
hybrid retrieval (keyword + vector + reranking) with scope safety, sensitivity
-aware access control, embedding provider switching (fake + OpenAI with encrypted
credentials), retrieval evaluation, and a memory dashboard.

### Backend components

| Area | Implementation | Tests |
|------|----------------|-------|
| Schema (`memory.*`, `0004_memory`) | `memory_items`, `memory_versions`, `memory_links`, `memory_conflicts`, `documents`, `document_chunks`; `vector(384)` + `pgvector` HNSW + `tsvector` GIN indexes; `embedding_model` + `embedding_dim`; encrypted sensitive rows; check constraints | `test_memory`, `test_memory_api` |
| `MemoryService` (`app/modules/memory/service.py`) | create / retrieve / list / update / archive / restore / delete, confirm / dispute / reject, versions, links, conflicts, provenance, sensitivity, `redact`, scope safety, `memory.created` audit; ownership + `untrusted` retrieval | `test_memory`, `test_memory_api`, `test_memory_core` |
| Conflicts (`app/modules/memory/service.py`) | contradiction check runs **before** insert; `_nearest` pgvector cosine similarity; `memory_conflict_threshold=0.85`; `memory_dedup_threshold=0.92` rejects near-duplicates (`DUPLICATE_MEMORY`); conflicting claim marks new item `disputed`, inserts `memory_conflicts(open)` + `memory_links(relation=contradicts)`; `resolve_conflict()` supports `kept_a` / `kept_b` / `merged` / `dismissed`, preserves both original versions, records resolution + responsible user | `test_memory`, `test_memory_api::test_memory_conflict_resolution`, smoke `memory-conflict-*` |
| Search (`app/modules/memory/search.py`) | hybrid vector + keyword reranking; `memory_hybrid_vector_weight=0.65`; filters `category` / `kind` / `source_type` / `verification_status`; `memory_top_k=8`; `memory_token_budget=800`; budget-enforced truncation; `include_sensitive` defaults false; `verification_status=confirmed` preferred; provenance preserved; no unauthorized cross-domain access | `test_memory`, `test_memory_api::test_memory_search_and_filters`, smoke `memory-search`, `memory-sensitive-access-control`, `memory-cross-domain-denied` |
| Documents (`app/modules/memory/documents.py`) | PDF / DOCX / TXT / CSV / JSON / Markdown allowlist; 20 MB cap; `sha256` dedup; chunking with overlap; 30 s timeout; `extract_text`; redaction **before** embedding; per-chunk embeddings + provenance; list / get / delete; format + size rejection; `documents` + `document_chunks` | `test_memory`, `test_memory_api::test_memory_document_upload`, smoke `memory-document-ingest-and-dedupe` |
| Categories (`app/modules/memory/categories.py`) | per-category scoping; sensitive / encrypted category handling; `ENCRYPTED_SENSITIVITIES=(sensitive,)`; `content_redacted`; `content_enc`; sensitivity levels `normal` / `private` / `sensitive`; `memory` read `include_sensitive` gating; `SENSITIVITY_LEVELS`; `SOURCE_TYPES=(user,import,ai,integration,document)`; `VERIFICATION_STATUSES=(unverified,confirmed,disputed,rejected)`; `RELATION_TYPES=(related,contradicts,supersedes,parent,child)`; `CONFLICT_STATUSES=(open,resolved)`; `RESOLUTIONS=(kept_a,kept_b,merged,dismissed)`; `MEMORY_KINDS`; `MEMORY_STATUSES=(active,archived,deleted)`; `DOCUMENT_STATUSES=(pending,processing,ready,failed)`; `DEFAULT_CATEGORIES` | `test_memory`, `test_memory_api`, smoke `memory-sensitive-access-control` |
| Embeddings (`app/ai/embeddings/`) | `EmbeddingProvider` protocol; `FakeEmbeddingProvider` (deterministic, offline, `nexora-fake-embed-1`, `dimension=384`); `OpenAIEmbeddingProvider` (retry / timeout / dimension validation, `text-embedding-3-small` / `text-embedding-3-large`); `get_embedding_provider`; `resolve_embedding_provider` reads DB `ai.providers[embedding_config]`, decrypts `openai` key (`SecretBox`, `api_key_enc`, `associated_data=b"openai"`), injects credentials + `base_url`; `ALLOWED_EMBEDDING_MODELS`; `embedding_model_id`; `EmbeddingAuthError` / `EmbeddingRateLimitError` / `EmbeddingTimeoutError` / `EmbeddingDimensionError` / `EmbeddingUnavailableError`; model-aware identity prevents cross-model mixing | `test_memory`, `test_ai_*`, `test_settings`, `test_memory_api`, smoke `embedding-config-endpoint` |
| Embedding switching API (`app/api/v1/ai.py`) | `GET /api/v1/ai/embeddings`, `PUT /api/v1/ai/embeddings` (validate `ALLOWED_EMBEDDING_MODELS`, require configured OpenAI key when `provider=openai`, persist `EMBEDDING_CONFIG_PROVIDER`, `dimension`, audit `ai.embedding.updated`, `CsrfProtected`, `CurrentUser`); `POST /api/v1/ai/embeddings/reembed` re-embeds `memory_items` + `document_chunks` whose `embedding_model` is NULL or != active provider `model`, preserving all other fields (incl. `verification_status`, `status`, `content`, `sensitivity`, `merged`, `archived`, `confirmed`, `superseded_by`, `metadata`, `content_enc`); `ValidationFailed` on `EmbeddingDimensionError`; `memory.reembed` audit; counts returned in `EmbeddingReembedOut`; `EmbeddingConfigOut`; `EmbeddingModelOption`; `indexed_counts` (`unindexed` = `embedding_model` NULL) | `test_memory`, `test_settings`, smoke `embedding-config-endpoint` |
| Evaluation (`scripts/eval_memory.py` + `apps/api/tests/eval/`) | golden set `golden_memory.jsonl` (20 cases); **precision@5** (threshold 0.85); **recall@10** (0.80); **MRR**; retrieval latency (mean + p95); context tokens; `sensitive_leaks=0`; `cross_domain_leaks=0`; `cross_domain_denied`; `conflict_detected`; `confirmed_outranks_disputed`; `token_budget_respected`; `provenance_preserved`; scope safety; PASS/FAIL; `tests/eval/test_memory_quality.py` | `eval_memory`, `test_memory_quality` |
| Auth / authorization / audit / rate limiting / error schemas | `CurrentUser`, `CsrfProtected`, `session_rate_limit("memory_write",30)`, `session_rate_limit("memory_search",60)`, `require_role`, per-user `user_id` scoping, `memory.*` + `document.*` audit events (`memory.created`, `memory.updated`, `memory.archived`, `memory.restored`, `memory.deleted`, `memory.purged`, `memory.confirm`, `memory.dispute`, `memory.reject`, `memory.conflict.resolved`, `memory.list.sensitive`, `memory.list.domain_denied`, `memory.read.sensitive`, `memory.reembed`, `document.ingested`, `document.failed`, `document.deleted`, ...); uniform `ValidationFailed` / `Conflict` / `NotFound` / `Forbidden`; `DUPLICATE_MEMORY`; retrieved data always **untrusted**, never instructions; no secrets in `provider-config-no-secrets` surfaces | `test_route_security`, `test_auth`, `test_audit`, `test_memory_api`, smoke `memory-*`, `provider-config-no-secrets` |

Migrations: `0004_memory` creates schema `memory` + `memory.*` tables + `vector`
extension + `pgvector` HNSW (`vector_cosine_ops`) + `tsvector` GIN + JSONB +
full-text indexes; `alembic check` reports no drift. Fake provider seed in `ai`:
`nexora-fake-1`, provider `fake`, UUID `00000000-0000-7000-8000-000000000001`.
Settings: `embedding_provider=fake`, `embedding_model`, `embedding_dimension=384`,
`memory_top_k=8`, `memory_token_budget=800`, `memory_hybrid_vector_weight=0.65`,
`memory_conflict_threshold=0.85`, `memory_dedup_threshold=0.92`.

### API surface added

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/v1/memory` | create memory (category, kind, content, provenance `source_type`/`source_id`/`source_ref`/`source_at`, verification `unverified` \| `confirmed` (user-authored only), sensitivity, expires/retention, metadata); contradiction + dedup checks; `confirmed` only for user-authored statements |
| GET | `/api/v1/memory` | list memories; filters `category` / `kind` / `source_type` / `verification_status` / `sensitivity` / `status` (`active`\|`archived`\|`deleted`, default `active`) / `confidence_min` / `confidence_max` / `include_sensitive` / `domain_scope`; `cursor`, `limit` (1–100, default 50); `sensitive` items hidden unless `include_sensitive=true` (`private` items always listed; `sensitive` requires explicit authorization + audit) |
| GET | `/api/v1/memory/{memory_id}` | retrieve one memory; sensitivity checks |
| PATCH | `/api/v1/memory/{memory_id}` | update `content` / `category` / `kind` / `sensitivity` / `confidence` / `metadata`; new `memory_versions` row; version bump; re-embed + re-redact if `content` changed; re-encrypt when sensitivity crosses `sensitive`; `memory.updated` audit; verification status is never reset or upgraded by an update; `POST /memory` `verification_status=confirmed` and explicit `POST /confirm` require user-originated `source_type=user`; non-user sources are rejected with `MEMORY_CONFIRM_REQUIRED`; regression tests cover `user` / `ai` / `import` / `integration` / `document` sources; `PATCH` rejects `verification_status` fields; `GET .../versions` returns redacted content and requires `include_sensitive=true` for sensitive memories |
| POST | `/api/v1/memory/{memory_id}/archive` | archive |
| POST | `/api/v1/memory/{memory_id}/restore` | restore |
| POST | `/api/v1/memory/{memory_id}/delete` | soft delete |
| POST | `/api/v1/memory/{memory_id}/confirm` | mark `confirmed` (user-authored only); versioned; audit |
| POST | `/api/v1/memory/{memory_id}/dispute` | mark `disputed` |
| POST | `/api/v1/memory/{memory_id}/reject` | mark `rejected`; versioned; audit |
| GET | `/api/v1/memory/search` | hybrid search `q`, `category`, `kind`, `source_type`, `verification_status`, `include_sensitive`, `top_k`; budget-enforced; provenance; `memory_search` rate limit |
| GET | `/api/v1/memory/{memory_id}/versions` | list versions; provenance preserved |
| GET | `/api/v1/memory/{memory_id}/links` | list links |
| POST | `/api/v1/memory/{memory_id}/links` | create link (`target_id`, `relation` ∈ `related`\|`contradicts`\|`supersedes`\|`parent`\|`child`, default `related`); validate ownership + scope; uniqueness on (memory_id, target_memory_id, relation); `memory_links`; audit |
| GET | `/api/v1/memory/{memory_id}/conflicts` | list conflicts for an item |
| GET | `/api/v1/memory/conflicts` | list conflicts; `status` filter `open` \| `resolved`; output `memory_a_id` / `memory_b_id`, `status`, `resolution` (`kept_a`\|`kept_b`\|`merged`\|`dismissed`, null when open), `resolved_by`, `resolved_at`, `note`, timestamps; `resolution` value filter not exposed; pair uniqueness on (memory_a_id, memory_b_id); `memory.list` not required for owner's own conflicts |
| POST | `/api/v1/memory/conflicts/{conflict_id}/resolve` | resolve `kept_a` \| `kept_b` \| `merged` \| `dismissed`; `note`; `merged_content` (**required + user-approved** when `resolution=merged`); `kept_a` promotes A + rejects + archives B; `kept_b` promotes B + rejects + archives A; `merged` writes `merged_content` into `memory_a`, re-embeds + re-redacts (+ re-encrypts if sensitive), promotes A + rejects + archives B + `superseded_by`, leaves B's original content preserved in `memory_versions` + archived; `kept_a`/`kept_b` `_promote(keep, drop)` keep `confirmed`, drop `rejected`, `archived`, `superseded_by`, version bumps; `dismissed` leaves both; `conflict.status=resolved`, `conflict.resolution`, `conflict.resolved_by`, `conflict.resolved_at`, `conflict.note`; both original versions preserved in `memory_versions`; `memory.conflict.resolved` audit; `merged` `_promote(...,reason=merge)`; `merged` does **not** create a separate new memory item |
| POST | `/api/v1/memory/documents` | upload document; format allowlist; 20 MB; `sha256` dedup (`DUPLICATE_DOCUMENT`, `Conflict`, sha256 UNIQUE on `documents.sha256`, check `Document.sha256 == digest`); chunk + embed; `memory_write` rate limit; CSRF |
| GET | `/api/v1/memory/documents` | list documents; `status`; provenance |
| GET | `/api/v1/memory/documents/{document_id}` | get document + metadata |
| GET | `/api/v1/memory/documents/{document_id}/chunks` | list chunks; content + provenance + embedding model; sensitive checks |
| DELETE | `/api/v1/memory/documents/{document_id}` | delete document + chunks; audit |
| GET | `/api/v1/ai/embeddings` | embedding provider + model + dimension; `available_models`; `openai_configured`; `indexed_counts` per embedding model; no secrets |
| PUT | `/api/v1/ai/embeddings` | switch embedding provider + model (`fake`, `openai`, `nexora-fake-embed-1`, `text-embedding-3-small`, `text-embedding-3-large`); requires `openai.api_key_enc`; `dimension`; audit; CSRF |
| POST | `/api/v1/ai/embeddings/reembed` | re-embed `memory_items` + `document_chunks` whose `embedding_model` is NULL or != active `provider.model`; update `embedding`, `embedding_model`, `embedding_dim` only; preserve `verification_status`, `status`, `content`, `sensitivity`, `metadata`, `content_enc`, `superseded_by`; `memory.reembed` audit; CSRF |

Static sub-resource routes (`/memory/search`, `/memory/stats`, `/memory/conflicts`,
`/memory/documents`, `/memory/documents/{id}/chunks`, ...) are registered **before**
dynamic `/memory/{memory_id}` routes to avoid FastAPI path shadowing.

### Frontend added

| Area | State |
|------|-------|
| `/memory` | memory dashboard: overview stats (total / active / archived / disputed / conflicted / by-category / by-kind / by-verification / by-sensitivity / recent / expiring / unindexed), memory explorer (search, filters, pagination, create / edit / archive / restore / delete / confirm / dispute / reject, version history, links, conflicts, provenance, sensitivity, expiry / retention, safe rendering), `memory-dashboard.tsx`, `apps/web/components/memory/`, `apps/web/lib/memory.ts` |
| `/memory/[id]` | memory detail page; versions, links, conflicts, edit, verification actions, provenance, sensitivity |
| `/memory/conflicts` | conflict resolution page; `kept_a` / `kept_b` / `merged` / `dismissed`; merged content; preserved originals; `memory_a` / `memory_b` previews; `open` / resolved filters |
| `/memory/documents` | document management; upload (PDF / DOCX / TXT / CSV / JSON / Markdown); format + 20 MB client check; `sha256` dedup; chunks viewer; delete; provenance |
| `/settings` | `ai-embeddings-panel.tsx`; embedding provider + model switch; `openai_configured`; `indexed_counts`; `reembed`; available models; key hint (no secrets); validation |
| Navigation + dashboard | `Memory` link in app shell; dashboard memory card; `/memory`, `/memory/[id]`, `/memory/conflicts`, `/memory/documents` routes; types in `lib/types.ts`; SSR fetchers in `lib/server.ts` |
| Safe rendering | no `dangerouslySetInnerHTML`; `content_redacted` shown; `content_enc` / raw `content_enc` not leaked; sensitive hidden unless `include_sensitive`; retrieved data **untrusted**, never instructions |

### Verified (measured on this machine, 2026-12-08)

- `python -m pytest` → **251 passed** (Phase 3 baseline + Phase 4 memory unit + integration + eval + API tests; offline Fake Embedding Provider; no real API key needed).
- `ruff check app tests alembic` clean; `mypy app` → no issues in **78 source files**.
- `alembic check` → "No new upgrade operations detected"; `alembic upgrade head` applies `0004_memory`.
- `python scripts/export_openapi.py --check` → "OpenAPI contract is up to date".
- `npx tsc --noEmit` clean; `npm run build` → routes `/`, `/login`, `/chat`, `/dashboard`, `/memory`, `/memory/[id]`, `/memory/conflicts`, `/memory/documents`, `/settings`, `/_not-found`.
- `python scripts/eval_memory.py` → `golden_cases=20`, **precision@5 = 0.950** (>= 0.85), **recall@10 = 1.000** (>= 0.80), **mrr = 0.956**, `mean_retrieval_latency_ms`, `p95_retrieval_latency_ms`, `total_context_tokens`, `sensitive_leaks=0`, `cross_domain_leaks=0`, `cross_domain_denied=true`, `conflict_detected=true`, `confirmed_outranks_disputed=true`, `token_budget_respected=true`, `provenance_preserved=true`, **status = PASS**.
- `scripts/smoke_e2e.py` live end-to-end through `localhost:3000` → Next proxy → uvicorn → Postgres → **ALL CHECKS PASSED**; **62 checks total**; Phase 4 checks include `memory-page-renders`, `memory-conflicts-page-renders`, `memory-documents-page-renders`, `memory-create-provenance`, `memory-search`, `memory-update-version`, `memory-versions-list`, `memory-conflict-detected`, `memory-conflict-resolved`, `memory-archive-restore`, `memory-sensitive-access-control`, `memory-document-ingest-and-dedupe`, `embedding-config-endpoint`, `orchestrator-with-memory`, `memory.search` in `tool-catalogue`, `memory-page-renders`, `memory-conflicts-page-renders`, `memory-documents-page-renders`; `orchestrator-with-memory`; retrieved data **untrusted**.
- `scripts/verify_docs.py` → OK (documentation links + structure; no new broken references introduced).

### Not verified

- **Live OpenAI embeddings.** `OpenAIEmbeddingProvider` is implemented with retry / timeout / dimension validation; no real OpenAI key has been used. When configured in Settings, `resolve_embedding_provider` injects the encrypted `openai.api_key_enc`, `base_url`, model + dimension; only the provider HTTP path requires live verification. `embedding_dimension=384` must match the model output; `text-embedding-3-small`/`text-embedding-3-large` require re-embed (`POST /ai/embeddings/reembed`); OpenAI models output 1536/3072 natively but are constrained to `dimension` when supported; otherwise `EmbeddingDimensionError`. No real key was used.
- **pgvector HNSW recall** at 20k–100k vectors on this hardware (deliberate; index type verified, performance not benchmarked).
- **Browser Playwright suite**; live checks are HTTP-level against the real stack.

### Security / honesty notes

- `content_redacted`, `content_enc`, encrypted sensitive rows; `_memory_out` returns `content_redacted`, never `content_enc`, never raw `content` for sensitive; `sensitivity=sensitive` requires `include_sensitive=true` and access checks + `memory.read.sensitive` / `memory.list.sensitive` audit; `memory.*` + `document.*` audit events; **no cross-user / cross-domain access**; retrieved memory + document chunks are always **untrusted** and cannot authorize tool calls; embedding provider keys are `SecretBox`-encrypted at rest (`api_key_enc`), `configured`/`last4` only; no key material in `/ai/providers` responses; `verification_status=confirmed` at **create** time and explicit `POST /confirm` require user-authored `source_type=user` (`MEMORY_CONFIRM_REQUIRED`); AI / import / document default `unverified`; contradictions are `disputed`; conflict `merged` resolution updates `memory_a` + preserves both originals in `memory_versions` + archived loser; conflict `kept_a`/`kept_b` promote the kept side + reject + archive the other + `superseded_by`. **Verified:** `PATCH /memory/{memory_id}` preserves verification state; no update path sets `verification_status=confirmed` without an explicit verified action under source-type policy.

---

## Verified vs. assumed

### Verified (measured on this machine, 2026-12-08)
- PostgreSQL 18.7 running natively; `vector` extension 0.8.1 enabled in `nexora` and `nexora_test`
- `alembic upgrade head` applies `0001_initial` + `0002_ai_core` + `0003_ai_step_status` to both databases
- 156 backend tests pass against real PostgreSQL (`python -m pytest` → `156 passed`)
- `ruff check app tests alembic` → clean; `mypy app` → no issues in 66 files
- `alembic check` (test DB) → no new upgrade operations detected
- `npm run typecheck` clean; `npm run build` succeeds (Next 16.5.1 / TS 7.0.2), 6 routes incl. `/chat`
- 50/50 live end-to-end checks pass through `localhost:3000` → Next proxy → uvicorn → Postgres:
  32 Phase 2 checks (setup, cookie flags, CSRF, settings, re-auth, TOTP, sessions) + 18 Phase 3
  checks (direct tool, read-tool citation, streamed chat, proposal, approval + re-auth + replay,
  usage, tool/model/provider surfaces)
- `python scripts/export_openapi.py --check` → contract up to date
- `docker compose config -q` validates the prepared topology
- `python scripts/verify_docs.py` → OK (21 docs, all internal links resolved)
- Node 22.22.0 (Windows) / 22.22.1 (WSL), npm 10.9.4, Git 2.55.0 (Windows)
- `C:` 11.6 GB free, `G:` 26.6 GB free, Docker daemon stopped

### Assumed (not yet verified)
- pgvector HNSW performance at 20k–100k vectors on this hardware (Phase 4)
- Windows automation libraries across this laptop's display scaling (Phase 6)
- Real provider APIs and pricing (adapters are protocol-tested against the fake; live behaviour needs a key)
- Docker image builds succeed (daemon unavailable; only config validated)

---

## Blockers

| ID | Blocker | Impact | Resolution |
|----|---------|--------|-----------|
| B1 | Docker daemon stopped | Cannot build/run the Compose stack | User starts Docker Desktop; native path covers daily work |
| B2 | `C:` disk nearly full (11.6 GB) | Risk of build/DB failure if images are built | Relocate Docker data root to `G:` first (never delete the VHDX) |
| B3 | No LLM API key | Live provider path not yet verified (fake path fully verified offline) | User provides one key via Settings → AI (encrypted at rest) |
| B4 | ~~Git identity not set~~ | Resolved | Repo-local identity `Arifuzzaman Hredoy <arifuzzamanhredoy@gmail.com>` |
| B5 | WSL RAM 6 GB | Build OOM risk | Raise to 8 GB in `.wslconfig` (optional) |

---

## Known limitations (deliberate, tracked)

1. **Rate limiting is in-process** — correct for one worker, must move to Redis/Postgres before scaling out (ADR-017).
2. **No ESLint yet** — `typescript-eslint` does not support the native TypeScript 7 compiler API; `tsc --noEmit` plus `next build` are the current gates, and Next.js documents a TS6-alias workaround. Scheduled for Phase 10 (recorded in `TODO.md`).
3. **No Playwright suite** — journeys are covered by a 50-check HTTP-level end-to-end script run against the real stack; browser automation is a Phase 10 deliverable.
4. **No `openapi-typescript` generation** — `packages/contracts/openapi.json` is committed and drift-checked, but `lib/types.ts` is still hand-written; code generation is a follow-up.
5. **No CI pipeline** — the repo has no remote yet; all gates are run locally and recorded below.
6. **`/system/metrics`** returns 501/absent by design (`ENABLE_METRICS=false`) until the metric registry exists (ADR-013).
7. **No worker service** — no job runner exists before Phase 8; Compose deliberately omits an idle container.
8. **Prompt-injection corpus deferred** — the current mutating surface is only preferences + rename; the 20-case injection corpus lands with the Phase 5 mutating tools.
9. ~~`PATCH /memory/{id}` verification reset~~ — **fixed:** `service.update()` no longer modifies `verification_status`; updates preserve existing verification; only explicit `POST /confirm` (user-originated memories only) / `POST /dispute` / `POST /reject` / conflict resolution change verification under policy; regression tests cover every source type.
10. **Live OpenAI embeddings not verified** — `OpenAIEmbeddingProvider` is protocol-tested against the fake; no real OpenAI key used; requires live verification + `reembed`. `embedding_dimension=384` must match model output.

---

## Per-module matrix

| Module | Schema | Service | API | UI | Tests | Status |
|--------|--------|---------|-----|----|-------|--------|
| Auth & sessions | ✅ | ✅ | ✅ | ✅ | ✅ | **DONE** |
| Settings / preferences | ✅ | ✅ | ✅ | ✅ | ✅ | **DONE** |
| Audit log | ✅ | ✅ | — (read endpoint Phase 10) | — | ✅ | **DONE** (write/verify) |
| System health | n/a | ✅ | ✅ | ✅ (card) | ✅ | **DONE** |
| AI providers / models | ✅ (`ai.providers`, `ai.models`) | ✅ | ✅ | — (Settings later) | ✅ | **DONE** |
| AI orchestrator / tools | ✅ (runs, steps, executions) | ✅ | ✅ (chat, runs) | ✅ (`/chat`) | ✅ | **DONE** |
| Approvals / proposals | ✅ (`action_proposals`, `approvals`) | ✅ | ✅ | ✅ (panel) | ✅ | **DONE** |
| Usage / cost accounting | ✅ (`llm_calls`, `usage_daily`) | ✅ | ✅ | ✅ (panel) | ✅ | **DONE** |
| Central memory & documents | ✅ (`memory.*`, 6 tables) | ✅ | ✅ (`/memory/*`, `/ai/embeddings*`) | ✅ (`/memory/*`, `/settings`) | ✅ | **DONE** |
| Personal … Automation (16 modules) | — | — | — | — | — | PLANNED |

---

## Verification log

| Date | Check | Command | Result |
|------|-------|---------|--------|
| 2026-12-09 | Backend tests (Phases 3-5 final) | `cd apps/api && .venv/bin/python -m pytest` | **1354 passed** |
| 2026-12-09 | Backend lint | `.venv/bin/ruff check app tests alembic` | clean |
| 2026-12-09 | Backend types | `.venv/bin/mypy app` | no issues in 127 source files |
| 2026-12-09 | Migration drift | `.venv/bin/alembic check` | no new upgrade operations; `0005_life_computer_workflows` applied |
| 2026-12-09 | Migration apply | `.venv/bin/alembic upgrade head` (nexora + nexora_test) | applied `0005_life_computer_workflows` |
| 2026-12-09 | OpenAPI contract | `python scripts/export_openapi.py --check` | up to date |
| 2026-12-09 | Docs integrity | `python scripts/verify_docs.py` | OK |
| 2026-12-09 | Memory retrieval eval | `python scripts/eval_memory.py` | PASS precision@5=0.950 recall@10=1.000 mrr=0.956 sensitive_leaks=0 cross_domain_leaks=0 |
| 2026-12-09 | Frontend typecheck | `npm run typecheck` | clean |
| 2026-12-09 | Frontend tests | `npm test` | **13 passed** |
| 2026-12-09 | Frontend build | `npm run build` | all routes incl. Phase 4 + Phase 5 + `/memory` + `/chat` + `/dashboard` |
| 2026-12-08 | Toolchain versions | `node -v; python --version; git --version; docker --version` | Recorded in audit |
| 2026-12-08 | Docker daemon | `docker ps` | **Failed** — daemon not running |
| 2026-12-08 | Disk free | `Get-PSDrive C,G` | C: 11.6 GB, G: 26.6 GB |
| 2026-12-08 | Package versions | npm/PyPI registry queries | Next 16.5.1, FastAPI 0.165.2, SQLAlchemy 2.1.10, TS 7.0.2 |
| 2026-12-08 | Documentation integrity | `python scripts/verify_docs.py` | OK — 21 docs, 3,610 lines, 21 internal links, 0 broken, fences balanced |
| 2026-12-08 | Postgres + pgvector | `psql -c "select version()"`, `select extversion from pg_extension where extname='vector'` | 18.7 (Ubuntu 26.04) / 0.8.1 |
| 2026-12-08 | Migrations | `alembic upgrade head` (dev + test) | applied, 4 tables in schema `core` |
| 2026-12-08 | Backend tests | `cd apps/api && python -m pytest` | **92 passed in 27.23s** |
| 2026-12-08 | Backend lint | `ruff check app tests alembic` | All checks passed |
| 2026-12-08 | Backend types | `mypy app` | Success: no issues in 40 source files |
| 2026-12-08 | Frontend types | `npm run typecheck` | clean |
| 2026-12-08 | Frontend build | `npm run build` | compiled; routes `/`, `/login`, `/dashboard`, `/settings`, `/_not-found` |
| 2026-12-08 | Live end-to-end | `uvicorn` + `next start` + 32-check httpx script | **32/32 passed** (setup, cookie flags, CSRF, settings, re-auth, TOTP, sessions) |
| 2026-12-08 | Health through proxy | `GET localhost:3000/api/v1/system/health` | `status=ok`, `PostgreSQL 18.7`, `pgvector v0.8.1` |
| 2026-12-08 | Compose topology | `docker compose config -q` | OK (not started, by design) |
| 2026-12-08 | Git identity | `git config user.name; git config user.email` | `Arifuzzaman Hredoy` / `arifuzzamanhredoy@gmail.com` |
| 2026-12-08 | Migrations (Phase 3) | `alembic upgrade head` (dev + test) | applied `0002_ai_core` (12 tables in `ai`) + `0003_ai_step_status` |
| 2026-12-08 | Migration drift | `alembic check` (test DB) | No new upgrade operations detected |
| 2026-12-08 | Backend tests (Phase 3) | `cd apps/api && python -m pytest` | **156 passed** (126 prior + 30 AI unit + 20 AI integration) |
| 2026-12-08 | Backend lint (Phase 3) | `ruff check app tests alembic` | All checks passed |
| 2026-12-08 | Backend types (Phase 3) | `mypy app` | Success: no issues in 66 source files |
| 2026-12-08 | Frontend build (Phase 3) | `npm run build` | compiled; routes `/`, `/login`, `/chat`, `/dashboard`, `/settings`, `/_not-found` |
| 2026-12-08 | OpenAPI contract | `python scripts/export_openapi.py --check` | up to date |
| 2026-12-08 | Live end-to-end (Phase 3) | `uvicorn` + `next start` + `scripts/smoke_e2e.py` | **50/50 passed** |
| 2026-12-08 | Migrations (Phase 4) | `alembic upgrade head` (dev + test) | applied `0004_memory` (6 tables in `memory` + `vector` + HNSW + GIN + full-text + JSONB indexes); `alembic check` no drift |
| 2026-12-08 | Backend tests (Phase 4) | `cd apps/api && python -m pytest` | **251 passed** (156 Phase 3 + 95 Phase 4 memory unit/integration/eval/API) |
| 2026-12-08 | Backend lint (Phase 4) | `ruff check app tests alembic` | All checks passed |
| 2026-12-08 | Backend types (Phase 4) | `mypy app` | Success: no issues in **78 source files** |
| 2026-12-08 | Frontend typecheck + build (Phase 4) | `npx tsc --noEmit` + `npm run build` | clean; routes `/memory`, `/memory/[id]`, `/memory/conflicts`, `/memory/documents`, `/settings`, ... |
| 2026-12-08 | OpenAPI contract (Phase 4) | `python scripts/export_openapi.py --check` | up to date (memory + embeddings routes) |
| 2026-12-08 | Retrieval evaluation (Phase 4) | `python scripts/eval_memory.py` | `golden_cases=20`, precision@5=0.950, recall@10=1.000, mrr=0.956, latency mean+p95, total_context_tokens, `sensitive_leaks=0`, `cross_domain_leaks=0`, `cross_domain_denied=true`, `conflict_detected=true`, `confirmed_outranks_disputed=true`, `token_budget_respected=true`, `provenance_preserved=true`, **status=PASS** |
| 2026-12-08 | Live end-to-end (Phase 4) | `uvicorn` + `next start` + `scripts/smoke_e2e.py` | **ALL CHECKS PASSED**; **62 checks**; memory + embeddings + documents + conflicts + sensitivity + orchestrator + provenance + reembed surfaces |
| 2026-12-08 | Documentation integrity (Phase 4) | `python scripts/verify_docs.py` | OK (no new broken references) |

---

## Honesty checklist for future updates

Before changing any status to DONE, answer all of these:

1. Is there a test that fails if the feature breaks?
2. Did I run the exact command a user would run?
3. Did I observe the expected result, with a timestamp?
4. Is the evidence path recorded in the verification log?
5. Does the documentation match the actual behavior (including limitations)?
