# Voice Assistant — Current Behaviour & Limits

**Date:** 2026-12-09

## Interfaces

- **Chat voice controls** (`apps/web/components/chat/voice-controls.tsx`):
  - **Voice input:** browser `SpeechRecognition` (user-gesture only — the
    microphone starts on an explicit click, shows a pulsing “Listening…
    click to stop” indicator, and stops on click, end, or error). Final +
    interim transcripts land in the chat draft for the owner's review;
    nothing is sent automatically.
  - **Speak replies:** browser `speechSynthesis` reads the finished
    assistant reply; toggle off (or starting to listen, or a new reply)
    cancels playback — speech is interruptible.
  - **Voice language setting** (added this mission): Auto (browser language),
    Bangla (`bn-BD`), or English (`en-US`), persisted in `localStorage`.
    Applies to both recognition and utterance language. Banglish (Roman
    Bangla) is best served by English recognition (Roman output), while the
    assistant's *text* replies already adapt to Banglish/Bangla input.
  - Errors are surfaced inline (permission denied, no speech, unsupported
    browser) with typing always available as fallback.
- **Server endpoints** (`/api/v1/voice/status|transcribe|synthesize`):
  authenticated; `fake` mode returns a labelled silent WAV / honest
  not-live-verified status and never touches the network. Live STT/TTS
  requires owner-configured provider keys (never enabled silently).

## Privacy rules (enforced by design)

- No silent activation, no continuous/background recording, no wake-word.
  Wake-word/VAD was evaluated and deliberately **not** implemented: reliable
  always-on detection needs a local model + constant mic access, which
  conflicts with theexplicit-permission posture. Push-to-talk is the model.
- No audio is uploaded by the browser path (browser engine processes it);
  server transcription only happens when the owner explicitly uses it.
- OS/browser microphone permissions are never bypassed; denial shows an
  actionable message.

## Known limits

- Browser support varies (Safari/Firefox speech recognition is limited);
  unsupported browsers get a clear notice and full typing parity.
- Conversation continuity for voice is the normal chat history (voice is an
  input/output modality over the same conversations, not a separate memory).
- Server live STT/TTS quality depends on owner-configured free providers;
  unset providers stay honestly labelled `fake`.
