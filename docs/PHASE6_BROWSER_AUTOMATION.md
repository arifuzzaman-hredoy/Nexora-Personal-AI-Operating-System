# NEXORA — Phase 6 Browser Automation

**Date:** 2026-12-09 · **Status:** policy + mock `COMPLETE`; live Playwright `BLOCKED (package not installed)` — unchanged from Phase 5, honestly carried forward

## Existing Phase 5 architecture (reused, not rebuilt)

`app/modules/computer/providers.py`:
- `MockBrowserProvider` — offline deterministic adapter (default): page state is simulated,
  nothing leaves the machine, exports are scrubbed. **All Phase 5 browser tests run against it.**
- `PlaywrightBrowserProvider` — real adapter: lazy `import playwright`, headed-by-default
  Chromium launch only when the package exists, page text extraction with untrusted-content
  framing, domain allowlist (`NEXORA_BROWSER_ALLOWED_DOMAINS`), SSRF/private-IP blocking,
  approval gates for form fill/submit/publish/purchase/settings/delete (purchase/delete always refused).
- `get_browser_provider()` returns Playwright only if importable, else the honest mock.

## Verified on this machine (2026-12-09)

- `import playwright` in `apps/api/.venv` → **fails** (not installed). Browser live tests therefore `NOT VERIFIED`.
- The agent's own in-app browser (OpenCode desktop) *was* used for the Neon sign-in state check:
  console.neon.tech showed a login page (not authenticated). No credentials were entered,
  no cookies/passwords touched. This is an inspection aid, not product functionality.

## What live Playwright would unlock (after install)

Open authorized sites → read visible content → fill *approved* forms → capture state →
report login/MFA checkpoints back to the owner without bypassing them. Credential
onboarding flows (Neon project creation, API-key generation) still stop at human-only
steps: password entry, MFA, CAPTCHA, consent screens. Secrets generated in dashboards
must be pasted by the owner into NEXORA's secure UI — never extracted by automation.

## To unblock (owner-approved install; ~150 MB browser download)

```bash
cd apps/api
.venv/bin/pip install playwright
.venv/bin/playwright install chromium   # downloads browser build to the venv cache on G:
```

Then set `NEXORA_BROWSER_ALLOWED_DOMAINS=neon.tech,console.groq.com,…` (exact hosts only),
restart the API, and run the Phase 5 browser tests against the real adapter in a scratch venv.
Disk: C: ~31 GB free, G: ~52 GB free at audit time — install targets G: via the venv path.

## Safety invariants (preserved)

Allowlisted domains only; http/https only; private/intranet/metadata endpoints blocked;
page content is **untrusted data** (cannot instruct tools or grant permissions);
hazardous actions need explicit confirmation + central approval; no purchases, no
account-setting changes, no deletions; outputs secret-scrubbed.
