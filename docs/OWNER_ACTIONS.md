# Owner Actions — Exact Remaining Steps

**Date:** 2026-12-09 · Only actions that genuinely require the owner are listed.
Everything else is complete, deployed, or documented as a limitation.
**Never paste secrets into chat** — enter them only in the places named below.

## 1. Telegram phone link + round-trip (5 minutes)

1. Open **@my_nexora404_bot** in Telegram → press **Start** (`/start`).
2. In NEXORA web: **Settings → Integrations → Telegram** → generate a link code.
3. Send `/link <code>` to the bot. Then send any normal message (e.g. “Hello”)
   — no `/chat` prefix needed — and confirm a reply arrives.
   (Server-side probes already verify: secret fail-closed, unlinked refusal,
   duplicate suppression. Only the real phone conversation is outstanding.)

## 2. Memory onboarding (optional, your content only)

Memory page → **Personal onboarding**: write only statements you want stored
(profile/education/career/skills/projects/goals/preferences). Duplicates are
reported, nothing is auto-generated. Production memory is currently empty by
design.

## 3. Credential rotation (previously deferred by you — checklist ready)

Follow `docs/SECURITY_AUDIT.md` → “Credential rotation checklist”:
BotFather `/revoke`, Neon password reset, Groq/OpenRouter key regeneration,
Cloudflare token roll — updated only in `.env` / Vercel env / Settings.
Then change your owner password (Settings → Security) and delete
`C:\Users\USER\AppData\Local\Temp\opencode\nexora-new-password.txt`.

## 4. Production configuration decisions (one-time env flips on `nexora-api`)

| Flip | Effect | How | Rollback |
|---|---|---|---|
| `ENABLE_METRICS=true` | Owner-authenticated `/system/metrics` returns counters (API/DB/AI aggregates) instead of 501 | **Prepared this mission** — see final report; apply via Vercel env if approved | Remove the var / set `false`, redeploy |
| `NEXORA_ENABLE_SCHEDULER=true` | Background scheduler worker starts making scheduled jobs run in production | Vercel env + redeploy; first verify jobs list in Workflows UI | Set `false`, redeploy (jobs persist, just stop firing) |

## 5. Desktop / mobile releases (your hardware & accounts)

- **Windows:** exe is built (debug). Release + NSIS:
  `cargo tauri build` on an idle machine (see `docs/DESKTOP_BUILD.md`).
  Code-signing certificate purchase is your decision.
- **Android APK:** install Android SDK (see `docs/ANDROID_BUILD.md`), then
  `gradlew assembleDebug`. Play Store needs your developer account — not pursued.
- **iOS:** needs a Mac + Xcode + Apple Developer account
  (see `docs/IOS_BUILD.md`). PWA “Add to Home Screen” works today.

## 6. Cleanup (your accounts only — nothing was deleted by the agent)

- Delete the old `dev-nishi` Vercel projects from that dashboard after
  confirming `nexora.oxytumzone.com` points only at current `nexora-web`
  (verified live this mission).
- Delete the temp password file (step 3) and any local backup drills.

## 7. Scheduler activation procedure (when you approve step 4)

1. Review scheduled jobs in **Workflows** UI (they persist; cron is UTC —
   offset +6h for Bangladesh time).
2. Set `NEXORA_ENABLE_SCHEDULER=true` on Vercel `nexora-api` (Production).
3. Redeploy (push or “Redeploy” in dashboard). Verify: a due test job
   executes once, appears in execution history, notifications deliver.
4. Rollback: set `false` + redeploy. No data loss (jobs/history persist).

## 8. Settings & voice checks (from real-world testing, 2026-12-09)

- **Timezone:** production settings currently show `timezone=UTC`. Set it to
  `Asia/Dhaka` in **Settings** so deadlines/reminders display in your local
  time (values are stored as instants; this only changes interpretation).
- **Voice (browser):** open Chat in a real browser → set Voice language
  (Auto/Bangla/English) → tap 🎤, allow microphone when prompted, speak,
  tap again to stop; enable “Speak replies” and interrupt it once to confirm
  cancellation. Server voice endpoints currently return honest 503
  (no verified server provider) — browser voice is the working path.
