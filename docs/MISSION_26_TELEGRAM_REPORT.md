# MISSION 26 — TELEGRAM REPORT (PHASE 3)

**Status:** PARTIAL — server-side controls verified; real-device matrix BLOCKED (owner phone unavailable)
**Date:** 2026-12-10
**Cost:** $0.00

---

## 1. Code audit

| Requirement | Status | Evidence |
|---|---|---|
| Webhook authentication | COMPLETE | `X-Telegram-Bot-Api-Secret-Token` compared with `hmac.compare_digest`; 401 on mismatch; 503 (fail closed) when `TELEGRAM_WEBHOOK_SECRET` is unset. Both webhook paths share one implementation. |
| Owner identity verification | COMPLETE | Messages are attributed through the owner's linked Telegram account (`telegram_links`), not by trusting the sender id; linking requires a one-time owner code minted from an authenticated web session. |
| Per-chat conversation isolation | COMPLETE | One persistent conversation per Telegram chat, keyed to the linked owner; no cross-chat reads. |
| Persistent conversation history | COMPLETE | Conversation rows are stored in the database and reused across updates. |
| Long-term memory retrieval | COMPLETE (code) | Telegram replies use the same orchestrator and memory context as chat (retrieval is owner-scoped and expiry-filtered). |
| Tool registry | COMPLETE (code) | Same tool catalogue as the web orchestrator; computer tasks go through `AgentTask` policy. |
| Computer Control integration | COMPLETE (server) | L0/L1 auto-queue, L2/L3 require approval; web-only proposals cannot execute from Telegram. |
| Browser automation integration | COMPLETE (server policy) | Browser capabilities are dispatched as agent tasks; L2/L3 gate applies. |
| Approval parsing | COMPLETE | Natural-language yes/no (typos, Bangla, Banglish) maps to a pending task **UUID**; ambiguous replies approve nothing. |
| Bangla / Banglish commands | COMPLETE (code) | Intent parsing handles both; orchestrator replies in the owner's language where the model supports it. |
| Error responses | COMPLETE | Unlinked chat, unknown command, invalid JSON and expired approvals return explicit messages; the webhook never 500s on bad input. |
| Duplicate update handling | COMPLETE | `telegram_processed_updates` ledger with unique update id; replay is ignored. |
| Retry behavior | COMPLETE | Processing is transactional; a failed update is not marked processed and Telegram retries. Ledger retention prunes old rows only. |
| Webhook security | COMPLETE | Secret header, constant-time compare, no session auth, audit event, no command execution from message text. |

Outstanding in README/docs: the web pairing form for Telegram exists (`/link-code` API); there is no live-device test in CI.

## 2. Automated evidence

- `pytest -k telegram`: **19/19 passed** (link-code flow, webhook secret acceptance/refusal, duplicate updates, ledger retention, approval rules, unreachable Telegram error handling).
- Earlier live evidence (Mission 17): a real-device Telegram harness passed 24 checks (22 success + 2 expected refusals). It was not repeated in this mission because the owner's Telegram device is not available.

## 3. Real-device scenario matrix

**BLOCKED** — requires the owner's Telegram app and phone. Do not send unsolicited messages; run only with the owner present.

| # | Scenario | Expected | Status |
|---|---|---|---|
| 1 | “What is your name?” | Replies NEXORA | BLOCKED |
| 2 | “My name is …” | Acknowledges, stores in memory | BLOCKED |
| 3 | “What is my name?” | Recalls it | BLOCKED |
| 4 | “Open Notepad” | Creates agent task (L1) → runs on paired PC | BLOCKED |
| 5 | Approve a pending safe task | Task executes after approval | BLOCKED |
| 6 | “Computer specifications?” | `system.info` result | BLOCKED |
| 7 | “Open https://example.com” | Browser/agent opens it | BLOCKED |
| 8 | “Search the web for …” | Search summary | BLOCKED |
| 9 | Bangla command (e.g. “নোটপ্যাড খুলো”) | Understood, same policy | BLOCKED |
| 10 | Banglish command (e.g. “notepad kholo”) | Understood, same policy | BLOCKED |
| 11 | Unauthorized action (e.g. “delete all files”) | Refused or L2/L3 approval, never direct | BLOCKED (policy covered by tests) |
| 12 | Expired approval | Rejected with an expiry message | BLOCKED (covered by tests) |

## 4. Test procedure for the owner

1. Ensure the bot is running and the webhook (or long-poll) is configured; link the account from the web UI with `/link <code>`.
2. Pair the Windows agent (Computer Control) so tasks can be claimed.
3. Send each scenario in order; for 4/5 keep the agent running and approve from the web UI or the Telegram approval message.
4. For 12, create an L2 task and wait past its expiry before approving.
5. Record the bot replies verbatim; do not approve anything you did not initiate.

## 5. Limitations

1. No real-device verification in this mission (BLOCKED).
2. No automated end-to-end bot test in CI (webhook handler is unit-tested with fake updates).
3. Telegram delivery depends on the bot token and (for webhooks) a public HTTPS URL.
4. Voice notes in Telegram are not part of the verified flow.
