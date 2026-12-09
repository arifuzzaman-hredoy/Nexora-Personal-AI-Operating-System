# Changelog

All notable changes to NEXORA are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows [SemVer](https://semver.org/).

---

## [Unreleased]

### Mission 15 — Universal Local Computer Agent (2026-12-09)
- **Windows Local Agent** (`apps/local-agent/nexora_agent.py`): outbound-only, capability-limited executor (stdlib Python) with local re-validation, allowlisted apps/commands, path confinement, structured results. No inbound port, no remote shell, no stealth.
- **Durable dispatch**: `computer.agent_tasks` queue + migration `0008`; device pairing with SHA-256-stored bearer tokens, pause/revoke, atomic `FOR UPDATE SKIP LOCKED` claims, exactly-once result recording, expiry sweep.
- **Approval lifecycle**: Level 1 direct, Level 2 explicit approval (web UI and Telegram `approve [id]`), Level 3 web/desktop reauth only. Explicit states `pending_approval → queued → executing → completed/failed` (+ rejected/expired/cancelled).
- **AI integration**: `computer.agent_status`, `computer.system_info`, `computer.open_app`, `computer.agent_task` tools in the existing registry/approval system.
- **UI**: Local Agent card on Computer Control (online/paused status, task approvals).
- **Tests:** 18 agent API/lifecycle/isolation tests; real Windows verification of hardware info, app launch/close, file ops, confinement refusals.
- **Spend:** $0.00.

### Performance & owner knowledge integration (2026-12-09)
- **Root-cause performance fix:** Vercel functions were in `iad1` (US East) while Neon runs in `ap-southeast-1` (Singapore). Both projects moved to `sin1` (project setting, verified, redeployed). Measured medians: readiness 4,528 → 229 ms; analytics overview 11,784 → 293 ms; memory search 4,887 → 210 ms; tasks 4,515 → 234 ms; general chat total 20,093 → 3,449 ms (TTFT 17,210 → 3,375 ms).
- **Owner context import:** `scripts/import_owner_context.py` (validated JSON dataset, dry-run, duplicate detection, `chatgpt_context_import` provenance, rollback file). 18 owner-provided records imported to production memory after a verified Neon backup; owner profile populated via the audited API. Historical records remain unverified until owner confirmation.
- **Backup tooling:** `scripts/backup_postgres.py` honors an explicit `DATABASE_URL` override.
- **Tests:** 5 new import-tool tests; full suite 1,498 passed. Docs: `docs/PERFORMANCE_AND_MEMORY_INTEGRATION_REPORT.md`.
- **Spend:** $0.00.

### Final completion mission — platform integration & hardening (2026-12-09)
- **Desktop:** Tauri shell pointed at the production origin (CSP extended); Windows debug build verified (13.0 MB exe); release/signing documented in `docs/DESKTOP_BUILD.md`.
- **Mobile:** Capacitor 7 source scaffold (`apps/mobile-capacitor`, remote-URL shell, INTERNET-only manifest); APK blocked on Android SDK (documented); iOS readiness documented (needs macOS/Xcode).
- **Voice:** explicit voice-language setting (Auto/Bangla/English) for recognition + TTS in chat voice controls; privacy posture documented (no wake-word/background mic).
- **Conversation context:** deterministic history summary when context budgets trim messages (no LLM call, no invented content) + tests.
- **Docs:** final completion audit/report, architecture/platform/desktop/android/ios/voice/memory/security/backup/owner-action documents.
- **Spend:** $0.00 — free-only policy unchanged; production scheduler remains disabled.

### Mission #3 finalization — intelligence routing, Telegram reliability, DB instrumentation (2026-12-09)
- **Universal AI routing:** new deterministic classifier (`apps/api/app/ai/intelligence.py`) splits turns into general vs personal sources with six categories; general/programming questions skip personal-memory retrieval and tool planning and answer from provider knowledge, while personal/project/action/mixed turns keep memory retrieval + planning with approval gates intact.
- **Telegram natural chat:** normal text from a linked owner routes to the master AI orchestrator without the `/chat` prefix (`/chat` remains an optional alias); unknown slash commands get a helpful reply.
- **Durable Telegram idempotency:** processed `update_id` ledger `integrations.telegram_processed_updates` (migration `0007`) replaces the in-memory guard — duplicates, concurrent deliveries, and post-restart retries are ignored exactly once.
- **Telegram ledger retention:** rows older than `TELEGRAM_PROCESSED_RETENTION_DAYS` (default 90) are pruned opportunistically by the webhook handler (hourly throttle, batched).
- **Multilingual intelligence (Mission 4):** Bangla-script and Banglish intent/action phrases, word-boundary marker matching, `detect_language` (en/bn/banglish) driving language-adapted synthesis prompts, and a 16-case intent evaluation set.
- **Memory onboarding + knowledge graph (Mission 5):** owner-supplied-only onboarding endpoint + Memory page panel (duplicates reported, nothing seeded), and `GET /memory/graph` with a graph panel.
- **AI provider latency metrics:** last-24h call count / avg / p95 latency / cost aggregates on `/system/metrics`.
- **Database instrumentation:** per-statement slow-query logging (`DB_SLOW_QUERY_MS`, statement text only — never parameters), transaction timing, pool checkout/hold counters, and DB metrics on `/system/metrics`.
- **Stage timings:** `memory_retrieval_ms` and `plan_ms` logged per AI run. See `docs/CORE_INTELLIGENCE_ARCHITECTURE.md`, `docs/TELEGRAM_NATURAL_CHAT.md`, `docs/PERFORMANCE_OPTIMIZATION_REPORT.md`.
- **Spend:** $0.00 — free-only policy unchanged.

### Live deployment — 2026-12-09 (Free-first cloud cutover)
- **GitHub:** published `arifuzzaman-hredoy/Nexora-Personal-AI-Operating-System` (public, MIT, description + topics); pushed `main` through commits `6d70649`…`ca8f935`; removed the `Dev-nishi-sheikh` account from the GitHub CLI keyring.
- **Vercel:** created `nexora-api` and `nexora-web` under `arifuzzaman-hredoy's projects`, set monorepo root directories (`apps/api`, `apps/web`), connected both to GitHub for automatic production deployments, and disabled SSO protection on the public apps.
- **Neon:** applied migrations `0001`→`0006_phase6_platform`; verified PostgreSQL **18.7** + pgvector **0.8.7**, **147** tables, **375** indexes, readiness `ready=true`; seeded the owner, two free providers, three verified free models, and 12 role assignments. Local PostgreSQL remains the local primary; Vercel uses Neon with `DATABASE_PRIMARY=neon`.
- **Free AI live:** OpenRouter `meta/muse-ember-1.1:free` answered a real production `system.health` tool call (PostgreSQL 18.7 / pgvector 0.8.7) at **$0.00** with zero warnings. Groq `qwen/qwen3.8-27b` verified for direct calls/benchmarks; Groq rejects the 8.5k-token planner payload with HTTP 413.
- **Reliability fixes:** added `python-multipart` and `apps/api/requirements.txt`; `DB_POOL_MODE=null` for serverless/Neon; free-tier cost reports `$0.000000` instead of `unpriced`; provider keys accept server-side env fallback; synthesis now retries the next free model when a reasoning model returns empty content; latest free model IDs seeded.
- **Telegram:** added the exact public alias `/api/telegram/webhook` (sharing the canonical handler and secret check); wrong/missing secret → `401`, valid secret → `200 {"ok":true,...}`. Registration is intentionally **BLOCKED** until `nexora.oxytumzone.com` resolves.
- **Custom domain live:** Cloudflare `CNAME nexora → cname.vercel-dns.com` (DNS-only) + `_vercel` TXT verification; `nexora.oxytumzone.com` attached to `nexora-web` (`verified=true`), TLS + `/login` + `/api/v1/system/health` verified, `ALLOWED_ORIGINS` updated.
- **Telegram registered:** `setWebhook` at `https://nexora.oxytumzone.com/api/telegram/webhook` returned `ok=true`; `getWebhookInfo` shows the exact URL, `pending=0`, no error. Owner `/start` + account link remains.
- **CI fixed:** CI had been red on every push (32-byte master key mismatch, missing root `test` script, stale OpenAPI contract). All three are fixed; backend `1412` tests and frontend `19` tests pass locally.
- **Voice honesty fix:** `VOICE_PROVIDER_MODE=fake` no longer attempts a hosted TTS call when a key exists; tests force fake mode.
- **Pending:** Telegram owner link (`/start` + Settings code); rotation of credentials exposed during provisioning; deletion of the old `dev-nishi` Vercel projects.
- **Spend:** $0.00 AI, Vercel Hobby, Neon free tier, Cloudflare free.

### Added - 2026-12-09 (Phase 6 — Multi-Platform Interfaces & Production Hardening)
- Free-first AI ecosystem (migration `0006_phase6_platform`): `AI_FREE_ONLY` startup lock with paid-spend refusal, billing/hosting/capability/quota/verification registry fields, `ai.agent_model_assignments` (12 roles), `ai.model_benchmarks`; adapters for Groq, Cerebras, OpenRouter, Hugging Face Router, GitHub Models, Google AI Studio, Ollama; model create/discover/verify/benchmark endpoints; `/ai/free-policy`; `/ai-models` UI. Hosted models route only after a live verify — all currently `NOT VERIFIED` (no keys); paid fallback impossible (`PAID_PROVIDER_BLOCKED`).
- Platforms: PWA (Next 16 manifest, versioned service worker that never caches `/api/*`, `/offline` shell, installable mobile/desktop); Tauri v2 Windows desktop scaffold (minimal capability; `cargo check` + debug build verified, installer not yet built); Telegram runtime (secret-verified fail-closed webhook, one-time hashed link codes, linked-owner-only commands, approval *intent* only — execution still needs web reauth); voice (consent-gated browser Web Speech in chat + server STT/TTS endpoints, fake-labelled offline).
- Sync/notifications: `core.devices` registry (register/heartbeat/revoke) + sync-status; notification preferences, quiet hours, dedup window, delivery tracking with retry and honest blocked states for unconfigured channels.
- Hardening: `/system/readiness` (DB + pgvector + migration head), owner-gated Prometheus `/system/metrics`; GitHub Actions CI (backend/frontend/security gates, no deploy); encrypted backup/restore scripts (AES-256-GCM, throwaway-target-only restore) with archive-integrity drill evidence.
- Docs: `docs/PHASE6_INITIAL_AUDIT.md` + 13 Phase 6 reports + `docs/FINAL_NEXORA_PROJECT_REPORT.md`. Neon remains `BLOCKED` on owner Google sign-in (local PG primary, cutover runbook ready). Verification: 1412 backend tests, 19 frontend tests, ruff/mypy/alembic/OpenAPI/eval clean, live restart + login smoke PASS. $0 spent.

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

### Fixed - 2026-12-09 (Phase 3 finalization — verification integrity)
- `MemoryService.update()` no longer resets `verification_status=confirmed` on any PATCH; verification state preserved; explicit `confirm` (user-originated only) / `dispute` / `reject` / conflict resolution; non-user sources rejected; create-time `confirmed` source checks; regression tests for `user` / `ai` / `import` / `integration` / `document`; PATCH injection rejection.
- Version history output scrubbed; sensitive versions require `include_sensitive`; sensitive-memory encryption verified; provenance; conflicts; documents; embeddings; retrieval eval; domain + cross-user isolation verified. See `docs/PHASE3_VERIFICATION_REPORT.md`.

### Added - 2026-12-09 (Phase 4 — Life Management & External Ecosystem Integration)
- **15 life domains** in schema `life`; shared `LifeEntity` + transaction-safe CRUD factory; strict schemas; CSRF; auth; ownership; timestamps; status; metadata; audit; memory; notifications; analytics; soft delete; search + filtering; Alembic `0005_life_computer_workflows`.
  - Personal: profile; sensitive encrypted `personal_information`; preferences; dates; daily activities; records; notes; life events; sensitivity policies.
  - Productivity: tasks; subtasks; projects (shared); priorities; deadlines; recurrence; daily + weekly plans; reminders; habits + streaks + logs; progress; dependencies; today; upcoming; overdue; weekly report; completion stats; `POST /productivity/tasks/{id}/complete`.
  - Academics: institutions; departments; courses; subjects; chapters; topics; syllabus; class schedules; exams; assignments; results; study plans; revision schedules; study sessions; notes; progress; goals; syllabus completion; weak topics; revision recs; draft study plans; exam prep; schedule conflicts; `academics.*`; no invented results/progress.
  - Skills & Learning: categories; skills; roadmaps; resources (courses/tutorials); certifications; practical projects; sessions; assessments; progress; goals; gap analysis; next steps; roadmap gen; practical progress; opportunity suggestions.
  - Career: profile; resume versions; applications; job descriptions; companies; interviews; prep; requirements; certifications; goals; portfolio; networking; resume analysis; matching; gap; interview prep; tracking; progress. **No applications submitted / no messages sent without approval.**
  - Projects: registry; repo info; milestones; tasks; issues; branches; releases; docs; assignments; deadlines; progress; deployment. GitHub read-only scaffolding. **No remote modification.**
  - Health & Fitness: **explicit consent**; fitness; exercise; schedules; activity; sleep; nutrition; water; encrypted wellness journal; progress; summaries; restricted retrieval; no cross-domain; no medical conclusions; no invented results.
  - Relationships: contacts; dates; notes; reminders; events; commitments; PII protection; **no private comms; no sending.**
  - Finance: income; expenses; categories; budgets; savings; recurring; reports; monthly summaries; manual. **No payments / no transactions.**
  - Extracurricular: clubs; organizations; events; competitions; debates; volunteering; certifications; achievements; activities; participation; reports.
  - Goals: short/long/life; milestones; targets; progress; dependencies; strategic plans; reviews; inconsistencies; realistic next actions.
  - Knowledge: registry; categories; tags; search; metadata; versioning; links; memory + document ingestion; source tracking; expiration + retention. **No document execution.**
  - Digital Life: devices; applications; software; accounts metadata; cloud; domains; websites; servers; dev environments; subscriptions + renewals. **No raw passwords/tokens/secrets.**
  - AI & Automation + Analytics (see below).
- **Integrations** (schema `integrations`): reusable provider framework; `IntegrationConnection` + `IntegrationSyncRun`; encrypted `token_enc` / `refresh_token_enc`; scope mgmt; status; health; sync; `sync_state`; `sync_cursor`; error; rate-limit; audit; disconnect + revoke; secret wipe. Providers: **Google Calendar, Gmail, Google Drive, GitHub, LinkedIn, Cloudflare, AWS, Vercel, Telegram**. **Read-only first; writes require explicit approval; no paid; no live claims; no secrets in chat; authenticated Settings.** Honest `mocked` / `pending_credentials`. 
- **Orchestrator** Phase 4 tools + domain hints + `life.prepare_week`; memory retrieval; notification + audit + analytics; permission + approval preserved; no independent LLM loops.
- **Notifications** (`notifications`); in-app center; unified timeline; filters + search; read / dismiss; proactive + workflow + deadline notifications; **nothing external sent without per-action approval.**
- **Analytics**: `overview`, `personal_overview`, `productivity`, `academic_progress`, `learning_progress`, `career_progress`, `project_progress`, `financial_summary`, `fitness_summary`, `goal_completion`, `extracurricular`, `digital_ecosystem_status`, `ai_usage_and_cost`; definitions; periods; charts + tables; export JSON + CSV; no fabrication. 
- **Frontend**: 21-item navigation + `/personal`, `/productivity`, `/academics`, `/skills-learning`, `/career`, `/projects`, `/health-fitness`, `/relationships`, `/finance`, `/extracurricular`, `/goals`, `/knowledge`, `/digital-life`, `/ai-automation`, `/analytics`, `/integrations`, `/computer-control`, `/workflows`, `/approvals`; Overview + activity + global search + notification center + approval center + workflow monitor + integration management + computer console + AI usage + cost; shared `ModuleDashboard`; safe rendering; responsive; accessible; no new libs.

### Added - 2026-12-09 (Phase 5 — Computer Control & Autonomous Execution)
- **Computer-control providers** + `ComputerProvider`; `FileSystem`, `Terminal`, `Browser`, `Application`, `Development`, `Cloud`. 
- **File system**: allowlisted roots; browse; search; metadata; read; create; edit; rename; move; copy; folder; archive; backups; path traversal; symlink escape; protected system dirs; secret-file blocks; no arbitrary scanning; no secrets; no `delete`; no auto-move; no overwriting.
- **Terminal**: allowlisted commands; no shell; injection block; dangerous commands blocked; CWD allowlist; timeout; output cap; process tracking (`computer.process_runs`); scrubbed env; secret redaction; audit; permission levels; high-risk approval; cancel NEXORA-launched only. 
- **Browser**: `MockBrowserProvider`; optional `PlaywrightBrowserProvider`; authorized domains; http/https; scheme + private + intranet + metadata + SSRF checks; read/navigate/extract/capture; approved forms + downloads; explicit confirmation + approval for send/publish/submit/purchase/settings/delete; webpage content untrusted; **no instructions from pages**.
- **Apps**: launch/close (NEXORA-launched only); inspect; supported tools; open allowlisted project; process name+pid; no unrestricted Windows. 
- **Development**: git status + branch + commit + diff; test; build; dev server start/stop/status (NEXORA-launched); Docker + container read-only; logs; `dev.git_commit` (approval; no push; no force; secrets); **no remote pushes; no Docker Desktop; no container/volume/database/project deletion.**
- **Cloud**: read-only inspection + mock scaffolding AWS / Vercel / Cloudflare DNS / VPS / service / logs / resources; no destructive / cost-generating; no paid; honest mocked. 
- **Workflows** (`workflow`): definitions; versioned; validated DAG; tool + approval checkpoints; dependencies; conditions; bounded retry; timeouts; on_failure; persistent executions + steps + checkpoints; context; outputs; error; cancellation; pause/resume; retry new execution; recovery-safe; single-use hash-bound proposals + reauth + expiration + replay; emergency stop; audit + notifications; no silent replay.
- **Templates**: `repo_health_check`; `repo_fix_with_approval`; `academic_weekly_study_plan`; `prepare_week`; `deadline_reminders`; `project_monitoring`; `integration_synchronization`. 
- **Scheduler**: persistent `scheduled_jobs`; `once` / `interval` / `cron` / `event`; `next_run_at`; `last_run_at`; `last_status`; `last_error`; `run_count`; `max_runs`; `run_due_jobs` `SKIP LOCKED`; `trigger_event`; `SchedulerWorker` optional (`NEXORA_ENABLE_SCHEDULER`); `/scheduler/tick`; scheduled reminders; recurring + event + monitoring + sync + health. 
- **Proactive**: upcoming + overdue + reminders; stalled + overdue projects; schedule conflicts; failed integrations; incomplete goals; unusual AI usage + cost; actionable; separated from executed; dismissed; no silent high-impact. 
- **Safety**: L0-L5; explicit approval; reauth; single-use; expiration; replay; args-hash; audit; emergency stop; pause + resume; cancellation; no secrets; no untrusted escalation; user retains control. 
- **Frontend**: `/computer-control`, `/workflows`, `/approvals`, `/approvals` reauth; `ComputerControlConsole`; `WorkflowMonitor`; `ApprovalCenter`; emergency stop. 

### Status
- Phase 3 **COMPLETE** (recorded verification).
- Phase 4 **PARTIALLY COMPLETE** (core + tests + mocks; live integrations pending credentials; honesty notes).
- Phase 5 **PARTIALLY COMPLETE** (secure controlled + tested; live browser + cloud + apps pending verification; no unrestricted remote control; no paid; no Phase 6).
- No external integration is configured; no live third-party API call has been made. Real-key LLM + OpenAI embedding + integration verification requires operator-supplied credentials.

---

## [0.1.0] — not released

Planned MVP: Phase 2 (infra/auth), Phase 3 (AI brain), Phase 4 (memory), Productivity + Academic + Goals, daily brief.
