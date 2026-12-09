# Security Audit — Final Completion Mission

**Date:** 2026-12-09 · **Scope:** code + configuration inspection, dependency
scans in CI, targeted greps. Design record: `docs/SECURITY_ARCHITECTURE.md`.

## Verified controls

| Area | Control (verified in code) |
|---|---|
| Authentication | Argon2id passwords; SHA-256 session tokens at rest; login lockout; optional TOTP; reauth grants for sensitive actions |
| Session/CSRF | `__Host-` Secure cookies in production; CSRF synchronizer tokens on mutations; CORS allowlist (no localhost in prod — startup-enforced) |
| Authorization | Role/level checks (L0–L5 tool levels); owner-scoping (`user_id`) on memory/life/workflow/device queries; route-security test matrix (1,150 cases) |
| Approvals | Mutating tools become proposals — never executed from planning, Telegram, or scheduler without the approval+reauth flow; proposal hash/expiry/replay protections tested |
| Encryption | AES-256-GCM for tokens + sensitive memory; encrypted backups; secrets in `SecretStr` (never logged/repr'd) |
| Audit | Hash-chained append-only audit log for security-relevant actions |
| Webhook | Telegram shared-secret `hmac.compare_digest`, fail-closed 503/401, durable `update_id` dedup, unlinked refusal |
| AI safety | Free-only startup lock; retrieved memory marked untrusted; tool catalogue validation (unknown tools/args rejected); prompt-injection regression test (memory content cannot trigger mutations) |
| Errors/logs | Single error envelope (no internals leaked); request logs exclude bodies/query strings; DB instrumentation logs statement placeholders only, never parameters |
| Rate limiting | Per-route session rate limits (memory write/search, auth) |
| Uploads | Document upload size/type handling in the memory documents flow; storage as extracted chunks with owner scoping |

## Dependency scanning

GitHub Actions runs a security job on every push: gitleaks secret scanning,
`pip-audit` (Python), `npm audit --omit=dev --audit-level=high` (JS).
Latest verified run on the release commit: **success**.

## Findings

- **Critical/High:** none found in this audit.
- **Medium (accepted, owner-deferred):** credentials shared in chat during
  original provisioning remain unrotated (see rotation checklist in
  `docs/OWNER_ACTIONS.md`). Rotation is deliberately not automated.
- **Low:** metrics endpoint, when enabled, exposes aggregate counters to the
  authenticated owner only — safe, but kept disabled until the owner approves
  the configuration change. Empty `apps/local-agent/` placeholder could
  confuse future contributors (documented in the master report).

## Credential rotation checklist (owner-executed, never paste secrets in chat)

1. Telegram: BotFather `/revoke` → new token → update `.env` + Vercel env →
   re-run `scripts/telegram_webhook.py register --confirm`.
2. Neon: reset role password in Neon console → update `NEON_DATABASE_URL`
   locally + Vercel → verify `/api/v1/system/readiness`.
3. Groq/OpenRouter (and any other provider keys shared during provisioning):
   regenerate in each console → update `.env` + Vercel env (or Settings →
   AI Models encrypted keys) → re-verify affected models (`/verify`).
4. Cloudflare API token: roll in Cloudflare dashboard → update local `.env`
   only (not needed by the deployed app).
5. Owner password: change in Settings → Security; delete the temp password
   file on the dev machine afterwards.
6. Confirm: login, one free chat ($0.00), Telegram webhookInfo `pending=0`.
