# MISSION 26 — OAUTH & ACCOUNT INTEGRATIONS REPORT (PHASE 7)

**Status:** PARTIAL — framework, token encryption and revocation verified; no provider has completed a live OAuth round-trip
**Date:** 2026-12-10
**Cost:** $0.00

---

## 1. Registered providers

From `apps/api/app/modules/integrations/providers/adapters.py`, all built on a
read-only mock base. Descriptors mark several `oauth2_pkce` strategies, but the
adapters themselves are not live provider adapters.

- **Google Calendar** (read scope `calendar.readonly`, no write scope)
- **Gmail** (read-only scope)
- **Google Drive** (read scope; uploads/modifications would require approval)
- **GitHub** (read-only; no remote writes)
- **LinkedIn** (read-only mock)
- **Cloudflare** (read-only mock)
- **AWS** (read-only mock)
- **Vercel** (read-only mock)
- **Telegram** (owner-linked; separate webhook flow)
- Other providers are labelled mocks

## 2. Control-by-control review

| Requirement | Status | Evidence / gap |
|---|---|---|
| OAuth flow | **PARTIAL (scaffolding)** | `POST /integrations/{provider}/oauth/start` → `oauth_authorization_url`. Without a client id it returns `status=pending_credentials`. With a client id it returns `status=ready` + an authorization URL containing `client_id`, `redirect_uri`, `response_type=code`, `scope`, `state`. It is not a completed grant. |
| Callback validation | **NOT IMPLEMENTED** | No OAuth `callback` route exists. No `code` exchange, no `state` replay check, no `iss`/`aud`/nonce check. |
| State validation | **NOT IMPLEMENTED** | `state` is caller-supplied; nothing stores or verifies it server-side. CSRF `state` therefore is not verified. |
| CSRF protection | COMPLETE (on the `oauth/start` route) | `CsrfProtected`. But no callback exists to protect; OAuth `state` verification would still be required. |
| PKCE | **NOT IMPLEMENTED** | `oauth2_pkce` descriptors exist but no `code_verifier` is generated or stored, and no `code_challenge`/`code_challenge_method` is added to the authorization URL. No `S256` verifier is sent at exchange. |
| Token encryption | COMPLETE | `token_enc` / `refresh_token_enc` are `AES-256-GCM` `SecretBox` ciphertexts with provider-bound associated data; API outputs expose only `has_refresh_token`, never secrets. |
| Token expiry | COMPLETE (fields) / no refresh | `token_expires_at` column exists; nothing is currently refreshing an expired token. |
| Refresh handling | **NOT IMPLEMENTED** | No grant-type=`refresh_token` exchange, no refresh-token rotation, no re-authorization on `invalid_grant`. |
| Revocation | COMPLETE (local) / partial (remote) | `disconnect_connection` calls provider `revoke` when `revoke=true`, then wipes encrypted token material locally, audited. Remote revocation depends on the provider adapter, which is a mock. |
| Permission scopes | COMPLETE (declared) | Connection scope lists validated against descriptor `available_scopes`; `read_scopes` vs `write_scopes` separated; requested scope list defaults to read scope; never escalates silently. |
| Error handling | PARTIAL | `RateLimitError`, `last_error`, `last_health_status`, health checks, sync errors recorded. No live provider error mapping. |
| Owner consent / isolation | COMPLETE | OAuth start is authenticated + CSRF; connections are owner-scoped; `mock` connections require explicit `mock=true`. |

## 3. Nothing external was changed

No paid account was created. No existing secret was read out or changed. No
additional scope was requested. No e-mail was sent. No calendar event was created.
No external account data was modified. No connection was authorized without owner
consent. No provider-specific infrastructure was added.

## 4. What is needed for a live round-trip (owner-side)

For Google (Calendar/Gmail/Drive):
1. A Google Cloud project with an OAuth client (free), redirect URI pointing at
   a **new** `https://<api-host>/integrations/<provider>/oauth/callback` route.
2. Client id + client secret in encrypted server-side configuration.
3. Required scopes chosen minimally (read-only first).

For GitHub:
1. A GitHub OAuth app (free), callback URL registered.
2. Client id + secret in encrypted server-side configuration.
3. Minimal read scopes.

Implementation work still required before any live use: server-side `state`
storage + constant-time comparison, PKCE verifier storage + `S256` challenge,
token exchange (with timeout + SSRF-safe base URLs), `token_expires_at`
population, refresh + rotation, provider-specific `revoke`, `account_email`
population, error mapping, and callback session binding.

## 5. Tests

- Backend `pytest -k "integration or oauth or github"`: **passed, 0 failed**.
- Existing coverage: connection CRUD, token encryption, no secrets in output,
  scope validation, mock labeling, disconnect/revoke, disconnect preserves scope,
  Telegram webhook, GitHub read-only checks.
- No live OAuth test was or can be run without owner credentials.

## 6. Security findings (no changes made to production secrets)

1. No `CLIENT_ID`/`CLIENT_SECRET` for Google/GitHub/LinkedIn is configured.
2. No OAuth callback endpoint exists; nothing is accidentally exposed.
3. SSRF hardening for provider `base_url` remains partial.
4. Any previously exposed credential must still be rotated by the owner (see the
   security audit); nothing was checked against or modified on any provider.
