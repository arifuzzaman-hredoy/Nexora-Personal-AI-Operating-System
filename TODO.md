# NEXORA — TODO

**Updated:** 2026-12-09
Legend: `[ ]` open `[x]` done `[~]` in progress `[!]` blocked

---

## NEW SIX-PHASE ROADMAP — current mission (Phases 3-5)

### Phase 3 - Central Memory & Knowledge Intelligence `[x] COMPLETE (2026-12-09)`
- [x] Verification-status bug fixed; no PATCH reset; explicit verification policy
- [x] Regression tests for `user` / `ai` / `import` / `integration` / `document`
- [x] Provenance; versioning; conflicts + resolution; sensitive encryption; redaction
- [x] Document ingestion; embedding identity; retrieval quality eval
- [x] Sensitive excluded; domain isolation; cross-user isolation; untrusted retrieval
- [x] No memory-derived permissions; no approval bypass; no document instruction override
- [x] Docs + verified completion report (`docs/PHASE3_VERIFICATION_REPORT.md`); Git checkpoint
- [x] `IMPLEMENTATION_STATUS.md`; `CHANGELOG.md`; `README.md`; `TODO.md`; memory docs

### Phase 4 - Life Management & External Ecosystem `[~] PARTIALLY COMPLETE`
- [x] Shared architecture; schema `life`; per-domain models; migration; services; API; schemas; authz; audit; frontend; dashboard; search + filters; tests; docs
- [x] **1 Personal** profile + info + preferences + dates + activities + records + notes + events; sensitive policy + encryption
- [x] **2 Productivity** tasks + subtasks + projects + priorities + deadlines + recurrence + plans + reminders + habits + progress + dependencies; today + upcoming + overdue + weekly + stats
- [x] **3 Academics** institutions + departments + courses + subjects + chapters + topics + syllabus + schedules + exams + assignments + results + study + revision + sessions + notes + progress + goals; AI drafts + analysis; no invention
- [x] **4 Skills & Learning** skills + categories + roadmaps + resources + certifications + projects + sessions + assessments + progress + goals; gap + next + roadmap + practical + opportunities
- [x] **5 Career** profile + resumes + applications + JDs + companies + interviews + prep + requirements + certifications + goals + portfolio + networking; analysis + matching + gap + interview + tracking + progress; no submit/send without approval
- [x] **6 Projects + Assignments** registry + repo + milestones + tasks + issues + branches + releases + docs + assignments + deadlines + progress + deployment; GitHub read-only; monitoring + summaries + reports; no remote writes
- [x] **7 Health & Fitness** consent + goals + exercise + schedules + activity + sleep + nutrition + water + encrypted journal + progress + summary; restricted; no medical; no invention
- [x] **8 Relationships** contacts + dates + notes + reminders + events + commitments; PII; no private comms; no sending
- [x] **9 Finance** income + expenses + categories + budgets + savings + recurring + reports + monthly; manual; no payments
- [x] **10 Extracurricular** clubs + orgs + events + competitions + debates + volunteering + certifications + achievements + activities + participation + reports
- [x] **11 Goals** life + short + long + milestones + targets + progress + dependencies + strategic + reviews; inconsistencies + realistic next
- [x] **12 Knowledge** registry + categories + tags + search + metadata + versioning + links + memory + source + expiration + retention; no execution
- [x] **13 Digital Life** devices + apps + software + accounts metadata + cloud + domains + websites + servers + dev env + subscriptions + renewals; no secrets
- [x] **14 AI & Automation** orchestrator + capability + tool + workflow + templates + history + approvals + schedules + usage + errors + cost
- [x] **15 Analytics** all listed reports; source-grounded; definitions; periods; charts + tables; export; no fabrication
- [x] **Memory** per-domain provenance + sensitivity + unverified; cross-domain guard; no permission grants
- [x] **Notifications** in-app + timeline + proactive + workflow; no external without approval
- [x] **Integrations framework** auth strategy + encrypted tokens + scopes + status + health + sync + error + rate-limit + audit + disconnect/revoke
- [x] Providers scaffolding + mock tests: Google Calendar; Gmail; Google Drive; GitHub; LinkedIn; Cloudflare; AWS; Vercel; Telegram
- [x] Read-only first; writes require explicit approval; no paid; no secrets in chat; Settings configuration; **honest MOCKED / pending credentials; no pretend live**
- [x] Orchestrator cross-domain; `life.prepare_week`; `prepare_week`; `academic_weekly_study_plan`
- [ ] Live verification per integration when credentials are supplied
- [ ] OAuth callbacks + provider-specific live adapters pending verification

### Phase 5 - Computer Control & Autonomous Execution `[~] PARTIALLY COMPLETE`
- [x] Provider-based `ComputerProvider`; FileSystem + Terminal + Browser + Application + Development + Cloud; common interface
- [x] Everything through central `ToolRegistry` + L0-L5 + approval; nothing unrestricted
- [x] **File system** allowlists; traversal; symlink; protected; secret; browse + search + metadata + read + create + edit + rename + move + copy + folder + archive; backups; no delete; no auto-move; no overwrite
- [x] **Terminal** allowlist; no shell; injection; dangerous; CWD; timeout; output; process tracking; env scrub; secret redaction; audit; permission; approval; cancel NEXORA-launched
- [x] **Browser** policy + `MockBrowserProvider` + optional Playwright; authorized sites; scheme + private + SSRF; read + extract + navigate + capture; approved forms + downloads; explicit confirmation + approval for hazardous; untrusted pages; no instruction override
- [ ] Live Playwright verification when package + authorized test targets are available
- [x] **Application** launch + close (NEXORA-launched) + inspect + supported dev tools + open project + process name/pid; no unrestricted Windows
- [x] **Development** git status + branch + commit summary + diff; test; build; dev server; docker read-only; logs; `dev.git_commit`; no push; no Docker Desktop; no container/volume/db/project deletion
- [x] **Cloud** read-only + mocked scaffolding AWS + Vercel + Cloudflare DNS + VPS + service + logs + monitoring; no destructive; no paid; honest mocked
- [ ] Live read-only cloud verification when authorized credentials exist; no writes
- [x] **Workflow** definitions + DAG + conditions + retries + timeouts + failure + checkpoints + history + cancellation + recovery-safe + persistent; approvals + reauth + single-use + expiration + replay + args-hash; emergency stop; pause/resume; audit; notifications
- [x] **Scheduler** once + interval + cron + event; reminders; recurring; monitoring + sync + health; persistent; `SchedulerWorker` optional; `scheduler/tick`; per-user
- [x] **Proactive** upcoming + overdue + stalled + conflicts + failed + incomplete + unusual costs + reminders; suggestions separated; no silent high-impact
- [x] Templates `repo_health_check`; `repo_fix_with_approval`; `academic_weekly_study_plan`; `prepare_week`; `deadline_reminders`; `project_monitoring`; `integration_synchronization`
- [x] `docs/PHASE5_COMPUTER_CONTROL.md`
- [x] Security test pack; API + registry + workflow + scheduler + proactive tests

### Phase 6 - Multi-Platform Interfaces & Production Hardening `[~] PARTIALLY COMPLETE (2026-12-09)`
- [x] Stage 1 repository + environment audit (`docs/PHASE6_INITIAL_AUDIT.md`)
- [x] Free-first ecosystem: `AI_FREE_ONLY` lock (validator + registry + orchestrator), model registry fields, agent assignments, benchmarks, verify-to-route; adapters Groq/Cerebras/OpenRouter/HF/GitHub Models/Gemini/Ollama; `/ai-models` UI
- [x] Web completion + PWA (manifest, service worker, offline shell) as the mobile surface; voice controls in chat (consent-gated); `/devices`; `/observability`
- [x] Desktop: Tauri v2 scaffold; `cargo check` + debug build verified (installer/signing/GUI launch pending)
- [x] Telegram runtime: secret webhook (fail-closed), one-time link codes, linked-only commands, approval-intent only; UI linking card
- [x] Voice server endpoints (fake-labelled offline; live needs key/local model)
- [x] Device registry + heartbeat/revoke + sync status; notification preferences + quiet hours + dedup + deliveries
- [x] Readiness + gated metrics (Prometheus text); CI workflow (no deploy job); encrypted backup/restore scripts + archive drill
- [x] Security audit (`docs/PHASE6_SECURITY_AUDIT.md`); 13 Phase 6 docs + final project report; full verification (1412 backend + 19 frontend tests, live smoke)
- [!] Neon: owner Google sign-in required (console tab left open) — then pooled URL into server `.env` only
- [!] Hosted free AI: owner adds a free key in AI Models → Verify (or installs Ollama + small model)
- [!] Telegram live: bot token + webhook secret + public HTTPS webhook URL
- [ ] Playwright package install for live browser automation (adapter ready)
- [ ] Desktop NSIS installer + signing (`cargo tauri build`)
- [ ] Full restore drill: DB admin grants `CREATEDB` once (or run as postgres)
- [ ] Public deployment (host choice + TLS) — guide ready, nothing deployed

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
