# NEXORA — Phase 6 Neon Database Setup

**Date:** 2026-12-09 · **Status:** `BLOCKED (user authentication required)` — application stays on local PostgreSQL

## Verified current state

- `DATABASE_URL` host: `127.0.0.1:5432` — **local WSL2 PostgreSQL 18.7 + pgvector 0.8.1**. Not Neon. No `sslmode` param (correct for localhost).
- Databases `nexora` (dev) and `nexora_test` (tests) at migration head `0006_phase6_platform`; `alembic check` clean.
- Browser check (authorized in-app browser): `https://console.neon.tech/` presents the
  **login page — not authenticated**. The Neon tab was left open/focused for the owner.
  Google sign-in was **not** attempted by the agent: entering account credentials or
  completing MFA/CAPTCHA is human-only, and browser passwords/cookies are never read.

Nothing was created, upgraded, purchased, or switched. Local data is untouched.

## What Phase 6 prepared (Neon-ready)

- Config accepts a Neon URL unchanged (`postgresql+psycopg://…@…aws.neon.tech/…?sslmode=require`);
  `DATABASE_PRIMARY=neon` + host detection (`is_neon_database`) feed status surfaces
  (`/system/readiness`, `/devices/sync-status`, Observability) **without ever printing the URL**.
- Pooled endpoint guidance: use the `-pooler` host for the app (transaction pooling suits
  SQLAlchemy/async drivers); keep a direct (`-pooler`-less) string for migrations if Neon advises.
- Encrypted backup/restore scripts ready ([PHASE6_BACKUP_RECOVERY.md](PHASE6_BACKUP_RECOVERY.md)) —
  take a backup **before** any cutover, restore-drill it, then switch `DATABASE_URL` in server `.env` only.
- Migrations are plain Alembic DDL already proven on PG 18 + pgvector; Neon supports
  `CREATE EXTENSION vector` on its free tier (owner confirms in console; if unavailable,
  memory vectors stay blocked — surfaced by `/system/health` pgvector probe).

## Exact owner steps to unblock (10 minutes)

1. In the open Neon tab, sign in with Google (complete any MFA yourself).
2. Open the existing project or **Create project** → name `nexora`, region nearest
   you (e.g. Singapore/ap-southeast-1 if offered), **Free plan**. Do not upgrade.
3. In the project dashboard copy the **pooled** connection string (role `neat…`/`nexora`-style owner role).
4. On this machine's server `.env` (never chat, never git): set
   `DATABASE_URL=postgresql+psycopg://…?sslmode=require` and `DATABASE_PRIMARY=neon`.
5. Run (WSL): `cd apps/api && set -a && source ../../.env && set +a && .venv/bin/alembic upgrade head && .venv/bin/alembic check`
6. Restart API + web (see [PHASE6_DEPLOYMENT_GUIDE.md](PHASE6_DEPLOYMENT_GUIDE.md)); confirm
   `/api/v1/system/health` shows PostgreSQL + pgvector ok and login works.
7. Decide data path: fresh Neon (empty) vs dump-restore of local `nexora`
   (restore script targets throwaway names by design — for a real cutover the owner
   runs `pg_restore` manually into the new empty Neon DB after backup verification).

## Rollback

Local PostgreSQL is never destroyed by this procedure: reverting `DATABASE_URL` +
`DATABASE_PRIMARY=local` returns to the current system. Keep the last local backup
until Neon has run clean for a few days.

## Report fields (per spec)

| Field | Value |
|---|---|
| Authentication status | `BLOCKED` — login page shown; owner sign-in required |
| Neon project status | Unknown (cannot inspect while signed out); none created by agent |
| Database status | Local PG 18.7 primary, healthy |
| PostgreSQL version (local) | 18.7 (Ubuntu 26.04), pgvector 0.8.1 |
| pgvector (Neon) | `NOT VERIFIED` (needs signed-in console) |
| Migration status | Local at `0006_phase6_platform`; Neon `NOT VERIFIED` |
| App connectivity (Neon) | `NOT VERIFIED` |
| Backup status | Scripts + drill evidence ready (see backup report) |
| Cost | $0 — free tier only; no upgrade path taken |

**Never paste the Neon connection string into chat or commits.** Enter it only in the server `.env`.
