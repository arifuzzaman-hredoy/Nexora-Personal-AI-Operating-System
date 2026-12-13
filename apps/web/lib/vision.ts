import type {
  SoulPersonality,
  SoulPreset,
  SoulTone,
  VisionLanguage,
  VisionSource,
} from "./types";

export type { SoulPersonality, SoulTone, VisionLanguage, VisionSource };

export type SoulLanguage = VisionLanguage;

/** Decoded still-frame cap enforced by the backend vision endpoint. */
export const MAX_VISION_IMAGE_BYTES = 4 * 1024 * 1024;

export const SUPPORTED_VISION_MEDIA_TYPES: readonly string[] = [
  "image/png",
  "image/jpeg",
  "image/webp",
];

export const VISION_SOURCES: readonly VisionSource[] = ["camera", "screen"];

export const SOUL_PERSONALITIES: readonly SoulPersonality[] = [
  "friendly",
  "focused",
  "creative",
  "calm",
  "professional",
];

export const SOUL_TONES: readonly SoulTone[] = [
  "warm",
  "formal",
  "casual",
  "direct",
  "playful",
];

export const SOUL_LANGUAGES: readonly VisionLanguage[] = ["auto", "bn-BD", "en-US"];

export const DEFAULT_SOUL_PRESET: SoulPreset = {
  personality: "friendly",
  tone: "warm",
  language: "auto",
  is_custom: false,
  updated_at: null,
};

export function isSupportedVisionMediaType(mediaType: string): boolean {
  return SUPPORTED_VISION_MEDIA_TYPES.includes(mediaType);
}

/**
 * Validate a captured frame before upload. Returns a user-facing error
 * string, or null when the frame may be sent. The backend re-validates the
 * decoded bytes (magic-byte sniffing + the same 4 MB cap).
 */
export function validateVisionImage(input: {
  mediaType: string;
  sizeBytes: number;
}): string | null {
  if (!isSupportedVisionMediaType(input.mediaType)) {
    return "Only PNG, JPEG or WEBP still frames can be analyzed.";
  }
  if (!Number.isFinite(input.sizeBytes) || input.sizeBytes <= 0) {
    return "The captured frame is empty. Capture it again.";
  }
  if (input.sizeBytes > MAX_VISION_IMAGE_BYTES) {
    return "The captured frame is larger than 4 MB. Move closer or lower the camera resolution.";
  }
  return null;
}

export function visionSourceLabel(source: VisionSource): string {
  return source === "screen" ? "SCREEN" : "CAMERA";
}

export function soulLanguageLabel(language: VisionLanguage): string {
  if (language === "bn-BD") return "বাংলা (BN-BD)";
  if (language === "en-US") return "English (EN-US)";
  return "Auto";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Coerce an unknown payload (e.g. a saved preset) into a valid SoulPreset. */
export function normalizeSoulPreset(value: unknown): SoulPreset {
  if (!isRecord(value)) return { ...DEFAULT_SOUL_PRESET };
  const personality = SOUL_PERSONALITIES.includes(value.personality as SoulPersonality)
    ? (value.personality as SoulPersonality)
    : DEFAULT_SOUL_PRESET.personality;
  const tone = SOUL_TONES.includes(value.tone as SoulTone)
    ? (value.tone as SoulTone)
    : DEFAULT_SOUL_PRESET.tone;
  const language = SOUL_LANGUAGES.includes(value.language as VisionLanguage)
    ? (value.language as VisionLanguage)
    : DEFAULT_SOUL_PRESET.language;
  return {
    personality,
    tone,
    language,
    is_custom: value.is_custom === true,
    updated_at: typeof value.updated_at === "string" ? value.updated_at : null,
  };
}

/** One-line human summary of the active SOUL preset for badges/cards. */
export function soulPresetSummary(preset: SoulPreset): string {
  const normalized = normalizeSoulPreset(preset);
  return `${normalized.personality} · ${normalized.tone} · ${soulLanguageLabel(normalized.language)}`;
}

/** Parse an unknown headlines payload into a safe, de-duplicated list. */
export function summarizeHeadlines(value: unknown, limit = 5): {
  title: string;
  url: string;
  source: string;
}[] {
  if (!isRecord(value) || !Array.isArray(value.items)) return [];
  const seen = new Set<string>();
  const items: { title: string; url: string; source: string }[] = [];
  for (const raw of value.items) {
    if (!isRecord(raw)) continue;
    const title = typeof raw.title === "string" ? raw.title.trim() : "";
    const url = typeof raw.url === "string" ? raw.url.trim() : "";
    if (!title || seen.has(title)) continue;
    seen.add(title);
    items.push({
      title,
      url,
      source: typeof raw.source === "string" && raw.source.trim() ? raw.source.trim() : "RSS",
    });
    if (items.length >= limit) break;
  }
  return items;
}

/** De-duplicate and cap an unknown today-tasks payload for the briefing card. */
export function summarizeTodayTasks(value: unknown, limit = 5): {
  id: string;
  title: string;
  priority: string;
  overdue: boolean;
}[] {
  if (!Array.isArray(value)) return [];
  const seen = new Set<string>();
  const items: { id: string; title: string; priority: string; overdue: boolean }[] = [];
  for (const raw of value) {
    if (!isRecord(raw)) continue;
    const id = typeof raw.id === "string" ? raw.id : "";
    const title = typeof raw.title === "string" ? raw.title.trim() : "";
    if (!title || (id && seen.has(id))) continue;
    if (id) seen.add(id);
    items.push({
      id: id || title,
      title,
      priority: typeof raw.priority === "string" && raw.priority ? raw.priority : "medium",
      overdue: raw.overdue === true,
    });
    if (items.length >= limit) break;
  }
  return items;
}
