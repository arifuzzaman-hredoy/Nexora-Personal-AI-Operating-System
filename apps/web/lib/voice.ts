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

/** Delay after TTS ends before the microphone resumes, so speaker tail
 * reverb / room echo is never captured as the owner's next turn. */
export const POST_SPEECH_COOLDOWN_MS = 450;

/** How long after speech ends a transcript may still be discarded as echo. */
export const ECHO_WINDOW_MS = 4000;

/** Normalize text for spoken-echo comparison (lowercase, words only). */
export function normalizeEchoText(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * True when a speech-to-text transcript substantially overlaps text NEXORA
 * just spoke (self-echo): containment in either direction, or a high token
 * overlap coefficient with enough tokens to be meaningful.
 */
export function transcriptOverlapsSpoken(heard: string, spoken: string): boolean {
  const a = normalizeEchoText(heard);
  const b = normalizeEchoText(spoken);
  if (!a || !b) return false;
  if (a.length >= 12 && b.includes(a)) return true;
  if (b.length >= 12 && a.includes(b)) return true;
  const aTokens = new Set(a.split(" ").filter(Boolean));
  const bTokens = new Set(b.split(" ").filter(Boolean));
  const min = Math.min(aTokens.size, bTokens.size);
  if (min < 4) return false;
  let intersection = 0;
  for (const token of aTokens) {
    if (bTokens.has(token)) intersection += 1;
  }
  return intersection / min >= 0.65;
}

export interface BrowserVoiceLike {
  name: string;
  lang: string;
}

const FEMALE_VOICE_HINTS = [
  "aria",
  "jenny",
  "zira",
  "samantha",
  "heera",
  "kalpana",
  "karen",
  "moira",
  "fiona",
  "susan",
  "sue",
  "veena",
  "priya",
  "female",
  "zira",
  "catherine",
  "serena",
];

const MALE_VOICE_HINTS = [
  "guy",
  "david",
  "mark",
  "daniel",
  "christopher",
  "eric",
  "roger",
  "ravi",
  "hemant",
  "george",
  "brian",
  "alex",
];

/** Best-effort gender read from an OS/browser voice name (female first,
 * because "female" itself contains "male"). */
export function browserVoiceGenderHint(name: string): VoiceGender | null {
  const lower = ` ${String(name || "").toLowerCase()} `;
  if (FEMALE_VOICE_HINTS.some((hint) => lower.includes(hint))) return "female";
  if (MALE_VOICE_HINTS.some((hint) => lower.includes(hint))) return "male";
  return null;
}

/**
 * Pick a browser speechSynthesis voice strictly by locale preference, then
 * by the selected gender. Returns null when every locale-matching voice is
 * clearly the opposite gender — callers must then use neural Edge TTS
 * (which honours gender) instead of speaking in the wrong voice.
 */
export function selectBrowserVoice<T extends BrowserVoiceLike>(
  voices: readonly T[],
  lang: string,
  gender: VoiceGender,
): T | null {
  const wanted = lang.replace("_", "-").toLowerCase();
  const prefs = wanted.startsWith("bn")
    ? ["bn-bd", "bn-in", "bn"]
    : [wanted, "en-us", "en-gb", "en"];
  for (const pref of prefs) {
    const group = voices.filter((voice) =>
      voice.lang.replace("_", "-").toLowerCase().startsWith(pref),
    );
    if (group.length === 0) continue;
    const gendered = group.find(
      (voice) => browserVoiceGenderHint(voice.name) === gender,
    );
    if (gendered) return gendered;
    const unknown = group.find((voice) => browserVoiceGenderHint(voice.name) === null);
    if (unknown) return unknown;
    // Every voice in this locale is the opposite gender: keep looking at
    // sibling locales instead of settling for the wrong voice.
  }
  return null;
}
