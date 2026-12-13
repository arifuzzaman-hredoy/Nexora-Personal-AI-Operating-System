# MISSION 26 — VOICE ASSISTANT REPORT (PHASE 4)

**Status:** PARTIAL — privacy/consent properties verified in code and tests; physical microphone/speaker flow unverified
**Date:** 2026-12-10
**Cost:** $0.00

---

## 1. Audit

| Requirement | Status | Evidence |
|---|---|---|
| Speech-to-text | COMPLETE (browser) | `SpeechRecognition` / `webkitSpeechRecognition`, explicitly started. Server STT (`/voice/transcribe`) exists but is not wired to the client. |
| Text-to-speech | COMPLETE (browser) | `speechSynthesis` speaks the finished assistant reply (max 4000 chars), cancels on toggle-off. No local TTS; server TTS needs Groq. |
| Browser speech support | COMPLETE | Feature-detected; unsupported browsers get an explicit message and can still type. |
| Backend voice endpoints | PARTIAL | `/voice/status`, `/voice/transcribe`, `/voice/synthesize` authenticated + CSRF; no web client uses them yet. |
| Microphone permissions | COMPLETE | Permission errors are surfaced inline; no ambient capture. |
| Voice state reporting | COMPLETE (fixed in Mission 25) | Status derives from actual DB/env keys and the Whisper import; `live_verified` stays false until a real audio test. |
| Recording indicators | COMPLETE | Pulsing red dot + “Listening. click to stop”, and “Wake word on” while the opt-in loop runs. |
| Wake-word opt-in | COMPLETE | Off by default; toggle starts it; custom phrase; turning it off stops recognition immediately. |
| Voice-to-AI conversation | COMPLETE | Transcript fills the draft / sends through the same chat path. |
| Voice-to-computer command | COMPLETE (path) | Wake command goes through the normal orchestrator, so agent tools and approvals apply exactly as typed chat. |
| Approval requirements | COMPLETE | Voice cannot bypass L2/L3 approval; it is only an input method. |
| Error handling | COMPLETE | Denied permission, no speech, unsupported browser, wake start failure all produce explicit messages. |

## 2. Privacy verification (code-level)

Verified in `apps/web/components/chat/voice-controls.tsx` and web tests:

- The microphone is never activated without an explicit click or the explicit wake-word toggle.
- `continuous = true` appears **only** inside the wake-word loop; the normal listen mode is single-shot.
- No `getUserMedia`, no `MediaRecorder`, no audio upload, no background transmission.
- Recording state is visible whenever the mic is active.
- Wake mode is remembered only as a phrase; the mode itself starts off on each load.
- Chrome's Web Speech may use the browser vendor's cloud STT; this is now disclosed in the voice status note. The server endpoints are the only path that sends audio to NEXORA itself, and the UI does not use them yet.

## 3. Complete-flow verification

Voice input → transcription → AI understanding → tool selection → approval if required → execution → spoken response

- Steps from “AI understanding” onward are the same code path as typed chat, covered by chat/orchestrator/approval tests.
- Steps requiring a real microphone and speaker (actual speech capture, actual spoken output) **cannot be verified in this environment**. No human audio input is available, and no audio device test was performed. This is documented, not faked.

## 4. Automated evidence

- Backend `pytest -k voice`: **6/6 passed** (fake STT/TTS labelled, silent WAV, `live_verified` false, auth required).
- Frontend phase6 tests: same-origin mic policy, no continuous listening outside wake mode, wake toggle/phrase/indicator assertions.
- Frontend typecheck and 19/19 tests pass.

## 5. Limitations

1. Physical microphone/speaker flow unverified (no audio hardware test in this session).
2. Server STT/TTS not wired to the web client; `faster-whisper` is not a dependency; Whisper model is rebuilt per request when installed.
3. Browser STT support (especially Bangla) depends on browser/OS.
4. No local/offline TTS; no Bangla-specific voice selection.
5. Sending a message does not cancel ongoing speech until the next reply arrives.
6. Wake mode is browser recognition, not a dedicated hotword engine; it consumes battery/network while enabled.

## 6. Owner verification procedure

1. Open Chat in Edge/Chrome, click the mic, allow the microphone when prompted, say a short sentence; confirm the transcript appears and the indicator is visible.
2. Toggle “Speak replies”, send a message, confirm the reply is spoken; toggle off and confirm it stops.
3. Toggle wake mode, confirm the red “Wake word on” indicator, say “hey nexora open notepad” (with the agent paired), and confirm the task follows the normal approval policy.
4. Turn wake mode off and confirm the indicator disappears and the mic is released.
