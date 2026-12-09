# Vercel Deployment Report

**Date:** 2026-12-09
**Account:** `arifuzzaman-hredoy` (team `arifuzzaman-hredoys-projects`)
**Plan:** Hobby (free) — no paid Vercel feature enabled.
**Repository:** `https://github.com/arifuzzaman-hredoy/Nexora-Personal-AI-Operating-System`

## Projects

| Project | Root directory | Framework | Production URL |
|---------|----------------|-----------|----------------|
| `nexora-api` | `apps/api` | FastAPI (Python) | `https://nexora-api-mu.vercel.app` |
| `nexora-web` | `apps/web` | Next.js 16 | `https://nexora-web-psi-ten.vercel.app` |

Two projects share one repository because a Python function and a Next.js app
need different runtime presets. Both are connected to the GitHub repo, so every
push to `main` creates a production deployment.

## Configuration

### API (`apps/api`)

- `vercel.json` routes all traffic to the FastAPI entrypoint.
- `.python-version` pins the Python runtime.
- `requirements.txt` lists runtime dependencies (installed by the FastAPI
  preset). `python-multipart` was missing at first and caused a 500 on form
  endpoints; it is now pinned and the 500 is fixed.
- Environment: Neon DSN, `DATABASE_PRIMARY=neon`, `DB_POOL_MODE=null`
  (serverless `NullPool`), free-only AI flags, provider keys, Telegram secret,
  `NEXORA_ENV=production`, `SESSION_COOKIE_SECURE=true`,
  `NEXORA_ENABLE_SCHEDULER=false`, `NEXORA_COMPUTER_CONTROL_ENABLED=false`.
- Values were set for **Preview and Production** through the Vercel CLI without
  printing them.

### Web (`apps/web`)

- Root `apps/web`; Next.js build from `npm run build`.
- `next.config.ts` rewrites `/api/*` to `API_INTERNAL_URL`, so the browser only
  talks to the web origin and the session cookie stays first-party.
- `API_INTERNAL_URL=https://nexora-api-mu.vercel.app` for Preview and
  Production.

## Live verification

```text
GET https://nexora-api-mu.vercel.app/api/v1/system/health
→ 200 {"status":"ok", "database":"PostgreSQL 18.7", "pgvector":"0.8.7"}

GET https://nexora-api-mu.vercel.app/api/v1/system/readiness
→ 200 ready=true, database_primary=neon, migration=0006_phase6_platform

GET https://nexora-web-psi-ten.vercel.app/            → 200
GET https://nexora-web-psi-ten.vercel.app/login       → 200
GET https://nexora-web-psi-ten.vercel.app/api/v1/system/health → 200 (rewrite works)

POST /api/v1/auth/login (through the web proxy)       → 200 owner@nexora.app
POST /api/v1/chat/stream (through the web proxy)      → 200, free model, $0.00
```

## CI/CD

- GitHub `main` is connected to both projects.
- Push `44a05ac` → Ready production deployment of the web project.
- Push of the API fix (`35fb879`/`dc6cf89`) → Ready production deployment of the
  API; health returned `200` afterwards.
- Push `ca8f935` (synthesis fallback) → new API deployment, re-verified live.
- No deploy job exists in GitHub Actions by design; Vercel's Git integration is
  the deployment path. CI (`.github/workflows/ci.yml`) still runs lint, type,
  test, and security gates on every push.

## Access protection

Deployment protection (Vercel SSO) was **disabled** on both new projects so the
apps are publicly reachable. This is intentional for a public deployment;
preview URLs should be treated as public too.

## Domain

- `nexora.oxytumzone.com` is **live**: Cloudflare `CNAME nexora →
  cname.vercel-dns.com` (DNS-only) plus the `_vercel` TXT ownership record.
- Added to `nexora-web` through the Vercel API; the project domain reports
  `verified: true`.
- Verified over HTTPS against the Vercel edge:

  ```text
  GET https://nexora.oxytumzone.com/            → 307 (to /login)
  GET https://nexora.oxytumzone.com/login       → 200
  GET https://nexora.oxytumzone.com/api/v1/system/health → 200
  ```

- `ALLOWED_ORIGINS` on the API project was updated to
  `https://nexora.oxytumzone.com,https://nexora-web-psi-ten.vercel.app`
  for production and preview.
- The registration chain is: DNS record → `_vercel` TXT verification → domain
  attached to `nexora-web` → TLS issued → Telegram webhook registered. All steps
  are complete.

> The development machine's ISP resolver cached the previous NXDOMAIN; public
> resolvers (1.1.1.1/8.8.8.8) and Telegram resolve the host correctly.

## Known issues

| Issue | Impact | Status |
|-------|--------|--------|
| CLI deploy from `apps/web` resolves the root dir twice (`apps/web/apps/web`) | CLI-only; Git deploys are fine | Workaround: push to Git |
| Old `dev-nishi` projects (`only-me-49d1`) inaccessible after account switch | Residual deployments/env vars under the old account | Owner deletes them |

## Rollback

- Vercel keeps immutable deployments. Roll back by promoting a previous
  deployment in the dashboard, or `vercel rollback <deployment-url>`.
- The API and web are independent, so a bad web build can be rolled back
  without affecting the API and vice versa.
- Database migrations are forward-only; restore uses the Phase 6 encrypted
  backup/restore scripts, not a Vercel rollback.

## Cost

Hobby plan, free Neon, free Cloudflare: **$0.00**. No paid Vercel feature,
domain purchase, or add-on was used.
