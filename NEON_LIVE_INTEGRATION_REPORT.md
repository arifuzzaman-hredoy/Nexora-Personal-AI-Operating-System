# Neon Live Integration Report

**Date:** 2026-12-09
**Status:** LIVE VERIFIED (readiness + direct read-only schema query)
**Cost:** $0.00 (Neon free tier)

## Architecture decision

- **Local PostgreSQL is the primary database on this machine.** Nothing local was
  dropped, reset, or migrated to Neon.
- **Neon is the cloud/standby database.** Vercel runs with
  `DATABASE_PRIMARY=neon` + `NEON_DATABASE_URL`, so the deployed API talks to
  Neon without changing the local development experience.
- `effective_database_url` in `apps/api/app/core/config.py` selects
  `NEON_DATABASE_URL` when `DATABASE_PRIMARY=neon`, otherwise `DATABASE_URL`.
- `DB_POOL_MODE=null` makes the SQLAlchemy engine use `NullPool` on serverless,
  so Vercel functions do not exhaust Postgres connections; Neon's pooler
  handles fan-in.

## Verified evidence

### Live readiness endpoint

```text
GET https://nexora-api-mu.vercel.app/api/v1/system/readiness
HTTP 200
ready              = true
database_primary   = neon
neon_configured    = true
free_only          = true
migration_version  = 0006_phase6_platform
expected_head      = 0006_phase6_platform
```

### Health endpoint

```text
GET https://nexora-api-mu.vercel.app/api/v1/system/health
HTTP 200
database.status = ok
database.detail = PostgreSQL 18.7 (1a43115)
pgvector.status = ok
pgvector.detail = v0.8.7
environment     = production
```

### Direct read-only schema query (no secrets printed)

```text
version      : PostgreSQL 18.7 (1a43115) aarch64-unknown-linux-gnu
extensions   : vector 0.8.7
tables       : 147
indexes      : 375
alembic      : 0006_phase6_platform
tables_by_schema:
  ai           14
  computer      1
  core          5
  integrations  4
  life        107
  memory        6
  notifications 3
  proactive     1
  public        1
  workflow      5
```

### Seed state

- Owner account `owner@nexora.app` exists on Neon (login through the web proxy
  returns `200`).
- AI providers `groq` and `openrouter` are present and enabled.
- Free models registered: `qwen/qwen3.8-27b` (Groq),
  `recursive/flint-v1.1:free`, `meta/muse-ember-1.1:free` (OpenRouter).
- 12 `ai.agent_model_assignments` role rows created.
- Usage for 2026-12-09 grows with each verified production chat call and
  reports `cost_usd = 0.0`.

## Migrations

`alembic upgrade head` was run against Neon up to
`0006_phase6_platform` (Phase 6 platform schema: free-first AI registry,
benchmarks, agent model assignments, integrations, devices, notifications).
No destructive migration was executed and no local database was touched.

## Operational notes

- The pooled Neon DSN is required for serverless; the app normalizes
  `postgresql://` / `postgresql+psycopg://` prefixes.
- The Neon password was provisioned during setup and appears in the local
  gitignored `.env`. **Rotate it** after the deployment is stable and update
  `NEON_DATABASE_URL` in Vercel.
- Backups: Phase 6 encrypted backup/restore scripts remain the recovery path;
  Neon free tier is not a substitute for an owner-held backup.

## Verdict

Neon is **live verified** as the cloud database: real PostgreSQL 18.7 +
pgvector 0.8.7, 147 tables, 375 indexes, head migration applied, readiness
`true`, and a production API that reads and writes through it. Local
PostgreSQL remains untouched as the primary for development.
