# NEXORA — Phase 6 Telegram & Voice

**Date:** 2026-12-09 · Telegram: built+tested, live `BLOCKED` (bot token/webhook) · Voice: browser path built, live mic/speech `NOT VERIFIED`

## Telegram interface (`app/modules/integrations/telegram_service.py`)

Endpoints: `POST /integrations/telegram/link-code` (auth+CSRF, mints one-time 6-digit
code, 10-min expiry, hashed at rest), `GET/DELETE /integrations/telegram/link`,
`POST /integrations/telegram/webhook` (secret-header verified, **fail-closed**:
`503` when `TELEGRAM_WEBHOOK_SECRET` unset, `401` on mismatch — structurally exempt
from session/CSRF in route-security tests with that rationale recorded).

Behaviour (all covered by tests):
- `/link <code>` / `/start <code>` redeem once → `integrations.telegram_links` (unique per Telegram user; cross-owner claim refused).
- Unlinked users: refusal envelope, **no data read, no actions, no sends**.
- `/status` (unread count + autonomy state), `/tasks` (top-5 open owner tasks), `/pause` (emergency autonomy pause, audited), `/resume` → **refused by design** (web reauth required), `/chat <text>` → runs the *central orchestrator* (same permissions/approvals; mutating results surface as web proposals), `/help`.
- Approval callbacks (`approve:<id>`): records an **intent notification only** — execution still requires web re-authentication. Telegram can never approve.
- Sends only with `TELEGRAM_BOT_TOKEN` (env) or an encrypted telegram integration token, to the linked chat; otherwise replies record `blocked: …` honestly. Notification deliveries reuse the same sender with preference opt-in.

UI: Integrations page → “Telegram bot — owner linking” card (mint code, link status, unlink).

**To go live:** create bot (@BotFather) → server `.env`: `TELEGRAM_BOT_TOKEN`,
`TELEGRAM_WEBHOOK_SECRET` → `setWebhook https://<origin>/api/v1/integrations/telegram/webhook`
with that secret → mint code in UI → `/link <code>` in the bot DM.

## Voice assistant

Two paths, one permission system:

1. **Browser Web Speech (primary, in chat):** `components/chat/voice-controls.tsx`.
   Mic starts only on explicit click; pulsing *Listening… click to stop* indicator;
   interim+final transcript goes into the **draft for review** (never auto-sent);
   “Speak replies” toggle reads the finished assistant text via `speechSynthesis`
   (interrupted when listening/sending). `Permissions-Policy: microphone=(self)` —
   same-origin only; camera/geolocation remain blocked. No continuous/background recording anywhere.
2. **Server STT/TTS (`/voice/*`):** `GET /voice/status`, `POST /voice/transcribe`
   (local faster-whisper `tiny/int8` CPU if installed → Groq Whisper via stored key →
   labelled fake), `POST /voice/synthesize` (Groq TTS via stored key → labelled silent-WAV fake).
   Single-shot, authenticated+CSRF, 10 MB cap, audited (bytes/chars only, never content).

Voice turns enter chat as ordinary user messages → orchestrator → ToolRegistry →
approvals. Voice **cannot** bypass reauth/approvals; browser-speech audio stays
on-device (or the browser vendor’s speech service — disclosed by the browser’s own
permission prompt).

## Verification & honesty

- Backend tests: link mint/redeem single-use, linked `/status`, unlinked refusal,
  revoke→refusal, webhook fail-closed without secret, voice fake-labelled
  transcribe/synthesize, `/voice/status` fields. **PASS.**
- Frontend tests: consent text, no `continuous = true`, mic policy. **PASS.**
- Live Telegram delivery, real-microphone recognition, hosted STT/TTS: `NOT VERIFIED`
  (needs bot token + public webhook / a real mic browser session / a Groq key).
