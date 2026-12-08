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

### Not yet implemented
- Phases 3–10: AI gateway/orchestrator, memory, life modules, computer control, integrations, autonomous execution, extra interfaces, production hardening.
- No external integration is configured; no live third-party API call has been made.

---

## [0.1.0] — not released

Planned MVP: Phase 2 (infra/auth), Phase 3 (AI brain), Phase 4 (memory), Productivity + Academic + Goals, daily brief.
