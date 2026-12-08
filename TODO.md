# NEXORA — TODO

**Updated:** 2026-12-08
Legend: `[ ]` open · `[x]` done · `[~]` in progress · `[!]` blocked

---

## Phase 0 — Environment audit
- [x] Inspect working directory (empty)
- [x] Hardware inventory (Ryzen 5 7430U, 16 GB, no GPU)
- [x] Toolchain inventory (Node 22, Python 3.14, Docker CLI, Git)
- [x] WSL2 inventory (Ubuntu default, 6 GB RAM, systemd)
- [x] Disk audit (C: 11.6 GB free — critical)
- [x] Git configuration check (no global identity)
- [x] Credential presence check (none)
- [x] Existing project analysis (none to reuse)
- [x] Write `docs/ENVIRONMENT_AUDIT.md`

## Phase 1 — System blueprint
- [x] `docs/PROJECT_VISION.md`
- [x] `docs/SYSTEM_ARCHITECTURE.md`
- [x] `docs/AGENT_ARCHITECTURE.md`
- [x] `docs/DATABASE_DESIGN.md`
- [x] `docs/MEMORY_ARCHITECTURE.md`
- [x] `docs/SECURITY_ARCHITECTURE.md`
- [x] `docs/INTEGRATION_MATRIX.md`
- [x] `docs/API_SPECIFICATION.md`
- [x] `docs/DEVELOPMENT_ROADMAP.md`
- [x] `docs/TESTING_STRATEGY.md`
- [x] `docs/DEPLOYMENT_GUIDE.md`
- [x] `docs/DEPENDENCY_MATRIX.md`
- [x] `docs/RISK_ASSESSMENT.md`
- [x] `docs/COST_MODEL.md`
- [x] `docs/COMPLEXITY_ESTIMATE.md`
- [x] `README.md`, `TODO.md`, `CHANGELOG.md`, `ARCHITECTURE_DECISIONS.md`, `IMPLEMENTATION_STATUS.md`
- [x] `.gitignore`, `.env.example`
- [x] Initial directory structure
- [x] Git repository initialized with design commit
- [x] Documentation validated (`scripts/verify_docs.py`)

## Pre-flight (user actions, required before Phase 2)
- [ ] Start Docker Desktop and confirm `docker version` works
- [ ] Relocate Docker disk image to `G:\DockerData` (or free ≥ 15 GB on `C:`)
- [ ] Confirm ≥ 20 GB free on `G:`
- [ ] (Optional) Set WSL memory to 8 GB in `%USERPROFILE%\.wslconfig`
- [ ] Decide: local-only deployment, or also a VPS?
- [ ] Decide: which LLM provider to use for Phase 3

---

## Phase 2 — Core infrastructure  ✅ complete (2026-12-08)
- [x] Root `package.json` workspaces + `apps/api/pyproject.toml`
- [x] `apps/api/app/main.py` app factory, lifespan, middleware chain
- [x] `core/config.py` (pydantic-settings, fail-fast, `SecretStr`)
- [x] `db/session.py` (async engine, session factory, `check_database`, UTC connections)
- [x] `core/logging.py` (JSON logs + secret redaction)
- [x] `core/errors.py` (error registry + handlers)
- [x] `core/security.py` (Argon2id, token hashing, CSRF, AES-GCM, RFC 6238 TOTP)
- [x] Alembic baseline: `users`, `sessions`, `user_settings`, `audit_log`
- [ ] `idempotency_keys` table — deferred to Phase 3 with the first idempotent mutations
- [x] Auth endpoints (setup-status, bootstrap, login, logout, logout-all, session, reauth, password, sessions, TOTP)
- [x] Session handling + CSRF enforcement (dependency on every mutating route, verified by an introspection test)
- [x] Rate limiter (in-process fixed window, per-IP + per-session) — Redis deferred (ADR-017)
- [x] Audit service with hash chain + tamper detection + redaction
- [x] `GET /system/health`, `GET /system/info`, `GET /system/ping`
- [x] Dockerfiles (api, web) + `docker-compose.yml` — validated with `docker compose config -q`, not run (disk constraint)
- [x] `.env.example` finalized; startup rejects a missing or short master key
- [x] Next.js shell: login/first-run, dashboard, settings, dark/light theme, error pages
- [ ] Typed client generated from OpenAPI — `lib/types.ts` is hand-written for now; generation + drift check in Phase 3
- [x] Backend tests: auth, authz, CSRF, rate limit, audit, health, settings (92 passing)
- [~] Frontend tests: covered by a 32-check live HTTP end-to-end script; Playwright journeys in Phase 10
- [ ] CI pipeline (no remote yet) — local gates: ruff, mypy, pytest, tsc, next build
- [x] Verification: native quickstart run end to end, evidence in `IMPLEMENTATION_STATUS.md`

## Carried-forward gaps (tracked, not hidden)
- [ ] ESLint for the web app (typescript-eslint lacks native TS 7 support; use the Next.js documented TS6 alias or wait for upstream)
- [ ] Playwright chromium suite for first-run, login, settings journeys
- [x] OpenAPI export to `packages/contracts` + drift check (`scripts/export_openapi.py --check`)
- [ ] `openapi-typescript` client generation (types are hand-written and checked against the contract; generation is a follow-up)
- [ ] CI workflow file once a remote exists
- [ ] Move rate limiting to Redis/Postgres before running more than one API worker

## Phase 3 — Master AI brain  ✅ complete (2026-12-08)
- [x] `ai/` provider Protocol + registry (`app/ai/providers/registry.py`)
- [x] OpenAI adapter (real, untested against a live key)
- [x] Anthropic adapter (real, untested against a live key)
- [x] OpenAI-compatible adapter (Ollama/OpenRouter/Groq)
- [x] Fake provider for tests (deterministic planner + streamed synthesis)
- [x] Model registry seed + capability flags (`ai.models`)
- [x] Token counting + cost accounting (`llm_calls`, `usage_daily`)
- [x] Fallback chain with 429/5xx handling + bounded retries
- [x] Orchestrator: intent router, context assembler, typed planner, executor, verifier, synthesizer
- [x] Tool registry with level gating + JSON Schema validation (central `invoke()`)
- [x] Phase 3 tool catalogue (system.health, settings.get, settings.update_preferences, conversation.rename)
- [ ] Remaining 6 tools (tasks create/list, memory search, calendar list, daily brief, provider ping) — arrive with their Phase 4/5 modules
- [x] SSE chat streaming (Starlette `StreamingResponse`)
- [x] Run traces (`agent_runs`, `agent_steps`)
- [x] Action proposals + approval hash + stale/expiry/replay detection
- [x] Emergency stop honored in the pipeline (pause blocks proposals and execution)
- [x] Cost ceiling enforcement test (daily + per-run budgets)
- [~] Prompt-injection corpus (20 cases) → 0 mutations — deferred to Phase 5 when the mutating tool surface grows beyond preferences/rename
- [ ] Verification: real key, real streamed answer, real cost row — blocked on an API key (see `IMPLEMENTATION_STATUS.md`); fake-provider path is fully verified offline

## Phase 4 — Central memory  ✅ complete (2026-12-08)
- [x] `memory` schema + migration (`0004_memory`)
- [x] Write pipeline with provenance rules
- [x] Dedupe + contradiction detection + conflict resolution (`kept_a`, `kept_b`, `merged`, `dismissed`)
- [x] Embedding provider switching (`fake` + `openai` with `dimensions=384`) + re-embed (`POST /ai/embeddings/reembed`)
- [x] Hybrid search (vector + tsvector) with published scoring + `memory.search` tool + orchestrator wiring
- [x] Sensitivity-aware access control (`SENSITIVE_ACCESS_REQUIRED`, audit) + `domain_scope` isolation
- [x] Versioning + snapshot history
- [x] Document ingestion (md, txt, pdf, docx, csv, json) + SHA-256 dedup
- [x] Confirm / dispute / reject / archive / restore / delete endpoints + `/memory` dashboard UI
- [x] Golden-set eval harness (`scripts/eval_memory.py` + `tests/eval/golden_memory.jsonl`, 20 representative cases)
- [x] Verification: precision@5 = 0.950 (≥ 0.85), recall@10 = 1.000 (≥ 0.80), zero sensitive or cross-domain leakage

## Phase 5 — Life modules
- [ ] Productivity (tasks, events, time, habits, focus)
- [ ] Academic (subjects, syllabus, topics, exams, results)
- [ ] Goals (short/long, dependencies)
- [ ] Projects
- [ ] Skills
- [ ] Knowledge
- [ ] Personal
- [ ] Career
- [ ] Health
- [ ] Relationships
- [ ] Finance
- [ ] Extracurricular
- [ ] Future planning
- [ ] Reporting engine
- [ ] Digital life surfaces

## Phase 6 — Computer control
- [ ] Agent skeleton + pairing flow
- [ ] Outbound WSS + heartbeat
- [ ] Per-action HMAC signatures + expiry
- [ ] Capability advertisement + enforcement
- [ ] Screenshot (L0)
- [ ] File read/write with path jail
- [ ] App launch + window management
- [ ] Mouse/keyboard
- [ ] Shell allowlist
- [ ] Playwright browser automation
- [ ] Panic hotkey / kill switch
- [ ] Security tests (unsigned, expired, escape, metacharacters)

## Phase 7 — Integrations
- [ ] GitHub (read → issue create)
- [ ] CalDAV / Google Calendar
- [ ] Telegram notifications
- [ ] Cloudflare read-only inventory
- [ ] Vercel read-only
- [ ] SSH/VPS command execution (allowlisted)
- [ ] Live verification recorded per integration

## Phase 8 — Autonomous execution
- [ ] Worker process + APScheduler
- [ ] DB-backed job definitions + runs
- [ ] Monitors (overdue, conflicts, idle projects, habits, budget, dates, renewals)
- [ ] Daily brief (data-only path)
- [ ] Weekly/monthly reports
- [ ] Approval inbox + notification channels
- [ ] Emergency stop verified end-to-end

## Phase 9 — Interfaces
- [ ] PWA installability + offline shell
- [ ] Desktop wrapper
- [ ] Telegram bot (inbound commands, allowlist)
- [ ] Voice interface (research spike first)

## Phase 10 — Production hardening
- [ ] Authz matrix complete
- [ ] Secret-leak log scan
- [ ] Dependency audit clean
- [ ] Backup + restore drill
- [ ] Metrics + dashboards
- [ ] Performance budgets met
- [ ] Documentation review
- [ ] Deployment verification from scratch

---

## Cross-cutting
- [ ] Import-linter rule: `modules` never imports `agents`
- [ ] OpenAPI drift check in CI
- [ ] Migration reversibility review
- [ ] Retention jobs (audit 2 y, llm_calls 180 d, screenshots 30 d)
- [ ] Privacy: export + erase endpoints
