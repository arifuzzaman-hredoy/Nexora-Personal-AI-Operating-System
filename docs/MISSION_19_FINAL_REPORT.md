# MISSION 19 — VOICE

**Status:** PARTIAL
**Date:** 2026-12-10
**No commit, push or deploy.**

---

## 1. Objective

Make voice honest and owner-controlled: correct status reporting, add an explicit
opt-in wake-word mode with a visible indicator, and document the real privacy
properties of browser speech. Full server-side voice wiring was audited; it remains
a documented gap.

---

## 2. Audit findings (before)

| Finding | Impact |
|---|---|
| `voice_status.live_verified` hard-coded `False` | Status could never become truthful even after a successful live test. |
| `groq_configured` checked only the DB key, while transcription also accepts an env key | Status could say "not configured" while transcription worked. |
| Privacy note claimed browser speech is on-device | Chrome Web Speech commonly uses the browser vendor's cloud; the wording was over-broad. |
| No wake-word option (by design) | Fine, but there was no explicit opt-in mode either. |
| Server `/voice/transcribe|synthesize` unused by the web client | Dead endpoints; no MediaRecorder upload path. |
| Local Whisper model constructed per request | Blocking CPU work on the event-loop thread; `faster-whisper` is not a dependency. |
| No local TTS | Server TTS requires Groq `playai-tts`; browser `speechSynthesis` is the only UI path. |

---

## 3. What was implemented

### 3.1 Truthful status

`app/modules/ai/voice.py`:
- checks both the DB key and the environment key when reporting `groq_configured`;
- reports `local_whisper_installed` from the actual import check;
- keeps `live_verified=false` until a real audio test is run in that environment
  (availability is not verification);
- adds `browser_wake_word` and a corrected note that Chrome Web Speech may use the
  browser vendor's cloud, and that wake word is explicit opt-in.

### 3.2 Explicit wake-word mode

`apps/web/components/chat/voice-controls.tsx`:
- new **Wake word off/on** toggle, default **off**;
- while on, the UI shows a pulsing red "Wake word on" indicator;
- custom phrase (default `hey nexora`), persisted in `localStorage`;
- recognition restarts only while the toggle remains on; turning it off stops the
  microphone immediately;
- wake phrase + command is sent through the **same** orchestrator path as typed chat
  (no permission bypass); if the command is missing, the user is prompted;
- cleanup clears timers and recognition on unmount.

The original click-to-talk button has no continuous listening. `continuous=true`
now appears **only** inside the wake-word loop.

### 3.3 Tests / docs

- `apps/web/tests/phase6.test.mjs` updated to assert the explicit wake toggle,
  visible indicator, custom phrase and wake phrase detection, while still asserting
  click-to-stop.
- `docs/VOICE_ASSISTANT.md` remains the feature doc; its privacy wording should be
  read together with the corrected API note.
- Backend fake-provider tests still assert labelled fake output and
  `live_verified=false`.

---

## 4. Verification

- Frontend typecheck and 19-test suite: pass.
- Backend voice fake-path tests: pass (see full suite count in the final report).
- No real microphone session was exercised in this environment (owner device
  required). No audio was uploaded.

---

## 5. Limitations

1. **Server STT/TTS is still not wired into the chat client.** A MediaRecorder
   upload path and a status/settings surface do not exist.
2. `faster-whisper` is not a declared dependency; the local path only works after a
   manual install, and the model is reconstructed per request.
3. No local TTS; no Bangla-specific voice selection beyond the language tag.
4. Browser STT quality/support (especially Bangla) depends on the browser and OS.
5. Wake mode is not a real hotword engine: it requires browser speech recognition
   and will consume battery/network while on. It is opt-in and visibly indicated.
6. "Send cancels speech" is still not guaranteed at the moment of sending; a new
   reply cancels the previous utterance.
7. No live verification was performed, so `live_verified` correctly remains false.

---

## 6. Files

- `apps/api/app/modules/ai/voice.py`
- `apps/web/components/chat/voice-controls.tsx`
- `apps/web/components/chat/chat-workspace.tsx`
- `apps/web/tests/phase6.test.mjs`
- `docs/VOICE_ASSISTANT.md` (reference)
