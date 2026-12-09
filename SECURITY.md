# Security Policy

## Supported versions

The `main` branch is the only supported line while NEXORA is pre-1.0.

## Reporting a vulnerability

Please use GitHub's **private security advisory** flow:

1. Open the repository on GitHub.
2. Go to **Security → Advisories → New draft security advisory**.
3. Describe the issue, affected commit, reproduction, and impact.

Do not open a public issue, and do not include real secrets, session cookies,
or personal data in the report. You will get an acknowledgement as soon as
possible; timelines depend on severity and maintainer availability.

## Secret handling

- Secrets live only in a gitignored `.env` (local) or encrypted database rows.
- Never paste secrets into chat, issues, pull requests, logs, or documentation.
- The application stores provider/integration credentials encrypted with
  `NEXORA_MASTER_KEY`. Losing that key makes stored secrets unrecoverable.
- The browser never receives provider keys. The frontend only sees masked
  configuration state.
- Rotate any credential that was ever shared outside the server-side secret
  store. For this deployment the owner should rotate the Telegram bot token,
  Neon password, Groq key, and OpenRouter key after setup if they were exposed
  during provisioning.

## Security model (summary)

- Single-owner authentication with Argon2id password hashing, server-side
  sessions, CSRF protection, and secure `__Host-` cookies in production.
- Capability-based tool permissions (L0–L5), explicit approvals, re-auth for
  high-risk actions, single-use argument-bound proposals, expiry, and replay
  protection.
- Computer control is confined to allowlisted directories/commands; the
  browser provider blocks private/intranet/metadata addresses and untrusted
  page instructions.
- Free-only AI gate: paid/unknown/unverified models are refused; no automatic
  paid fallback; `AI_MAX_PAID_SPEND_USD=0`.
- Telegram webhook fails closed: it requires the exact
  `X-Telegram-Bot-Api-Secret-Token` header and refuses unlinked accounts.
- Readiness/health endpoints expose status only, never secrets.

## Deployment hardening

- `NEXORA_ENV=production`, `SESSION_COOKIE_SECURE=true`, and TLS are required.
- Vercel serverless uses `DB_POOL_MODE=null`; Neon pooling handles connections.
- The scheduler is disabled on serverless (`NEXORA_ENABLE_SCHEDULER=false`).
- Computer control is disabled in the cloud (`NEXORA_COMPUTER_CONTROL_ENABLED=false`).
- Deployment protection is disabled only because the app is intentionally
  public; preview URLs should be treated as public too.

## Known limitations at the time of writing

- `nexora.oxytumzone.com` DNS was still pending, so the Telegram webhook was
  not registered and the custom domain was not live-verified.
- Some credentials were provisioned through chat during setup; rotation is
  recommended and tracked in `PRODUCTION_READINESS_REPORT.md`.
- The free hosted models are third-party services with rate limits and changing
  model IDs; they are re-verified before being enabled.
