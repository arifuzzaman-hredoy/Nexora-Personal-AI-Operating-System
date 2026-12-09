# Telegram Natural Chat & Durable Idempotency (Mission #3 Finalization)

**Date:** 2026-12-09
**Scope:** `apps/api/app/modules/integrations/telegram_service.py`,
`apps/api/app/modules/integrations/models.py`, migration
`0007_telegram_processed_updates`

## Natural conversation routing

Every normal text message from a linked owner is routed to the master AI
orchestrator — no `/chat` prefix required:

- Recognized commands keep dedicated handlers: `/start`, `/link`, `/help`,
  `/status`, `/pause`, `/resume`, `/tasks`, `/chat` (optional alias preserved).
- Unrecognized slash commands receive the helpful
  "Unknown command. Send /help." response.
- Empty messages are ignored safely.
- Linking commands are handled before the unlinked-refusal gate, so the link
  flow itself can never regress behind the new default branch.
- Only linked Telegram identities can reach the AI handler; unlinked users get
  `{"ok": true, "linked": false}` with no data access (unchanged).

## Durable idempotency (Objective A1)

Telegram retries redeliver the same `update_id`. Exactly-once processing is now
enforced by the database, not process memory:

- Table `integrations.telegram_processed_updates` with a unique constraint on
  `update_id` (migration `0007_telegram_processed_updates`).
- `handle_update` checks the ledger, inserts the `update_id`, and flushes into
  the caller's transaction before any AI/notification work. The webhook handler
  commits on success; on failure the transaction rolls back and Telegram may
  safely retry.
- Concurrent duplicates across instances: the losing insert raises
  `IntegrityError` on the unique constraint and returns
  `{"ok": true, "ignored": true}` — exactly one caller processes the update.
- This covers messages and approval-intent callbacks alike, and survives API
  restarts and multiple serverless instances sharing the database.

## Tests

`tests/integration/test_phase6_platform.py`:

- `test_telegram_normal_text_routes_to_ai_not_unknown_command`
- `test_telegram_duplicate_update_is_idempotent`
- `test_telegram_duplicate_after_restart_is_ignored` (new session / restart)
- `test_telegram_concurrent_duplicate_updates_handle_once` (two sessions, gather)
- `test_telegram_duplicate_callback_update_is_idempotent`

## Limitations

- Updates without an integer `update_id` cannot be deduplicated (Telegram always
  sends one for webhook deliveries); they are processed as before.
- The ledger grows monotonically; a future retention job can prune rows older
  than Telegram's retry window. No pruning is performed automatically yet.
