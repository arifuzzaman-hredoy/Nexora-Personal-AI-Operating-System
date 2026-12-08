# NEXORA — Phase 6 Integration Status

**Date:** 2026-12-09 · Framework: `app/modules/integrations` (encrypted tokens, scopes, health/sync/revoke, audit)

Rule carried from Phase 4: **no live claim without a successful live test.** Every row
below separates implementation from live verification. Credentials are entered only on
authenticated Settings/Integrations pages (encrypted at rest, never returned, never chat).

| Provider | Capability | Implementation | Live verification |
|---|---|---|---|
| Google (auth foundation) | OAuth2+PKCE scaffolding, read scopes first | `MOCKED` | `BLOCKED` — no Google OAuth client |
| Gmail | `gmail.readonly` read; send approval-gated (not implemented as write) | `MOCKED` | `BLOCKED` — `pending_credentials` |
| Google Calendar | `calendar.readonly`; create = approval (boundary documented, no write) | `MOCKED` | `BLOCKED` |
| Google Drive | `drive.readonly`/`drive.file` read; writes approval-gated | `MOCKED` | `BLOCKED` |
| GitHub | Real read-only `list_repositories` when token stored; issue-create = approval | `PARTIALLY COMPLETE` (real read path built) | `NOT VERIFIED` — no token stored |
| LinkedIn | profile/email read scopes; publish/message approval-gated | `MOCKED` | `BLOCKED` |
| Cloudflare | `zone:read`/`dns:read` inspection; **no DNS edits** | `MOCKED` | `BLOCKED` |
| AWS | Read-only inspection scopes; **no mutations, no paid resources** | `MOCKED` | `BLOCKED` |
| Vercel | projects/deployments/logs read; deploy approval-gated (no deploy) | `MOCKED` | `BLOCKED` |
| Telegram | Phase 6 runtime: secret webhook, owner linking, /status /tasks /pause /chat, approval-intent callbacks | `PARTIALLY COMPLETE` (built + tested) | `BLOCKED` — no bot token / public HTTPS webhook |
| Neon | PostgreSQL primary (planned) | Config-ready | `BLOCKED` — owner sign-in ([PHASE6_NEON_DATABASE_SETUP.md](PHASE6_NEON_DATABASE_SETUP.md)) |
| AI providers (7 new) | Free-tier/local adapters + registry | Built + mock/unit tested | `NOT VERIFIED` — no keys ([PHASE6_FREE_AI_MODEL_ECOSYSTEM.md](PHASE6_FREE_AI_MODEL_ECOSYSTEM.md)) |
| Playwright browser | Phase 5 adapter exists | `MOCKED` fallback active | `BLOCKED` — package not installed ([PHASE6_BROWSER_AUTOMATION.md](PHASE6_BROWSER_AUTOMATION.md)) |

## Per-provider onboarding (exact owner actions)

For each: open the official console → create credentials with **minimum read-only scopes** →
store via NEXORA Integrations/Settings UI → run Health check → (GitHub) verify repo listing.

- **Google (Calendar/Gmail/Drive):** Google Cloud Console → create OAuth client (Web) →
  enable Calendar/Gmail/Drive APIs → add redirect URI from the deployed origin.
- **GitHub:** Settings → Developer settings → Fine-grained token, `repo:read` (+`read:org`) on your repos only. Never request write scopes initially.
- **LinkedIn:** Developer portal app with `openid profile email`; publishing needs separate approval design — not enabled.
- **Cloudflare:** My Profile → API Tokens → token with Zone:Read + DNS:Read on your zones only.
- **AWS:** IAM user/role with read-only managed policies (EC2/S3/Lambda/CloudWatch describes), region set; never root keys.
- **Vercel:** Account Settings → Tokens (project-scoped where possible).
- **Telegram:** @BotFather `/newbot` → token → server `.env` (`TELEGRAM_BOT_TOKEN`,
  `TELEGRAM_WEBHOOK_SECRET`) → `setWebhook` to `https://<origin>/api/v1/integrations/telegram/webhook`
  with that secret → mint a linking code in Integrations → send `/link <code>` to the bot.

## Safety invariants (unchanged + tested)

Read-only first; writes require the central approval flow (hash-bound, single-use,
reauth) — Telegram can record *intent* only. Rate-limit `Retry-After` honoured with
bounded retries. Tokens AES-256-GCM encrypted; APIs return `configured`/hint only.
No external sends, pushes, DNS edits, deploys, or paid resources were performed in Phase 6.
