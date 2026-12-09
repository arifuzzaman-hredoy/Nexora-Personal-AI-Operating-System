# Telegram Live Integration Report

**Date:** 2026-12-09
**Bot:** `@my_nexora404_bot`
**Canonical URL:** `https://nexora.oxytumzone.com/api/v1/integrations/telegram/webhook`
**Exact required public URL:** `https://nexora.oxytumzone.com/api/telegram/webhook`

## Status summary

| Item | Status |
|------|--------|
| Webhook handler implemented | ✅ |
| Duplicate alias `/api/telegram/webhook` | ✅ shared handler + shared secret |
| Secret validation (fail closed) | ✅ LIVE VERIFIED on Vercel |
| Unlinked-account refusal | ✅ LIVE VERIFIED on Vercel |
| Webhook registration with Telegram | ✅ LIVE VERIFIED (2026-12-09) |
| Owner Telegram account linked | ⏳ owner must send `/start` and link with a code |
| Live message round-trip | ⏳ pending owner link |

## Routing implementation

- `apps/api/app/api/v1/telegram.py` holds the handler and secret check.
- The canonical route is `/api/v1/integrations/telegram/webhook`.
- The alias `/api/telegram/webhook` is mounted from the same handler and the
  same `X-Telegram-Bot-Api-Secret-Token` check, so the exact URL required by the
  deployment is served without duplicating logic.
- Telegram button approvals are intentionally web-only; the bot cannot approve
  high-risk actions.
- **Natural chat (Mission #3 finalization):** normal text from a linked owner
  routes to the master AI orchestrator without a `/chat` prefix. See
  `docs/TELEGRAM_NATURAL_CHAT.md`.
- **Durable idempotency:** processed `update_id` values are recorded in
  `integrations.telegram_processed_updates` (unique constraint, migration
  `0007_telegram_processed_updates`) inside the webhook transaction, so retries
  cannot double-respond across restarts or instances.

## Live verification (Vercel production)

All three probes were sent through the public web origin
(`https://nexora-web-psi-ten.vercel.app`) so they exercise the real deployment
path:

```text
POST /api/telegram/webhook  (no secret)     -> 401 {"ok":false,"detail":"invalid webhook secret"}
POST /api/telegram/webhook  (wrong secret)  -> 401 {"ok":false,"detail":"invalid webhook secret"}
POST /api/telegram/webhook  (valid secret)  -> 200 {"ok":true,"linked":false,
                                                   "detail":"blocked: Telegram account not linked"}
```

Interpretation: the endpoint is reachable, validates the shared secret, and
refuses to act for an unlinked Telegram user. No message content was processed
and no privileged action was possible.

## Registration evidence (2026-12-09)

`nexora.oxytumzone.com` now resolves (Cloudflare CNAME → `cname.vercel-dns.com`,
DNS-only) and the zone's `_vercel` TXT ownership record is verified. The webhook
was registered with Telegram:

```text
bot: @my_nexora404_bot

setWebhook → ok=true "Webhook was set"
getWebhookInfo.url = https://nexora.oxytumzone.com/api/telegram/webhook
pending_update_count = 0
last_error_message  = None
```

The local development machine's ISP resolver still had the old NXDOMAIN cached,
so the bundled helper's reachability pre-check failed locally; registration was
done through the same Telegram Bot API after verifying the endpoint over HTTPS
directly against the Vercel edge (`/api/v1/system/health` → `200`). Telegram's
own resolvers see the record.

## Remaining owner step

A bot-initiated test message to `TELEGRAM_CHAT_ID` returned
`Bad Request: chat not found`, meaning the owner has not started a conversation
with the bot yet. To finish:

1. Open **@my_nexora404_bot** in Telegram and press **Start** (send `/start`).
2. In NEXORA, go to **Settings → Integrations → Telegram**, generate a link
   code, and send it to the bot.
3. Send a normal message and confirm NEXORA replies.

Approvals remain web-only; the bot cannot approve high-risk actions.

## Re-registration procedure

1. Confirm `https://nexora.oxytumzone.com/api/v1/system/health` returns `200`.
2. Run the safe helper (it reads `TELEGRAM_WEBHOOK_URL` from `.env`, prints
   status, and requires `--confirm` for any write):

   ```bash
   python scripts/telegram_webhook.py status
   python scripts/telegram_webhook.py register --confirm
   ```

   `TELEGRAM_WEBHOOK_URL` must be exactly
   `https://nexora.oxytumzone.com/api/telegram/webhook`. The helper sends
   `secret_token` from `TELEGRAM_WEBHOOK_SECRET` and never prints the bot token.
3. Send `/start` and then a normal message from the owner's Telegram account.
4. Link the account with a code shown in **Settings → Integrations → Telegram**
   (codes are required; the bot cannot self-authorize).
5. Verify a reply arrives and that approvals remain web-only.

## Security notes

- The webhook secret is compared exactly; missing, empty, or wrong values all
  return `401`.
- Unlinked Telegram IDs are rejected with `200 {"ok":true,"linked":false}` so
  Telegram does not retry forever, while no privileged work is done.
- The bot token was shared during provisioning and **must be revoked via
  BotFather `/revoke`**, then the new token stored only in `.env`/Vercel.
- No secrets appear in this report, logs, or the repository.

## Addendum — Mission #3 finalization live verification (2026-12-09, build `229b575`)

After migration `0007_telegram_processed_updates` was applied to Neon and the
release deployed, the public webhook was re-verified with an unlinked probe
identity (no AI spend, no owner data touched):

```text
POST /api/telegram/webhook  (wrong secret)   -> 401
POST /api/telegram/webhook  (missing secret) -> 401
POST /api/telegram/webhook  (valid secret)   -> 200 {"ok":true,"linked":false,
                                             "detail":"blocked: Telegram account not linked"}
POST /api/telegram/webhook  (same update_id) -> 200 {"ok":true,"ignored":true}
```

The second delivery of the same `update_id` was ignored via the durable
`integrations.telegram_processed_updates` ledger committed in Neon — duplicate
protection is now live across restarts/instances, not process memory.
Natural-chat routing (normal text → AI orchestrator) is covered by integration
tests; a live owner round-trip still requires the owner's Telegram client
(`/start` + link code), which cannot be performed server-side.

## Verdict

The Telegram **endpoint and webhook registration are live verified**: the exact
URL is registered, the secret check fails closed, and unlinked accounts are
refused. The only remaining item is the owner starting the bot and linking the
account, which cannot be done without the owner's Telegram client.
