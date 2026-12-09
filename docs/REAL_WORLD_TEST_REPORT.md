# NEXORA Real-World Test Report

**Date:** 2026-12-09 · **Baseline:** `2aa587e` (verified clean at inspection)
**Method:** live production probes against `https://nexora.oxytumzone.com`
(web origin + custom domain), local automated suites, desktop launch test,
Gradle build attempt, local backup drill. Test data created during probes was
labelled `QA TEST … (delete me)` and deleted in the same session; no owner
data was modified, no secrets printed, scheduler untouched.

Statuses: **PASS** · **PARTIAL** · **FAIL** · **BLOCKED** · **OWNER ACTION REQUIRED**

## 1. Production health — PASS

| Check | Result |
|---|---|
| `GET /api/v1/system/health` | 200 `ok` — PostgreSQL 18.7, pgvector 0.8.7 |
| `GET /api/v1/system/readiness` | 200 `ready=true`, migration `0007` = head, `database_primary=neon`, `free_only=true` |
| `GET /api/v1/system/info` | 200 — metrics feature on, free-only on, Neon on |
| Frontend `/login`, `/` | 200 / 307→login (custom domain) |
| Auth/session | login 200 (owner), bogus cookie → 401 |
| Metrics (authenticated) | 200 — `nexora_ai_calls_total_24h=56`, avg 4,102 ms, p95 5,785 ms, cost $0.0; DB counters accumulating |
| Production logs (Vercel, api) | Structured JSON only, no secrets/bodies; expected 401 session polls; `db_slow_transaction` warnings on cold requests (1.7–4.3 s incl. cold start) — instrumentation working, no stack traces leaking |
| Scheduler config | Disabled (app default false; production flip not performed — see §9 procedure in `OWNER_ACTIONS.md`) |

## 2. Realistic AI testing — PASS (with one design note)

All via `POST /api/v1/chat/stream`, model `openrouter:meta/muse-ember-1.1:free`, cost **$0.00**, warnings `[]` throughout:

| Scenario | Result |
|---|---|
| English general (“Explain Docker containers…”) | ✅ Correct explanation. Note: planner invoked deterministic `academics.explain_topic` (domain hint) — no personal-memory retrieval involved |
| Follow-up in same conversation | ✅ “Give a one-line example” → ``docker run nginx`` (no tools) |
| Context recall | ✅ Accurately recalled both earlier turns of that conversation |
| Bangla script (“বাংলাদেশ সম্পর্কে বলো”) | ✅ Full Bangla answer, no tools, no memory retrieval |
| Banglish (“Docker ki jinish, sohoj kore bolo”) | ✅ Banglish answer, language adapted |
| Capabilities (“What can you do for me?”) | ✅ Sensible capability list, no tools |
| Personal, empty store (“What do you know about me?”) | ✅ Honest: profile exists but fields blank; settings summarised truthfully (`personal.get_profile`, `settings.get`, `memory.search` all `ok`, all empty/blank) — **nothing invented** |
| Preferences (“What are my preferences?”) | ✅ Real settings returned (theme=system, timezone=UTC, locale, units, mode) |
| Projects (“What projects am I working on?”) | ✅ `projects.list` → honestly empty |
| Dev planning (mixed) | ✅ Skills tools returned empty; answer honestly states no recorded experience to base recommendations on |
| Action (“change my theme to dark”) | ✅ Proposal `awaiting_approval` created, **not executed** |

## 3. Memory onboarding — PASS

Live lifecycle with clearly-labelled QA statements (created → verified → deleted):

- Onboarding create → **201, created=2** (user-sourced, confirmed)
- Identical re-submit → **created=0, both reported as duplicates** ✅
- Search `marker-zz1` → 2 hits ✅ · Edit → 200, version=2, content updated ✅
- Source attribution preserved (`source_type=user`) ✅
- Empty onboarding `{}` → 201 created=0 (no seeding/invention) ✅
- Delete → 204; note: deletion is **soft-delete by design** (status=`deleted`,
  excluded from lists/search/graph; owner GET-by-id still returns the tombstone
  for audit/restore flows)
- Graph endpoint reflected the 2 test nodes while present ✅

Onboarding fields available to the owner: profile, education, career goal,
skills, projects, goals, preferences, free-form statements
(`docs/MEMORY_SYSTEM.md`). Nothing is pre-populated in production.

## 4. Task & reminder validation — PASS (simulated test data)

Live CRUD with a labelled QA task/reminder (deleted after verification):

- Create task (due +1 day, priority low) → 201
- Priority low→high → 200 ✅ · Complete (status=completed, progress=100) → 200 ✅
- Search by title marker → found ✅ · Reminder create → 201 ✅
- Analytics overview → 200 with report sections ✅
- Delete task/reminder → 204 ✅ (cleanup verified)
- **Timezone finding:** owner settings currently `timezone=UTC` (default), not
  `Asia/Dhaka` — not changed by the agent; see Owner Actions. Deadlines are
  stored as instants, so display conversion follows this setting once set.

## 5. Telegram end-to-end — PARTIAL / OWNER ACTION REQUIRED

Server-side (probes with unlinked identity, no AI spend):

- Wrong secret → 401 ✅ · Missing secret → 401 ✅
- Valid secret, normal Banglish text → 200 `linked:false` refusal ✅
- Same `update_id` again → 200 `ignored:true` (durable dedup live) ✅

**Not verified (needs owner phone):** `/start`, link-code redemption, real AI
reply round-trip, approval taps. Exact owner steps: `docs/OWNER_ACTIONS.md` §1.
No claim of phone testing is made.

## 6. Windows desktop — PARTIAL

- Binary: `target/debug/nexora-desktop.exe` (13,015,552 bytes, built this
  mission's predecessor run, production-origin config).
- **Startup test executed:** launched on this Windows host → process running,
  main window title `NEXORA` with a real HWND after 8 s ✅
- **Shutdown test:** `CloseMainWindow` → process exited gracefully ✅
- **Not automated:** login, dashboard load, and in-GUI chat (needs interactive
  credentials/entry — no GUI automation tooling in this environment).
  Manual procedure: launch exe → login as owner → open Chat → send “Hello” →
  Memory page loads → close window. Release/NSIS build + signing remain
  owner-run steps (`docs/DESKTOP_BUILD.md`).

## 7. Android — PARTIAL (APK BLOCKED on SDK)

- `cap doctor android` → project checks pass (“Android looking great”, Capacitor 7.6.11 installed/latest 9.x noted).
- `gradlew assembleDebug` executed: Gradle + JDK 17 worked; build failed **only**
  at `SDK location not found` (no `ANDROID_HOME`, no `sdk.dir`) — definitive
  evidence the sole blocker is the missing Android SDK. **No APK exists; none claimed.**
- Verified by inspection: `server.url=https://nexora.oxytumzone.com`,
  `cleartext=false`, manifest requests **INTERNET only**, no auth secrets stored
  by the shell (WebView session). Build instructions: `docs/ANDROID_BUILD.md`.

## 8. Voice — PARTIAL

- `GET /voice/status` (live): browser Web Speech available; server mode `auto`,
  `live_verified=false` (honest).
- Server `synthesize` → **503** and `transcribe` → **503 NOT VERIFIED** in
  production (no verified server voice provider configured) — fail-closed and
  honest, but server voice is **not usable** until a provider is verified.
- Browser path (code-verified): explicit mic tap only, visible recording
  indicator, start/stop, interruptible TTS (toggle/listen/new-reply cancels),
  permission-denied/no-speech messages, **new voice-language setting**
  (Auto/Bangla `bn-BD`/English `en-US`) for recognition + TTS.
- Live microphone/STT/TTS in a real browser was not executable in this
  environment — owner manual check recommended (tap 🎤, speak, stop).

## 9. Security & privacy probes — PASS

| Probe | Result |
|---|---|
| Unauthenticated `/memory`, `/system/metrics`, `/ai/usage`, `/productivity/tasks` | 401 ×4 ✅ |
| Bogus session cookie | 401 ✅ |
| Mutation without CSRF header (valid session) | 403 ✅ (nothing created) |
| Telegram wrong/missing secret | 401/401 ✅ |
| Approval enforcement | Theme change → proposal only, not executed ✅ (+ full regression matrix locally) |
| Oversized chat message (60k chars) | 400 VALIDATION_ERROR envelope, no crash ✅ |
| Cross-user access | Covered by route-security matrix in full suite (1,150 cases) — no ad-hoc prod second account created |
| Sensitive logging | Prod logs inspected: structured fields only (method/path/status/durations/request-id); no bodies, tokens, or DB parameters ✅ |
| Rate limiting | Login lockout deliberately **not** probed on the production owner account (would lock the owner out); limiter verified in automated suite |

## 10. Daily personal workflow — PARTIAL (simulated, labelled)

Simulated with the QA test task/reminder above (since deleted): morning
overview data via `/analytics/overview` (200, report sections present),
upcoming-task/deadline fields round-tripped correctly, task completion and
reminder creation verified. **This was simulated test data, not a real owner
day.** A genuine daily-use pass requires: timezone set to `Asia/Dhaka`,
optional onboarding content, and Telegram linked — all owner actions.
Evening summary = same overview/chat surfaces (verified reachable), its
content quality with real data remains unproven until then.

## 11. Reliability & backup — PASS

- Local backup drill re-run: dump 455,514 bytes, manifest `alembic=0007`,
  SHA-256 match ✅, `pg_restore --list` exit 0 (933 TOC entries) ✅, drill
  files deleted after verification.
- Restore procedure documented + throwaway-target-only guard
  (`docs/BACKUP_AND_RECOVERY.md`); no destructive restore performed.
- Session recovery: fresh login after probes works; serverless instances are
  stateless (DB-backed sessions) ✅. API reconnection = stateless HTTP ✅.
- Duplicate prevention: Telegram ledger + memory dedup + task lifecycle
  verified above. Background/job safety: scheduler disabled; workflow engine
  covered by regression suite ✅.

## 12. Automated tests (executed this mission)

- Backend full suite: **1,493 passed / 0 failed / 0 skipped** (exit 0)
- Frontend: typecheck ✅ · **19/19** ✅ · production build ✅
- Ruff ✅ · Mypy ✅ · OpenAPI ✅ · Docs ✅ · Alembic (local) ✅
- CI on previous release commits: success (see §14)

## 13. Bugs discovered & fixed

- **No functional bugs found** in production probes; no code changes were
  required this mission (documentation-only release).
- Observations carried as config/owner items, not code defects:
  1. Server voice endpoints return honest 503 in production (no verified
     provider) — browser voice unaffected.
  2. Owner timezone is `UTC` default (owner to set `Asia/Dhaka`).
  3. Memory delete is soft-delete (tombstone readable by owner GET-by-id;
     excluded from all active surfaces) — by design.
  4. English general question routed via deterministic `academics.explain_topic`
     tool (domain hint) — no personal data involved; acceptable by design.

## 14. Commits & deployment status

- Baseline inspected: `2aa587e` (clean, in sync).
- This mission: documentation-only commit on top (see git log); pushed to
  `main`; CI + Vercel redeploy verified after push (health 200 re-checked).
- No migrations, no env changes (metrics already enabled previously),
  scheduler untouched, credentials untouched.

## 15. Remaining owner actions (exact steps in `docs/OWNER_ACTIONS.md`)

1. Telegram phone link + first real message.
2. Set timezone to `Asia/Dhaka` in Settings (optional but recommended).
3. Optional memory onboarding content.
4. Credential rotation (deferred checklist) + owner password change.
5. Desktop GUI manual pass (login/chat in exe) + release build/signing decision.
6. Android SDK install → APK build; iOS needs Mac/Xcode.
7. Scheduler enablement decision; delete old `dev-nishi` projects + temp password file.
8. Browser voice manual check (mic permission flow in a real browser).

## Final readiness assessment

**Production Ready with Owner Actions — daily-use ready for web/PWA/Telegram-server-side/voice-browser use.** Core chat (EN/BN/Banglish), memory lifecycle, tasks/reminders, approvals, metrics, and backup are live-verified; the system is honest about empty personal data rather than inventing it. Genuine daily-use proof (real phone Telegram round-trip, real onboarding content, real timezone, in-GUI desktop session, live microphone pass) awaits the eight owner actions above — each is small, documented, and non-blocking for continued production operation.
