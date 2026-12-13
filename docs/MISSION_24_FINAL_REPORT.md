# MISSION 24 — INTEGRATIONS & EXTERNAL SURFACES

**Status:** PARTIAL (Telegram/agent path complete; live OAuth providers blocked)
**Date:** 2026-12-10
**No commit, push or deploy.**

---

## 1. Objective

Verify the external integration surfaces (Telegram, GitHub, provider OAuth, local
agent pairing) and close integration-level correctness/security gaps without adding
paid services. No new provider was invented.

---

## 2. Integration matrix

| Integration | State | Evidence / limitation |
|---|---|---|
| Telegram bot | COMPLETE (code) / live phone test owner-required | Long-poll + webhook ingestion, update dedupe ledger, retention pruning, per-chat persistent conversation, per-chat isolation, natural-language approvals (typos/Bangla/Banglish) that map only to UUID task IDs; web-only proposals never execute from Telegram. |
| Windows Local Agent | COMPLETE (hardened) | Outbound-only pairing, hashed token, heartbeat, poll/claim, approvals, stale reclaim, exact-argv terminal. Pairing UI still absent. |
| GitHub | PARTIAL | Code path exists; live authorization/refresh requires owner credentials and a real OAuth app. |
| Other OAuth providers | MOCK / BLOCKED | Labelled mocks; no authorization-code exchange, PKCE verifier storage or refresh rotation. |
| Web push / email | NOT IMPLEMENTED | In-app notifications only. |
| Calendar/email/cloud storage | NOT IMPLEMENTED | No third-party write scopes were added. |

---

## 3. What was verified / changed

### Telegram

- One persistent conversation per Telegram chat; owner isolation on every read/write.
- Update dedupe (`telegram_processed_updates`) and ledger retention pruning are
  covered by tests (`test_telegram_ledger_retention_prunes_only_expired`).
- Approval handling accepts natural language but resolves to a real task UUID; a
  proposal that exists only in the web UI cannot be approved from Telegram.
- Live phone round-trip was **not** re-run in this mission (owner device required);
  the earlier Mission 17 harness (24 checks: 22 success + 2 expected refusals) remains
  the live evidence.

### Local agent pairing

- `POST /computer/agent/pair` returns a one-time `nxra_…` token; only a SHA-256 hash
  is stored.
- Revocation is enforced on every authenticated agent request.
- Task goes to the most recently seen paired device; no per-device targeting.
- `PairResponse.api_base` can be `null` when the Telegram webhook URL is unset; the
  config example hardcodes a value. Pairing is still API-only (no UI).

### Agent task correctness

- Idempotency is now enforced by a DB unique constraint (see Mission 22).
- Stale `executing` tasks are failed instead of blocking the queue.

---

## 4. Tests / evidence

- `test_computer_agent.py`: pairing, token hashing, revocation, authz, approval,
  reauth, cross-owner, browser risk levels.
- `test_phase6_platform.py`: Telegram ledger retention, voice fake path, auth.
- Integration docs: `TELEGRAM_LIVE_INTEGRATION_REPORT.md`,
  `MISSION_17_FINAL_REPORT.md`, `docs/INTEGRATION_MATRIX.md`.
- No live OAuth exchange, token refresh or third-party write was executed.

---

## 5. Limitations / owner actions

1. **Real OAuth** for non-GitHub providers is not implemented. Do not present those
   integrations as live.
2. OAuth `base_url`/callback handling still needs SSRF/allowlist hardening and PKCE
   verifier storage for any new provider.
3. Telegram live verification needs the owner's phone and bot token.
4. Add a pairing/device-selection UI and a reliable `api_base` (derive from the
   request or explicit config, not a Telegram-only setting).
5. Decide whether GitHub-only is sufficient; otherwise provide OAuth app credentials.
6. No push/email delivery for approvals; in-app only.

---

## 6. Files

- `apps/api/app/modules/integrations/telegram_service.py` (Mission 16.2/17 work,
  preserved)
- `apps/api/app/api/v1/computer_agent.py`
- `apps/local-agent/README.md`, `apps/local-agent/nexora_agent.py`
- `apps/api/tests/integration/test_computer_agent.py`
- `apps/api/tests/integration/test_phase6_platform.py`
