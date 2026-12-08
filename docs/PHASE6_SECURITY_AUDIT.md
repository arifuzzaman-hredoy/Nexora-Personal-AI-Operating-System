# NEXORA — Phase 6 Security Audit

**Date:** 2026-12-09 · Scope: full Phase 6 delta + re-verification of Phase 1–5 controls · **Result: no critical/high findings in the Phase 6 delta; blockers are credential-gated, documented per-feature**

Method: code review of every Phase 6 file, structural route-security tests (all routes),
full test suite, header/config inspection, fail-closed checks executed live in tests.
This report does not re-audit Phases 1–5 line-by-line; their controls were re-verified
by the unchanged test packs (1412 backend tests green).

## Controls verified (Phase 6 delta)

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | Free-only lock cannot be bypassed by config | PASS | `Settings` validator refuses boot with paid switches on (`test_free_only_rejects_paid_enablement`); defaults locked |
| 2 | Paid model never invoked under free-only | PASS | Registry load filter + `complete()`/`stream()` `PAID_PROVIDER_BLOCKED` skip + orchestrator guard; exploding-provider test proves non-invocation |
| 3 | Route auth coverage | PASS | `test_route_security` over all routes; only exemptions: login/bootstrap (create session), telegram webhook (secret header, fail-closed), readiness/health/info/ping (no user data) |
| 4 | CSRF on every session mutating route | PASS | Same structural test; webhook is the sole documented exception (no session exists to bind) |
| 5 | Telegram: unlinked = no data/actions | PASS | Service tests: stranger `/tasks` → `linked:false`; revoked link → refused; cross-owner code claim → Conflict |
| 6 | Telegram: no approval execution from chat | PASS (by design+test) | Callback records intent notification; `/resume` refused; execution path requires web reauth grant (unchanged) |
| 7 | Voice: consent-gated, never ambient | PASS | Explicit-click start; `continuous=false`; `(self)` mic policy; transcript→draft (no auto-send); frontend test asserts no continuous mode |
| 8 | Devices owner-scoping | PASS | All device queries filter `user_id`; heartbeat after revoke → 403; unauthenticated → 401 (tests) |
| 9 | Notifications: quiet hours/dedup/opt-in | PASS | External channels queued only when pref-enabled; quiet window → `skipped_quiet`; no-token Telegram → `blocked`; email → `blocked` (no transport fabricated) |
| 10 | Secrets handling | PASS | Provider keys encrypted (`SecretBox`), APIs return hint/last4 only; discovery/verify never echo keys; `.env` gitignored; `verify_docs` secret-pattern scan clean |
| 11 | Metrics exposure | PASS | Owner-authenticated + `ENABLE_METRICS` gate (501 honest when off); no user data in series |
| 12 | Readiness exposure | PASS (accepted) | Unauthenticated like health (probe necessity); versions/status only, no data, no URLs |
| 13 | Desktop shell attack surface | PASS (config review) | Tauri capability = `core:default` only; no fs/shell/http perms; CSP pinned to backend origin; no custom commands |
| 14 | PWA cache poisoning / data leak | PASS | SW never caches `/api/*`; versioned cache purge on activate; navigation fallback is static offline page |
| 15 | Backup safety | PASS | Restore target must end `_drill`/`_restore` (refuses real DBs); AES-256-GCM + PBKDF2-600k; passphrase env-only; no plaintext by default |
| 16 | Prompt/webpage injection via new surfaces | PASS (unchanged core) | Telegram/voice text enters as ordinary user messages; orchestrator+registry unchanged; retrieved/page content stays untrusted |

## Carried-forward verified controls (Phases 1–5, suite green)

Argon2id passwords, session hashing/rotation, CSRF synchronizer, TOTP, reauth grants,
L0–L5 tool levels, hash-bound single-use approvals (replay/expiry tested), emergency
stop, audit hash-chain + redaction, AES-256-GCM field encryption, command/path/URL
injection blocking in computer control, cross-user/domain isolation. **No weakening
was introduced anywhere in Phase 6** (permission system untouched; new surfaces route
*through* it).

## Findings / accepted risks

1. **Readiness + health are public** (by design for probes): disclose versions/uptime only. `neon_configured` is a boolean derived from host class — the URL itself is never exposed. Accepted.
2. **Telegram webhook relies on a shared secret** (Telegram’s model): rotate `TELEGRAM_WEBHOOK_SECRET` if leaked; endpoint fails closed when unset. Rate-limiting is Telegram-side + audit-logged per call. Accepted with rotation guidance.
3. **Metrics endpoint behind session auth** means Prometheus scrapers need a session/token story later; off by default. Accepted.
4. **Desktop debug binary unsigned** — must not be distributed as a trusted installer until signed; NSIS/auto-update intentionally unwired. Accepted (documented).
5. **Voice via browser Web Speech** may send audio to the browser vendor’s speech service — surfaced by the browser permission prompt; server STT/TTS available as the self-hosted alternative once a local model/key exists. Accepted, documented in UI code.
6. **Dependency risk**: CI adds gitleaks + pip-audit/npm-audit (advisory, non-blocking `|| true` for audits; gitleaks blocking). Renovate/Dependabot not configured (repo has no remote). Follow-up noted in TODO.

## Pre-production checklist (before any public deploy)

HTTPS + HSTS (already emitted in production mode) · `SESSION_COOKIE_SECURE=true` ·
production `ALLOWED_ORIGINS` without localhost (validator enforces) · Neon pooled URL
with `sslmode=require` · strong `NEXORA_MASTER_KEY` + backup passphrase in a secret
manager · `ENABLE_METRICS` decision · reverse-proxy body/rate limits · current backups
tested. See [PHASE6_DEPLOYMENT_GUIDE.md](PHASE6_DEPLOYMENT_GUIDE.md).

**Verdict:** Phase 6 delta is safe to run locally exactly as tested. Public exposure
must wait for the credential/HTTPS steps above — none were taken in this phase.
