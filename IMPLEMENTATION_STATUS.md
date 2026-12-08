# NEXORA — Implementation Status

**Last updated:** 2026-12-08
**Rule:** a feature is only `DONE` when it has code, tests, and recorded verification evidence. Everything else is `PLANNED`, `IN PROGRESS`, or `BLOCKED`.

---

## Phase status

| Phase | Status | Evidence |
|-------|--------|----------|
| 0 — Environment audit | ✅ DONE | `docs/ENVIRONMENT_AUDIT.md`, commands reproduced on 2026-12-08 |
| 1 — System blueprint | ✅ DONE | 15 docs + 4 tracking files in repo |
| 2 — Core infrastructure | ✅ DONE | 92 backend tests, 32-check end-to-end smoke, `npm run build`, `docker compose config`; §Phase 2 below |
| 3 — Master AI brain | ⬜ NOT STARTED | — |
| 4 — Central memory | ⬜ NOT STARTED | — |
| 5 — Life management | ⬜ NOT STARTED | — |
| 6 — Computer control | ⬜ NOT STARTED | — |
| 7 — Integrations | ⬜ NOT STARTED | — |
| 8 — Autonomous execution | ⬜ NOT STARTED | — |
| 9 — Interfaces | ⬜ NOT STARTED | — |
| 10 — Production hardening | ⬜ NOT STARTED | — |

**Overall build progress:** 2 of 11 phases complete. Against the roadmap's
41–52 week estimate for the full vision, Phase 2 (3–4 weeks) is ≈8% of total
effort, while the Phase 2 *exit criteria* — runnable API, web shell, database,
auth, tests — are fully met.

---

## What actually exists right now

| Artifact | State |
|----------|-------|
| Documentation set | 15 files under `docs/` + README, TODO, CHANGELOG, 17 ADRs, this file |
| Backend | FastAPI 0.165.2 app, 40 modules/files, Python 3.12.16 venv (`apps/api`) |
| Frontend | Next.js 16.5.1 App Router, React 19.3.1, Tailwind 4.3.5, TypeScript 7.0.2 |
| Database | PostgreSQL 18.7 + pgvector 0.8.1 (native WSL2), databases `nexora` and `nexora_test` |
| Migrations | Alembic `0001_initial` applied; `core.users`, `core.sessions`, `core.user_settings`, `core.audit_log` |
| Running services | none (stopped after verification; start with `scripts`/docs §3) |
| Tests | 92 backend tests green; 32-check live end-to-end smoke green |
| Container packaging | `docker-compose.yml` + 2 Dockerfiles, validated with `docker compose config -q`; **not run** (disk constraint) |
| Git repository | 4 prior commits + Phase 2 commit |
| External integrations | **none configured, none claimed** |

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

## Verified vs. assumed

### Verified (measured on this machine, 2026-12-08)
- PostgreSQL 18.7 running natively; `vector` extension 0.8.1 enabled in `nexora` and `nexora_test`
- `alembic upgrade head` applies `0001_initial` to both databases
- 92 backend tests pass against real PostgreSQL (`python -m pytest` → `92 passed in 27.23s`)
- `ruff check app tests alembic` → clean; `mypy app` → no issues in 40 files
- `npm run typecheck` clean; `npm run build` succeeds (Next 16.5.1 / TS 7.0.2)
- 32/32 live end-to-end checks pass through `localhost:3000` → Next proxy → uvicorn → Postgres:
  first-run setup, cookie flags (`HttpOnly`, `SameSite=Lax`, `Path=/`), CSRF rejection (403),
  settings round-trip, autonomy pause → re-auth → resume, re-auth single-use, TOTP enroll and
  enforced login, session revoke, logout-all
- `docker compose config -q` validates the prepared topology
- `python scripts/verify_docs.py` → OK (21 docs, 3,610 lines, 21 internal links, fences balanced)
- Node 22.22.0 (Windows) / 22.22.1 (WSL), npm 10.9.4, Git 2.55.0 (Windows)
- `C:` 11.6 GB free, `G:` 26.6 GB free, Docker daemon stopped

### Assumed (not yet verified)
- pgvector HNSW performance at 20k–100k vectors on this hardware (Phase 4)
- Windows automation libraries across this laptop's display scaling (Phase 6)
- Provider APIs and pricing remain as documented (Phase 3)
- Docker image builds succeed (daemon unavailable; only config validated)

---

## Blockers

| ID | Blocker | Impact | Resolution |
|----|---------|--------|-----------|
| B1 | Docker daemon stopped | Cannot build/run the Compose stack | User starts Docker Desktop; native path covers daily work |
| B2 | `C:` disk nearly full (11.6 GB) | Risk of build/DB failure if images are built | Relocate Docker data root to `G:` first (never delete the VHDX) |
| B3 | No LLM API key | Phase 3 cannot be live-verified | User provides one key via Settings/`.env` |
| B4 | ~~Git identity not set~~ | Resolved | Repo-local identity `Arifuzzaman Hredoy <arifuzzamanhredoy@gmail.com>` |
| B5 | WSL RAM 6 GB | Build OOM risk | Raise to 8 GB in `.wslconfig` (optional) |

---

## Known limitations (deliberate, tracked)

1. **Rate limiting is in-process** — correct for one worker, must move to Redis/Postgres before scaling out (ADR-017).
2. **No ESLint yet** — `typescript-eslint` does not support the native TypeScript 7 compiler API; `tsc --noEmit` plus `next build` are the current gates, and Next.js documents a TS6-alias workaround. Scheduled for Phase 10 (recorded in `TODO.md`).
3. **No Playwright suite** — Phase 2 journeys are covered by a 32-check HTTP-level end-to-end script run against the real stack; browser automation is a Phase 10 deliverable.
4. **No OpenAPI type generation** — `lib/types.ts` is hand-written and matches `docs/API_SPECIFICATION.md`; `packages/contracts` stays empty until the contract step lands (Phase 3, with CI drift check).
5. **No CI pipeline** — the repo has no remote yet; all gates are run locally and recorded below.
6. **`/system/metrics`** returns 501/absent by design (`ENABLE_METRICS=false`) until the metric registry exists (ADR-013).
7. **No worker service** — no job runner exists before Phase 3/8; Compose deliberately omits an idle container.

---

## Per-module matrix

| Module | Schema | Service | API | UI | Tests | Status |
|--------|--------|---------|-----|----|-------|--------|
| Auth & sessions | ✅ | ✅ | ✅ | ✅ | ✅ | **DONE** |
| Settings / preferences | ✅ | ✅ | ✅ | ✅ | ✅ | **DONE** |
| Audit log | ✅ | ✅ | — (read endpoint Phase 10) | — | ✅ | **DONE** (write/verify) |
| System health | n/a | ✅ | ✅ | ✅ (card) | ✅ | **DONE** |
| Personal … Automation (16 modules) | — | — | — | — | — | PLANNED |

---

## Verification log

| Date | Check | Command | Result |
|------|-------|---------|--------|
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

---

## Honesty checklist for future updates

Before changing any status to DONE, answer all of these:

1. Is there a test that fails if the feature breaks?
2. Did I run the exact command a user would run?
3. Did I observe the expected result, with a timestamp?
4. Is the evidence path recorded in the verification log?
5. Does the documentation match the actual behavior (including limitations)?
