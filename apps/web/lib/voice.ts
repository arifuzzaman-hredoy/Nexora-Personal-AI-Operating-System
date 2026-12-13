/**
 * Voice helpers shared by the chat voice controls (Step 2).
 *
 * These are pure functions so they can be unit-tested without a browser and
 * reused by the Step 3 3D HUD. No audio leaves the device here: recording,
 * playback and provider calls live in `components/chat/voice-controls.tsx`.
 */

export type VoiceLanguage = "auto" | "bn-BD" | "en-US";
export type VoiceEngine = "auto" | "server" | "browser";
export type VoiceGender = "female" | "male";
export type VoiceState = "idle" | "listening" | "thinking" | "speaking";

export const VOICE_LANGUAGES: readonly VoiceLanguage[] = ["auto", "bn-BD", "en-US"];
export const VOICE_ENGINES: readonly VoiceEngine[] = ["auto", "server", "browser"];
export const VOICE_GENDERS: readonly VoiceGender[] = ["female", "male"];

/** Bangla Unicode block (Bengali script), including digits and signs. */
export const BANGLA_SCRIPT = /[\u0980-\u09FF]/;

export function normalizeVoiceLanguage(value: unknown): VoiceLanguage {
  if (value === "bn-BD" || value === "bn" || value === "bangla" || value === "bengali") {
    return "bn-BD";
  }
  if (value === "en-US" || value === "en" || value === "english") return "en-US";
  return "auto";
}

export function normalizeVoiceEngine(value: unknown): VoiceEngine {
  if (value === "server" || value === "browser") return value;
  return "auto";
}

export function normalizeVoiceGender(value: unknown): VoiceGender {
  return value === "male" ? "male" : "female";
}

/**
 * Whisper language code for the API's ``language`` form field.
 * ``auto`` passes ``null`` so Bangla, English and Banglish are detected by
 * the model itself.
 */
export function whisperLanguage(language: VoiceLanguage): string | null {
  if (language === "bn-BD") return "bn";
  if (language === "en-US") return "en";
  return null;
}

/**
 * Language sent to server TTS. ``auto`` detects the script from the reply
 * text (Bangla Unicode → bn-BD, otherwise en-US). Banglish in Latin script
 * therefore uses the English neural voice, which pronounces it naturally.
 */
export function resolveServerLanguage(
  language: VoiceLanguage,
  text: string,
): "bn-BD" | "en-US" {
  if (language === "bn-BD" || language === "en-US") return language;
  return BANGLA_SCRIPT.test(text) ? "bn-BD" : "en-US";
}

/** BCP-47 language used by the browser SpeechRecognition / speechSynthesis. */
export function speechRecognitionLanguage(
  language: VoiceLanguage,
  navigatorLanguage?: string,
): string {
  if (language === "bn-BD" || language === "en-US") return language;
  const browser = (navigatorLanguage || "").replace("_", "-").toLowerCase();
  if (browser.startsWith("bn")) return "bn-BD";
  if (browser.startsWith("en")) return "en-US";
  // Banglish (Roman Bangla) is recognised most reliably by English models.
  return "en-US";
}

/**
 * Decide whether this pass uses the server MediaRecorder pipeline or the
 * instant browser Web Speech fallback. ``server`` is only selected when the
 * server actually has a speech-to-text provider; otherwise we degrade to the
 * browser immediately instead of sending audio into the fake provider.
 */
export function pickVoiceEngine(
  configured: VoiceEngine,
  serverSttAvailable: boolean,
): "server" | "browser" {
  if (configured === "browser") return "browser";
  return serverSttAvailable ? "server" : "browser";
}

/**
 * Convert an assistant markdown reply into speakable plain text. Code blocks
 * are skipped (reading code aloud is noise); links keep their label.
 */
export function toSpeechText(text: string): string {
  const cleaned = text
    .replace(/```[\s\S]*?```/g, " Code block omitted. ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/[*_>#|]+/g, " ")
    .replace(/�/g, " ") // strip replacement chars
    .replace(/\s+/g, " ")
    .trim();
  return cleaned.slice(0, 4000);
}

export interface SpeakableSentence {
  /** Exact slice of the source text (for consumed-length tracking). */
  raw: string;
  /** Speakable plain text (see toSpeechText). */
  text: string;
}

/**
 * Split a growing streamed reply into complete speakable sentences.
 *
 * Boundaries are `.`, `!`, `?`, the Bangla danda `।`, and newlines (with a
 * decimal-number guard so "3.5" is not split). The returned `rest` is the
 * trailing partial sentence the caller should wait on. This powers
 * sentence-by-sentence streaming TTS: sentence 1 starts speaking while the
 * model is still generating sentence 2+.
 */
export function takeSpeakableSentences(text: string): {
  sentences: SpeakableSentence[];
  rest: string;
} {
  const sentences: SpeakableSentence[] = [];
  let start = 0;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i] as string;
    const isBoundary = ch === "." || ch === "!" || ch === "?" || ch === "।" || ch === "\n";
    if (!isBoundary) continue;
    if (
      ch === "." &&
      i > 0 &&
      i + 1 < text.length &&
      /\d/.test(text[i - 1] as string) &&
      /\d/.test(text[i + 1] as string)
    ) {
      continue;
    }
    const raw = text.slice(start, i + 1);
    const speakable = toSpeechText(raw);
    if (speakable) sentences.push({ raw, text: speakable });
    start = i + 1;
  }
  return { sentences, rest: text.slice(start) };
}

export function voiceStateLabel(state: VoiceState): string {
  switch (state) {
    case "listening":
      return "LISTENING";
    case "thinking":
      return "THINKING";
    case "speaking":
      return "SPEAKING";
    default:
      return "IDLE";
  }
}
