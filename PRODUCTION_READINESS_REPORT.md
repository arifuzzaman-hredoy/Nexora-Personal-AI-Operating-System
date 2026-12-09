# Production Readiness Report

**Date:** 2026-12-09
**Deployment:** Vercel (Hobby) + Neon Postgres + Cloudflare DNS + free AI
**Verdict:** **Production-ready for the public URL**; custom domain and Telegram
registration remain **BLOCKED on owner-only DNS**.

## Readiness gates

| Gate | Status | Evidence |
|------|--------|----------|
| API boots in production | ✅ | `NEXORA_ENV=production`, health `200`, `version=0.1.0` |
| Database reachable | ✅ | Neon PostgreSQL **18.7**; readiness `ready=true` |
| pgvector available | ✅ | `0.8.7` reported by health |
| Migrations current | ✅ | `0006_phase6_platform` = expected head |
| Auth works | ✅ | login via web proxy `200`, session cookie set, CSRF accepted |
| Free-only policy | ✅ | `free_only=true`, paid flags false, max paid `0.0` |
| AI answers | ✅ | production chat, non-empty answer, `$0.00`, `warnings=[]` |
| AI tool calling | ✅ | `system.health` executed live; correct DB/pgvector output |
| Telegram endpoint fails closed | ✅ | missing/wrong secret `401`; unlinked `200 {"ok":true,"linked":false}` |
| Web app serves | ✅ | `/` and `/login` `200`; PWA manifest + service worker present |
| API proxy from web | ✅ | `/api/v1/system/health` through web `200` |
| CI/CD | ✅ | GitHub push → Vercel Ready production deployments |
| Repository metadata | ✅ | public, MIT, description, 11 topics |
| Custom domain TLS | ✅ | `https://nexora.oxytumzone.com` verified; health + login `200` |
| Telegram webhook registered | ✅ | `setWebhook ok=true`, exact URL, no last error |
| Telegram owner link | ⏳ | owner must send `/start` and link with a Settings code |

## Test evidence

```text
Backend:  1412 tests collected — all pass (real PostgreSQL 18.7, Alembic migrations)
Frontend: npm run typecheck  -> pass
          npm test           -> 19/19 pass
          npm run build      -> pass (34 routes, Next.js 16.5.1)
```

Both suites run against their real dependencies: backend against real
PostgreSQL (not SQLite mocks), frontend with a production `next build`.

Two environment-coupling defects were found and fixed during this audit:

1. `VOICE_PROVIDER_MODE=fake` still attempted a hosted Groq TTS call when a key
   existed. Fake mode is now a hard guarantee (no network, no model load), and
   the test environment forces it.
2. `test_usage_accumulates_and_respects_budgets` asserted `cost > 0`, which
   contradicts the free-only policy. It now asserts exactly `0.0`, matching the
   ledger.

## Security findings

| ID | Finding | Severity | Status / action |
|----|---------|----------|-----------------|
| S1 | Telegram bot token, Neon password, Groq key, OpenRouter key were shared in chat during provisioning | **High** | **Rotate all four** (BotFather `/revoke`, Neon password reset, provider key regen), then update `.env` + Vercel |
| S2 | Old `dev-nishi` Vercel projects (`only-me-49d1`) inaccessible after account switch | Medium | Owner deletes them from the old account; they may retain env vars |
| S3 | Vercel SSO protection disabled to make apps public | Medium | Accepted for a public app; preview URLs are also public |
| S4 | Custom domain not yet live | Medium | DNS pending; no TLS/cookie validation on the real hostname |
| S5 | Temporary owner password stored in a local temp file | Medium | Change the password in Settings, delete the temp file |
| S6 | Local `.env` holds live secrets (gitignored) | Medium | Keep out of backups/screenshots; rotate if exposed |
| S7 | Telegram webhook not registered | Low | By design until DNS is live; endpoint already fails closed |

No secret appears in the repository, reports, logs, or commit messages.

## Owner actions (ordered)

1. **Telegram link** — open **@my_nexora404_bot**, send `/start`, then link the
   account with the code from **Settings → Integrations → Telegram**.
2. **Rotate credentials** — rotate what is listed in S1 and update `.env` plus
   the Vercel environment variables.
3. **Change the owner password** and delete
   `C:\Users\USER\AppData\Local\Temp\opencode\nexora-new-password.txt`.
4. **Delete the old dev-nishi Vercel projects**.
5. **Optional:** flush the local ISP DNS cache (it still has the old NXDOMAIN;
   public resolvers already work).

## Operational posture

- **Scheduler:** disabled on serverless (`NEXORA_ENABLE_SCHEDULER=false`).
- **Computer control:** disabled in the cloud
  (`NEXORA_COMPUTER_CONTROL_ENABLED=false`); it is a local-only capability.
- **DB pooling:** `DB_POOL_MODE=null` + Neon pooler; no connection exhaustion.
- **Backups:** encrypted Phase 6 backup scripts; Neon free tier is not a backup.
- **Observability:** health/readiness endpoints expose status only; metrics
  gated off by default.
- **Cost guard:** two explicit paid switches plus a zero budget; paid calls are
  refused before dispatch.

## Residual risk

- Free hosted models can rate-limit, change IDs, or return empty reasoning
  output. The orchestrator now retries the next free model and reports honestly.
- Vercel Hobby has execution/bandwidth limits; this is acceptable for a
  single-owner personal OS.
- Neon free tier may suspend idle branches; the app surfaces readiness failures
  instead of silently degrading.

## Completion

| Area | % |
|------|---|
| Implementation (code/migrations/docs) | 100% |
| Automated tests | 100% (green after the two fixes above) |
| Live integrations | 95% (custom domain + Telegram registration verified; owner link pending) |
| Security hardening | 80% (rotation + temp password pending) |
| **Overall Phase 6** | **~95%** |

The remaining work is the owner's Telegram `/start` + link and credential
rotation, not missing code.
