# Changelog

All notable changes to NEXORA are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows [SemVer](https://semver.org/).

---

## [Unreleased]

### Added — 2026-12-08 (Phase 0)
- Environment audit: hardware, toolchain, WSL2, disk, Git, credentials, ports.
- Documented three hard constraints: near-full `C:` drive, stopped Docker daemon, no GPU.

### Added — 2026-12-08 (Phase 1)
- `docs/PROJECT_VISION.md` — problem, principles, success metrics, safety invariants.
- `docs/SYSTEM_ARCHITECTURE.md` — context/container diagrams, layering, request lifecycle, hybrid topology.
- `docs/AGENT_ARCHITECTURE.md` — 6-stage orchestrator, 20 capability packs, L0–L5 enforcement.
- `docs/DATABASE_DESIGN.md` — 18 schemas, ~70 tables, indexes, retention, sizing.
- `docs/MEMORY_ARCHITECTURE.md` — provenance, tiers, write pipeline, hybrid retrieval formula, contradiction handling.
- `docs/SECURITY_ARCHITECTURE.md` — threat model, auth, secrets, local-agent hardening, injection defense, acceptance criteria.
- `docs/INTEGRATION_MATRIX.md` — every integration with honest status (`adapter` / `unconfigured`).
- `docs/API_SPECIFICATION.md` — conventions, endpoints, SSE, device protocol, webhooks.
- `docs/DEVELOPMENT_ROADMAP.md` — phases, exit criteria, milestones.
- `docs/TESTING_STRATEGY.md` — pyramid, security matrix, eval harness, CI.
- `docs/DEPLOYMENT_GUIDE.md` — setup, backup/restore, runbook, acceptance checklist.
- `docs/DEPENDENCY_MATRIX.md` — live-verified versions and compatibility.
- `docs/RISK_ASSESSMENT.md` — 30 scored risks.
- `docs/COST_MODEL.md` — $0 floor, LLM scenarios, guardrails.
- `docs/COMPLEXITY_ESTIMATE.md` — honest sizing.
- Root: `README.md`, `TODO.md`, `IMPLEMENTATION_STATUS.md`, `ARCHITECTURE_DECISIONS.md` (14 ADRs), `.gitignore`, `.env.example`.
- Initial monorepo directory skeleton.

### Added — 2026-12-08 (Phase 2)
- Backend: FastAPI app factory, lifespan, middleware, error envelope, structlog JSON logging with redaction.
- Config: `pydantic-settings` with fail-fast secret validation and production guards.
- Security: Argon2id passwords, AES-256-GCM field encryption, session tokens (SHA-256 at rest), CSRF synchronizer tokens, RFC 6238 TOTP, re-auth grants.
- Auth API: setup-status, bootstrap, login (with TOTP), logout, logout-all, session, reauth, password change, session inventory/revoke, TOTP setup/enable/disable.
- Settings API: typed preferences, autonomy pause (no re-auth) and resume (single-use re-auth).
- Audit: append-only hash-chained log, UTC normalization, tamper detection, redaction.
- System API: `/system/health` (Postgres + pgvector probes), `/system/info`, `/system/ping`.
- Database: Alembic baseline for `core.users`, `core.sessions`, `core.user_settings`, `core.audit_log`; native PostgreSQL 18.7 + pgvector 0.8.1 in WSL2.
- Frontend: Next.js 16 app shell, first-run/login, dashboard with live health, settings (preferences, autonomy, TOTP, password, sessions), theme switching, typed API client, SSR fetchers, security headers.
- Packaging: `docker-compose.yml` (db/api/web), API and web Dockerfiles, entrypoint that runs migrations, `.dockerignore`s; validated, not started.
- ADR-015 (PostgreSQL 18 native + pgvector), ADR-016 (same-origin `/api` rewrite), ADR-017 (in-process rate limiting).
- Tests: 92 backend tests (unit + integration against real Postgres) and a 32-check live end-to-end script.

### Fixed — 2026-12-08 (Phase 2)
- Audit hashes survive timezone round-trips (UTC-normalized timestamps and UTC-pinned connections).
- Test database is cleared before each test as well as after, so a manual API run cannot poison the next suite.
- Login audit row no longer reads an expired ORM attribute after rollback.

### Added — 2026-12-08 (Phase 3)
- AI provider layer: typed `Provider` protocol, error taxonomy with bounded retries, OpenAI + Anthropic + OpenAI-compatible adapters, and a deterministic fake provider for offline dev/tests.
- Model registry (`ai.models`), provider config (`ai.providers`) with AES-GCM-encrypted keys, capability flags, editable pricing/tier/enablement.
- Provider registry with fallback chain (requested → default → tier distance) and production gating (`AI_PROVIDER_MODE`).
- Token/cost accounting: `ai.llm_calls` records per call, `ai.usage_daily` aggregates per day, daily and per-run budget guards.
- Typed planner: strict JSON validated by Pydantic, unknown-tool/argument/cycle/size rejection, graceful chat-only fallback; planning never executes mutations.
- Central tool registry (`ToolRegistry.invoke`) with JSON Schema validation, L0–L5 gating, deny-by-default, timeout, audit + execution recording. Initial tools: `system.health`, `settings.get`, `settings.update_preferences`, `conversation.rename`.
- Hash-bound, single-use approvals (ADR-020): proposal → approve (with re-auth) / reject → execute, with stale/expiry/replay rejection; emergency pause honored.
- Orchestrator pipeline: intent → context → plan → tool validation → proposals → execution → verification → streamed synthesis, with SSE events, run traces, cancellation, and graceful degradation.
- API: `POST /chat/stream` (SSE), conversations CRUD, runs trace + cancel, approvals list/approve/reject, usage, models, providers, tools.
- Frontend: `/chat` (conversation list, streaming thread, proposal approve/reject with re-auth, usage + model display), nav link, dashboard link.
- Database: Alembic `0002_ai_core` (12 tables in schema `ai`) + `0003_ai_step_status`; seeded providers and fake model.
- Contracts: `scripts/export_openapi.py` (write + `--check`) and committed `packages/contracts/openapi.json`.
- Tests: 30 new AI unit tests + 20 AI integration tests + extended 50-check live smoke (`scripts/smoke_e2e.py`).

### Added — 2026-12-08 (Phase 4 — Central Memory & Knowledge Intelligence)
- Database: Alembic `0004_memory` creates `memory` schema (`memory_items`, `memory_versions`, `memory_links`, `memory_conflicts`, `documents`, `document_chunks`) with `vector(384)`, HNSW, and `tsvector` GIN indexes.
- Memory Service & Search: provenance defaults, near-duplicate rejection (`409 DUPLICATE_MEMORY`), conflict detection, versioned snapshots, sensitivity encryption (`content_enc`), hybrid vector + FTS retrieval, and document ingestion (`.pdf`, `.docx`, `.txt`, `.md`, `.csv`, `.json`) with SHA-256 dedup.
- Sensitivity & Domain Access Control: `sensitive` rows excluded by default (`403 SENSITIVE_ACCESS_REQUIRED` without `include_sensitive=true`) with audit logging; `domain_scope` cross-domain isolation (`403 DOMAIN_ACCESS_DENIED`).
- Embedding Provider Switching: `OpenAIEmbeddingProvider` (Matryoshka `dimensions=384`, retry/backoff, timeout, dimension validation), DB-backed switching via `GET/PUT /api/v1/ai/embeddings`, and `POST /api/v1/ai/embeddings/reembed`.
- Memory API & AI Integration: `/api/v1/memory/*` endpoints, `memory.search` built-in tool, and orchestrator `_memory_context()` untrusted-context injection.
- Frontend UI: `/memory` explorer dashboard, `/memory/[id]` detail/edit/versions/conflicts view, `/memory/conflicts` side-by-side resolution (`kept_a`, `kept_b`, `merged` with explicit approval, `dismissed`), `/memory/documents` upload + chunk inspector, and `/settings` AI & Embeddings panel.
- Evaluation & Tests: `scripts/eval_memory.py` + `apps/api/tests/eval/golden_memory.jsonl` (`precision@5=0.950`, `recall@10=1.000`, `MRR=0.956`), backend unit/integration/security tests, `apps/web/tests/memory.test.mjs`, and 64-check `scripts/smoke_e2e.py`.

### Not yet implemented
- Phases 5–10: life modules, computer control, integrations, autonomous execution, extra interfaces, production hardening.
- No external integration is configured; no live third-party API call has been made. Real-key LLM and OpenAI embedding verification remains blocked on an operator-supplied key.

---

## [0.1.0] — not released

Planned MVP: Phase 2 (infra/auth), Phase 3 (AI brain), Phase 4 (memory), Productivity + Academic + Goals, daily brief.
