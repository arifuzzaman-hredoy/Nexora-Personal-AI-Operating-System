# NEXORA — Phase 6 Deployment Guide

**Date:** 2026-12-09 · **Status:** local deployment `COMPLETE` (verified); public/cloud deployment `NOT IMPLEMENTED` (no host chosen, nothing deployed, $0 spent)

## What runs today (verified locally)

| Piece | How | Endpoint |
|---|---|---|
| API | WSL venv: `uvicorn app.main:app --port 8000` | `http://127.0.0.1:8000/api/v1/system/health` |
| Web (prod) | Windows: `npm run build && npm run start` (proxies `/api/*` → `API_INTERNAL_URL`, default `http://127.0.0.1:8000`) | `http://localhost:3000/login` |
| Database | WSL native PostgreSQL 18.7 + pgvector 0.8.1, DBs `nexora`/`nexora_test` | readiness/migrations via Alembic `0006` |

Start order: PostgreSQL → `alembic upgrade head` → API → web. Verify:
`/system/health` ok · `/system/readiness` ready=true · login → `/dashboard` loads.
(Restart mechanics + login smoke evidence: [PHASE6_VERIFICATION_REPORT.md](PHASE6_VERIFICATION_REPORT.md).)

## CI/CD (`.github/workflows/ci.yml`)

On push/PR to `main` (activates when the owner adds a remote — none exists yet):
backend job (pgvector service DB → ruff → mypy → `alembic upgrade head` + `check` →
pytest → OpenAPI drift → docs), frontend job (`npm ci` → typecheck → test → build),
security job (gitleaks blocking; pip-audit/npm-audit advisory). **There is deliberately
no deploy job.** The workflow has not run on GitHub (`NOT VERIFIED` remotely; every
step mirrors the locally-verified commands).

## Production deployment (owner-approved, when ready)

Target shape (existing Compose topology in `docker-compose.yml` is the template):

1. **Database:** Neon free tier (pooled string + `sslmode=require`,
   `DATABASE_PRIMARY=neon`) — or a VPS Postgres 18 + pgvector. Take an encrypted
   backup first ([PHASE6_BACKUP_RECOVERY.md](PHASE6_BACKUP_RECOVERY.md)).
2. **API + web containers** behind a reverse proxy (Caddy/nginx) terminating TLS:
   - `NEXORA_ENV=production`, `SESSION_COOKIE_SECURE=true`, `ALLOWED_ORIGINS=https://<your-origin>` (localhost rejected by validator), fresh `NEXORA_MASTER_KEY`, `AI_FREE_ONLY=true` (keep), `ENABLE_METRICS` per preference.
   - Proxy: body-size cap (voice uploads ≤10 MB; docs ≤20 MB), `/api/*` → API, everything else → web; forward `X-Request-ID`; rate-limit login at the edge as a second layer.
3. **Migrate:** `alembic upgrade head` as a one-off release step (never auto-deploy on merge).
4. **Verify:** `/system/readiness` ready, login, chat (fake warning expected until a free key is verified), memory search, one approval round-trip.
5. **Rollback:** previous image tag + previous `DATABASE_URL` (local/Nenon direct string); migrations in Phase 6 are additive (0006 downgrade included), so app rollback without DB rollback is safe within the phase.

Docker note: `docker compose config` validates; images were **not built/run** here
(Docker daemon stopped + disk constraints recorded since Phase 1 — unchanged).

## Environment separation

`development` (local, fake provider allowed, docs on) vs `test` (conftest rewrites DB
to `*_test`) vs `production` (secure cookies mandatory, docs/OpenAPI hidden, JSON logs,
HSTS). Secrets live only in the server `.env` / secret manager — never in git, chat, or CI logs (CI uses a throwaway master key + throwaway DB).

## Cost

Local path: $0. Production path above: Neon free tier + any VPS the owner chooses
(not purchased here). No domains bought, no subscriptions upgraded, nothing deployed publicly.
