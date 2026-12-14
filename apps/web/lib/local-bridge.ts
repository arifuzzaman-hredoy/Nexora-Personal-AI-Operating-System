/**
 * Localhost agent bridge client (127.0.0.1:8765).
 *
 * The paired Windows agent exposes four safe actions and Edge Neural TTS on
 * loopback. When the owner is at their desktop, the browser calls that bridge
 * directly: PC commands and speech no longer travel
 * Browser -> Vercel -> Render -> Neon -> PC and back.
 *
 * Security posture mirrors the agent:
 * - Only the allowlisted bridge actions exist here (open_app / open_url /
 *   youtube_search / whatsapp_message / whatsapp_call / foreground UIA +
 *   input / media). Compound WhatsApp actions always beat plain open_app.
 * - Informational and negated utterances are never treated as commands.
 * - WhatsApp sends require an explicit confirm flag (the owner's own command).
 * - On phones (or when the agent is off) every helper degrades to `null` and
 *   the caller falls back to the existing cloud path.
 */

export const LOCAL_BRIDGE_URL = "http://127.0.0.1:8765";
export const LOCAL_BRIDGE_SECRET_KEY = "nexora-bridge-secret";

export type BridgeHealth = {
  ok: boolean;
  device: string;
  version?: string;
  tts?: boolean;
  capabilities?: string[];
};

export type LocalCommandAction =
  | { type: "open_app"; name: string; target?: "desktop" | "web" }
  | { type: "open_url"; url: string }
  | { type: "youtube_search"; query: string }
  | { type: "whatsapp_message"; contact: string; message: string; confirm: true }
  | { type: "whatsapp_call"; contact: string; mode: "voice" | "video"; confirm: true }
  | { type: "ui_click"; label: string }
  | { type: "type_text"; text: string; confirm: true }
  | { type: "press_keys"; keys: string }
  | { type: "scroll"; dy: number }
  | { type: "media_control"; action: string };

export type BridgeActiveWindow = {
  title?: string;
  process?: string;
  hwnd?: number;
  pid?: number;
};

export type LocalCommand = {
  action: LocalCommandAction;
  /** Crisp confirmation spoken/printed immediately (never claims a cloud run). */
  confirmation: string;
  /** Short label for logs/notices. */
  label: string;
};

type BridgeExecution = {
  ok: boolean;
  ms: number;
  result: Record<string, unknown> | null;
  error: string | null;
};

const OPEN_VERBS = String.raw`(?:open|oprn|opan|opn|khulo|kholo|khol|chalu\s+kor(?:o)?|koro|kor|chalao|launch|start|run|খোলো|খুলো|খুলে\s+দাও|চালাও|চালু\s+করো|চালু\s+করে\s+দাও|চালিয়ে\s+দাও|স্টার্ট\s+করো|ওপেন\s+করো|ওপেন\s+কর)`;
const FILLER = String.raw`(?:\s+(?:now|my|please|the|a|an|আমার|আমাকে|একটা|একটু|প্লিজ|দয়া\s+করে))*`;

const SITE_URLS: Record<string, string> = {
  facebook: "https://facebook.com",
  fb: "https://facebook.com",
  "ফেসবুক": "https://facebook.com",
  "ফেসবুকে": "https://facebook.com",
  youtube: "https://www.youtube.com",
  "ইউটিউব": "https://www.youtube.com",
  "ইউটিউবে": "https://www.youtube.com",
  google: "https://www.google.com",
  "গুগল": "https://www.google.com",
  "গুগলে": "https://www.google.com",
  gmail: "https://mail.google.com",
  github: "https://github.com",
  instagram: "https://www.instagram.com",
  tiktok: "https://www.tiktok.com",
  twitter: "https://x.com",
  x: "https://x.com",
  chatgpt: "https://chatgpt.com",
  linkedin: "https://www.linkedin.com",
  telegram: "https://web.telegram.org",
  "টেলিগ্রাম": "https://web.telegram.org",
  discord: "https://discord.com/channels/@me",
  "ডিসকর্ড": "https://discord.com/channels/@me",
  "ইনস্টাগ্রাম": "https://www.instagram.com",
};

/** Desktop-first apps: bare requests launch the installed app (agent-side
 * discovery) and only fall back to the web URL when none is installed. */
const DESKTOP_FIRST_APPS = new Set([
  "whatsapp",
  "facebook",
  "youtube",
  "spotify",
  "telegram",
  "discord",
  "instagram",
  "tiktok",
  "twitter",
]);

/** Explicit-web URLs per canonical app (web.whatsapp.com etc.). */
const WEB_URLS: Record<string, string> = {
  whatsapp: "https://web.whatsapp.com",
  facebook: "https://facebook.com",
  youtube: "https://www.youtube.com",
  spotify: "https://open.spotify.com",
  telegram: "https://web.telegram.org",
  discord: "https://discord.com/channels/@me",
  instagram: "https://www.instagram.com",
  tiktok: "https://www.tiktok.com",
  twitter: "https://x.com",
  google: "https://www.google.com",
  github: "https://github.com",
  gmail: "https://mail.google.com",
};

/** True only for explicit web/browser phrasing (desktop is the default). */
function wantsWebTarget(cleaned: string): boolean {
  return (
    /\b(?:web|website|browser)\b/u.test(cleaned) ||
    /\bin\s+(?:chrome|edge|firefox)\b/u.test(cleaned) ||
    /\b(?:chrome|edge|firefox)\s*(?:e|এ|তে)(?![\p{L}\p{N}_])/u.test(cleaned) ||
    /ওয়েবে|ব্রাউজারে|ওয়েবসাইটে/u.test(cleaned)
  );
}

const APP_ALIASES: Record<string, string> = {
  chrome: "chrome",
  "google chrome": "chrome",
  "ক্রোম": "chrome",
  edge: "edge",
  "microsoft edge": "edge",
  firefox: "firefox",
  code: "code",
  vscode: "code",
  "vs code": "code",
  "visual studio code": "code",
  notepad: "notepad",
  "নোটপ্যাড": "notepad",
  explorer: "explorer",
  "file explorer": "explorer",
  "file manager": "explorer",
  "this pc": "explorer",
  "my computer": "explorer",
  "এক্সপ্লোরার": "explorer",
  "ফাইল ম্যানেজার": "explorer",
  terminal: "terminal",
  "windows terminal": "terminal",
  "টার্মিনাল": "terminal",
  powershell: "powershell",
  calculator: "calculator",
  calc: "calculator",
  "ক্যালকুলেটর": "calculator",
  spotify: "spotify",
  "স্পটিফাই": "spotify",
  whatsapp: "whatsapp",
  "হোয়াটসঅ্যাপ": "whatsapp",
  "হোয়াটসঅ্যাপে": "whatsapp",
  "হোয়াটসএপ": "whatsapp",
  "হোয়াটসএপে": "whatsapp",
  telegram: "telegram",
  "টেলিগ্রাম": "telegram",
  "টেলিগ্রামে": "telegram",
  discord: "discord",
  "ডিসকর্ড": "discord",
  "ডিসকর্ডে": "discord",
  instagram: "instagram",
  "ইনস্টাগ্রাম": "instagram",
  "ইনস্টাগ্রামে": "instagram",
  twitter: "twitter",
  tiktok: "tiktok",
  youtube: "youtube",
  "ইউটিউব": "youtube",
  "ইউটিউবে": "youtube",
  facebook: "facebook",
  "ফেসবুক": "facebook",
  "ফেসবুকে": "facebook",
  google: "google",
  "গুগল": "google",
  "গুগলে": "google",
};

const YOUTUBE_FILLER = new Set([
  "youtube",
  "web",
  "ইউটিউব",
  "open",
  "kore",
  "koro",
  "kor",
  "e",
  "search",
  "play",
  "chalao",
  "bajao",
  "dao",
  "please",
  "kholo",
  "khulo",
  "chaliye",
  "bajiye",
  "খুঁজো",
  "খুজো",
  "চালাও",
  "বাজাও",
  "খোলো",
  "করো",
  "দাও",
  "for",
  "me",
  "a",
  "the",
  "song",
  "songs",
  "video",
  "videos",
  "গান",
  "ইউটিউবে",
  "এ",
  "তে",
]);

let healthCache: { at: number; value: BridgeHealth | null } | null = null;

function isBangla(text: string): boolean {
  return /[\u0980-\u09FF]/.test(text);
}

function normalizeText(input: string): string {
  return input
    .normalize("NFC")
    .replace(/[\u200b\u200c\u200d\ufeff]/gu, "")
    .replace(/[\u2018\u2019\u02bc`\u00b4]/gu, "'");
}

function clean(input: string): string {
  return normalizeText(input)
    .trim()
    .toLowerCase()
    .replace(/\s+/gu, " ")
    .replace(/[.!?]+$/u, "");
}

/**
 * Fold spoken/typed alias variants ("what's app", "you tube", "face book",
 * Bangla spacing) into canonical tokens BEFORE command matching. Informational
 * and negation guards run separately so questions are never turned into
 * commands by this fold.
 */
function foldAliases(input: string): string {
  return normalizeText(input)
    .replace(/what(?:'s|s)\s*app/giu, "whatsapp")
    .replace(/হোয়াটস[\s-]*অ্যাপে?/giu, "whatsapp")
    .replace(/হোয়াটসএপে?/giu, "whatsapp")
    .replace(/you\s*tube/giu, "youtube")
    .replace(/ইউ[\s-]*টিউবে?/giu, "youtube")
    .replace(/face\s*book/giu, "facebook")
    .replace(/ফেস[\s-]*বুকে?/giu, "facebook")
    .replace(/insta\s*gram/giu, "instagram")
    .replace(/গুগলে?/giu, "google")
    .replace(/টেলি[\s-]*গ্রামে?/giu, "telegram")
    .replace(/ডিস[\s-]*কর্ডে?/giu, "discord")
    .replace(/ইনস্টা[\s-]*গ্রামে?/giu, "instagram")
    .replace(/\s+/gu, " ")
    .trim();
}

/** Same safety rule as the server fast-path: never dispatch prose questions. */
function isInformational(cleaned: string): boolean {
  // Unicode-aware lookahead: JS `\b` is ASCII-only and fails after Bangla.
  return /^(?:tell me|what is|what's|whats|what are|what do you know|explain|describe|who is|how does|how to|where is|can you explain|bolo|কিভাবে|কীভাবে|কি\s+ভাবে|কেন|কী|কি|বলো)(?![\p{L}\p{N}_])/u.test(
    cleaned,
  );
}

/** Negated PC requests ("don't open", "open koro na", "খোলো না") are not commands. */
function isNegated(cleaned: string): boolean {
  if (
    /\b(?:not|never|don't|dont|do not)\b[^.]{0,40}\b(?:open|khulo|kholo|chalao|launch|start|search|play)\b/u.test(
      cleaned,
    )
  ) {
    return true;
  }
  if (
    /\b(?:open|khulo|kholo|chalao|launch|start|search|play)\b[^.]{0,60}(?:na|nah)(?![\p{L}\p{N}_])/u.test(
      cleaned,
    )
  ) {
    return true;
  }
  if (
    /\b(?:open|khulo|kholo|koro|kor|chalao|launch|search|play|chalu)\s*na(?:h)?(?![\p{L}\p{N}_])/u.test(
      cleaned,
    )
  ) {
    return true;
  }
  if (
    /(?:খোলো|খুলো|খুলে\s+দাও|চালাও|বাজাও|খোঁজো|খুঁজো|করো|ওপেন\s+করো)[^।.!?]{0,24}(?:না|নাই|নয়)(?![\p{L}\p{N}_])/u.test(
      cleaned,
    )
  ) {
    return true;
  }
  return /(?:না|নয়)\s*(?:খোলো|খুলো|চালাও|ওপেন)/u.test(cleaned);
}

function youtubeQuery(original: string): string {
  return original
    .split(/[^\p{L}\p{N}]+/gu)
    .filter((word) => word && !YOUTUBE_FILLER.has(word.toLowerCase()))
    .join(" ")
    .trim();
}

function cleanWhatsAppContact(raw: string): string {
  let contact = raw.replace(/^[,.\s]+|[,.\s]+$/g, "").trim();
  let previous = "";
  while (contact !== previous) {
    previous = contact;
    contact = contact
      .replace(/^(open|kore|koro|kor|e|te|ke)\s+/iu, "")
      .replace(/\s+(?:on\s+whatsapp|koro|kor|dao|pathao|chalu\s+koro|send)$/iu, "")
      .trim();
  }
  return contact;
}

function parseWhatsApp(original: string, cleaned: string): LocalCommand | null {
  // Calls first: "call <contact> on whatsapp", "whatsapp call <contact>",
  // "whatsapp e <contact> ke call koro". Must beat plain open_app.
  if (cleaned.includes("whatsapp") && /\bcall\b|\bphon/iu.test(cleaned)) {
    const mode = /video/iu.test(cleaned) ? "video" : "voice";
    const keCall = original.match(
      /whatsapp\b.*?\b([\p{L}\p{N}][\p{L}\p{M}\p{N} ._-]{0,60}?)\s+(?:ke|কে)\s+(?:video\s+)?call(?:\s+(?:koro|kor|dao))?\s*$/iu,
    );
    const callFirst = original.match(/\b(?:video\s+)?call\s+(.+?)\s*$/iu);
    const contact = cleanWhatsAppContact((keCall?.[1] ?? callFirst?.[1] ?? "").trim());
    if (
      contact &&
      contact.length <= 80 &&
      !YOUTUBE_FILLER.has(contact.toLowerCase())
    ) {
      return {
        action: { type: "whatsapp_call", contact, mode, confirm: true },
        confirmation: `Calling ${contact} on WhatsApp (${mode}).`,
        label: `WhatsApp call → ${contact}`,
      };
    }
  }
  // English: "send <message> to <contact> on whatsapp"
  const english = original.match(
    /(?:send|give|tell|write)\s+(.+?)\s+to\s+(.+?)(?:\s+on\s+whatsapp)?\s*$/iu,
  );
  if (english && cleaned.includes("whatsapp")) {
    const message = english[1]?.trim() ?? "";
    const contact = english[2]?.trim() ?? "";
    if (contact && message && contact.length <= 80 && message.length <= 2000) {
      return {
        action: { type: "whatsapp_message", contact, message, confirm: true },
        confirmation: `Sending a WhatsApp message to ${contact} now.`,
        label: `WhatsApp → ${contact}`,
      };
    }
  }
  // Compound: "open my WhatsApp and give hi message mahi Bhaiya" — also STT
  // variants msg/sms/masses. Must beat plain open_app("whatsapp").
  const compound = original.match(
    /whatsapp\b\s*(?:and\s+)?(?:send|give|tell|write|pathao|dao|পাঠাও)\s+(.+?)\s+(?:message|msg|sms|masses|massage)\s+(?:to\s+)?(.+?)\s*$/iu,
  );
  if (compound) {
    const message = (compound[1] ?? "")
      .replace(/\s+(?:dao|pathao|send|পাঠাও)$/iu, "")
      .trim();
    const contact = cleanWhatsAppContact(compound[2] ?? "");
    if (
      contact &&
      message &&
      contact.length <= 80 &&
      message.length <= 2000 &&
      !YOUTUBE_FILLER.has(contact.toLowerCase())
    ) {
      return {
        action: { type: "whatsapp_message", contact, message, confirm: true },
        confirmation: `Sending a WhatsApp message to ${contact} now.`,
        label: `WhatsApp → ${contact}`,
      };
    }
  }
  // Banglish/Bangla: "whatsapp e <contact> ke <message> dao/pathao"
  const banglish = original.match(
    /whatsapp\b.*?\b([\p{L}\p{N}][\p{L}\p{M}\p{N} ._-]{0,60}?)\s+(?:ke|কে)\s+(.+?)(?:\s+(?:dao|pathao|send|পাঠাও|পাঠিয়ে\s+দাও))?\s*$/iu,
  );
  if (banglish) {
    let contact = (banglish[1] ?? "").replace(/^[,.\s]+|[,.\s]+$/g, "");
    let previous = "";
    while (contact !== previous) {
      previous = contact;
      contact = contact.replace(/^(open|kore|koro|kor|e|te)\s+/iu, "").trim();
    }
    const message = (banglish[2] ?? "").trim();
    if (
      contact &&
      message &&
      contact.length <= 80 &&
      message.length <= 2000 &&
      !YOUTUBE_FILLER.has(contact.toLowerCase())
    ) {
      return {
        action: { type: "whatsapp_message", contact, message, confirm: true },
        confirmation: `Sending a WhatsApp message to ${contact} now.`,
        label: `WhatsApp → ${contact}`,
      };
    }
  }
  // Bangla attached postposition: "whatsapp রহিমকে হ্যালো পাঠাও"
  const bangla = original.match(
    /whatsapp\b.*?([\p{L}\p{M}\p{N} ._-]{1,60})\s*কে\s+(.+?)(?:\s+(?:পাঠাও|পাঠিয়ে\s+দাও|dao|pathao|send))?\s*$/iu,
  );
  if (bangla) {
    let contact = (bangla[1] ?? "").replace(/^[,.\s]+|[,.\s]+$/g, "");
    let previous = "";
    while (contact !== previous) {
      previous = contact;
      contact = contact.replace(/^(open|kore|koro|kor|e|te)\s+/iu, "").trim();
    }
    const message = (bangla[2] ?? "").trim();
    if (
      contact &&
      message &&
      contact.length <= 80 &&
      message.length <= 2000 &&
      !YOUTUBE_FILLER.has(contact.toLowerCase())
    ) {
      return {
        action: { type: "whatsapp_message", contact, message, confirm: true },
        confirmation: `Sending a WhatsApp message to ${contact} now.`,
        label: `WhatsApp → ${contact}`,
      };
    }
  }
  return null;
}

function parseYouTube(original: string, cleaned: string): LocalCommand | null {
  if (!cleaned.includes("youtube")) return null;
  const wantsSearch =
    /search|play|chalao|bajao|খুঁজ|খোঁজ|চালা|বাজা|song|গান/u.test(cleaned);
  const wantsOpen =
    new RegExp(`(?:^|\\s)(?:${OPEN_VERBS})(?=\\s|$)`, "u").test(cleaned) ||
    cleaned === "youtube" ||
    cleaned === "ইউটিউব";
  if (!wantsSearch && !wantsOpen) return null;
  if (wantsSearch) {
    const query = youtubeQuery(original);
    if (query) {
      return {
        action: { type: "youtube_search", query: query.slice(0, 200) },
        confirmation: isBangla(original)
          ? `ইউটিউবে "${query}" খুঁজছি।`
          : `Searching YouTube for "${query}" on your PC.`,
        label: `YouTube search: ${query}`,
      };
    }
  }
  if (wantsWebTarget(cleaned)) {
    return {
      action: { type: "open_url", url: WEB_URLS.youtube as string },
      confirmation: isBangla(original) ? "YouTube খুলছি।" : "Opening YouTube on your PC.",
      label: "Open YouTube (web)",
    };
  }
  // Desktop-first: agent tries an installed YouTube app/PWA, else the site.
  return {
    action: { type: "open_app", name: "youtube", target: "desktop" },
    confirmation: isBangla(original) ? "YouTube খুলছি।" : "Opening YouTube on your PC.",
    label: "Open YouTube",
  };
}

function parseOpen(original: string, cleaned: string): LocalCommand | null {
  const domain = cleaned.match(
    new RegExp(
      `(?:^|\\s)(?:${OPEN_VERBS})${FILLER}\\s+([a-z0-9-]+\\.(?:com|org|io|net|dev))(?=\\s|$)`,
      "u",
    ),
  );
  if (domain?.[1]) {
    return {
      action: { type: "open_url", url: `https://${domain[1]}` },
      confirmation: `Opening ${domain[1]} on your PC.`,
      label: `Open ${domain[1]}`,
    };
  }
  const aliases = [...Object.keys(SITE_URLS), ...Object.keys(APP_ALIASES)]
    .sort((a, b) => b.length - a.length)
    .map((alias) => alias.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
    .join("|");
  // Optional "desktop/app" suffix between alias and verb ("telegram desktop
  // khule dao") keeps flexible Bangla/Banglish word order working.
  const aliasSuffix = String.raw`(?:\s+(?:desktop|app|web(?:-?e)?|ডেস্কটপ|অ্যাপটা?))?`;
  const match =
    cleaned.match(
      new RegExp(
        `(?:^|\\s)(?:${OPEN_VERBS})${FILLER}\\s+(${aliases})(?=\\s|$)`,
        "u",
      ),
    ) ??
    cleaned.match(
      new RegExp(`(?:^|\\s)(${aliases})${aliasSuffix}\\s+(?:${OPEN_VERBS})(?=\\s|$)`, "u"),
    ) ??
    cleaned.match(new RegExp(`^(${aliases})$`, "u"));
  if (!match?.[1]) return null;
  const spoken = match[1];
  const canonical =
    APP_ALIASES[spoken] ??
    (spoken === "fb" ? "facebook" : spoken === "x" ? "twitter" : spoken);
  // Explicit web/browser phrasing skips the desktop app entirely.
  if (wantsWebTarget(cleaned) && WEB_URLS[canonical]) {
    return {
      action: { type: "open_url", url: WEB_URLS[canonical] as string },
      confirmation: isBangla(original)
        ? `${spoken} খুলছি।`
        : `Opening ${spoken} on your PC.`,
      label: `Open ${spoken} (web)`,
    };
  }
  // Desktop-first for app-like targets; pure websites stay browser opens.
  if (DESKTOP_FIRST_APPS.has(canonical)) {
    return {
      action: { type: "open_app", name: canonical, target: "desktop" },
      confirmation: isBangla(original)
        ? `${spoken} খুলছি।`
        : `Opening ${spoken} on your PC.`,
      label: `Open ${spoken}`,
    };
  }
  const site = SITE_URLS[spoken] ?? SITE_URLS[canonical];
  if (site) {
    return {
      action: { type: "open_url", url: site },
      confirmation: isBangla(original)
        ? `${spoken} খুলছি।`
        : `Opening ${spoken} on your PC.`,
      label: `Open ${spoken}`,
    };
  }
  const app = APP_ALIASES[spoken];
  if (!app) return null;
  return {
    action: { type: "open_app", name: app, target: "desktop" },
    confirmation: isBangla(original)
      ? `${spoken} খুলছি।`
      : `Opening ${spoken} on your PC.`,
    label: `Open ${spoken}`,
  };
}

/** Guard for free-form app extraction: reject prose, not app names. */
function genericAppNameOk(name: string): boolean {
  const text = name.trim().replace(/\s+/gu, " ");
  if (text.length < 2 || text.length > 40) return false;
  const tokens = text.split(" ");
  if (tokens.length > 5) return false;
  if (/[/\\:*?"<>|;`$]/u.test(text)) return false;
  const stopwords = new Set([
    "something",
    "anything",
    "everything",
    "it",
    "that",
    "this",
    "the",
    "a",
    "an",
    "website",
    "browser",
    "internet",
    "site",
    "door",
    "doors",
    "pod",
    "bay",
  ]);
  if (stopwords.has(tokens[0] ?? "")) return false;
  if (tokens.every((token) => stopwords.has(token))) return false;
  const questionStarts = new Set([
    "what",
    "how",
    "why",
    "when",
    "where",
    "who",
    "which",
    "কি",
    "কী",
    "কেন",
    "কিভাবে",
    "কীভাবে",
  ]);
  if (questionStarts.has(tokens[0] ?? "")) return false;
  if (tokens.some((token) => token === "and" || token === "then")) return false;
  return true;
}

function stripGenericLeadingFiller(name: string): string {
  const filler = new Set(["my", "the", "a", "an", "আমার", "আমাকে", "একটা", "একটু"]);
  const tokens = name.split(/\s+/u).filter(Boolean);
  while (tokens.length > 0 && filler.has(tokens[0] as string)) tokens.shift();
  return tokens.join(" ");
}

/**
 * Dispatch ANY "open <app>" / "<app> open koro" phrasing dynamically.
 * Runs only after the curated alias table missed and after the
 * informational/negation guards passed. The agent resolves the name
 * against actually-installed software and fails honestly when absent.
 */
function parseOpenGeneric(original: string, cleaned: string): LocalCommand | null {
  let name: string | null = null;
  const verbFirst = cleaned.match(
    new RegExp(`^(?:${OPEN_VERBS})${FILLER}\\s+(.+)$`, "u"),
  );
  if (verbFirst?.[1]) {
    name = verbFirst[1];
  } else {
    const aliasFirst = cleaned.match(
      new RegExp(`^(.+?)\\s+(?:${OPEN_VERBS})$`, "u"),
    );
    if (aliasFirst?.[1]) name = aliasFirst[1];
  }
  if (!name) return null;
  name = stripGenericLeadingFiller(name.trim().replace(/[.!?]+$/u, ""))
    .replace(/\s+(?:please|now|প্লিজ)$/u, "")
    .trim();
  if (!genericAppNameOk(name)) return null;
  const confirm = (label: string): string =>
    isBangla(original) ? `${name} খুলছি।` : `Opening ${name} on your PC.`;
  if (wantsWebTarget(cleaned)) {
    const webStop = new Set([
      "in",
      "the",
      "a",
      "an",
      "chrome",
      "edge",
      "firefox",
      "browser",
      "web",
      "website",
    ]);
    const slug = name
      .toLowerCase()
      .split(/\s+/u)
      .filter((token) => token && !webStop.has(token))
      .join("")
      .replace(/[^a-z0-9]/gu, "");
    if (slug.length < 2) return null;
    return {
      action: { type: "open_url", url: `https://www.${slug}.com` },
      confirmation: confirm(name),
      label: `Open ${name} (web)`,
    };
  }
  return {
    action: { type: "open_app", name, target: "desktop" },
    confirmation: confirm(name),
    label: `Open ${name}`,
  };
}

/**
 * Foreground-app commands (media / scroll / click / type / tab keys).
 * These act on whatever Windows app is currently in front; the agent
 * resolves the foreground window at execution time. Anchored short voice
 * phrasings only — informational/negated guards already ran.
 */
function parseInApp(original: string, cleaned: string): LocalCommand | null {
  const text = cleaned;
  const media = (action: string, label: string): LocalCommand => ({
    action: { type: "media_control", action },
    confirmation: label,
    label,
  });
  if (/\bvolume\s+up\b/u.test(text)) return media("volume_up", "Volume up.");
  if (/\bvolume\s+down\b/u.test(text)) return media("volume_down", "Volume down.");
  if (/^(?:please\s+)?(?:mute|unmute|silent)(?:\s+(?:the\s+)?(?:sound|audio))?$/u.test(text)) {
    return media("mute", "Muted.");
  }
  if (
    /\b(?:next|skip)\s+(?:song|track|video)\b/u.test(text) ||
    ["next", "skip this", "next song", "next track"].includes(text)
  ) {
    return media("next", "Next track.");
  }
  if (
    /\bprevious\s+(?:song|track|video)\b/u.test(text) ||
    ["previous", "previous song", "previous track"].includes(text)
  ) {
    return media("previous", "Previous track.");
  }
  if (
    /^(?:please\s+)?(?:pause|play|resume)(?:\s+(?:the\s+)?(?:video|music|song|audio|youtube))?$/u.test(
      text,
    )
  ) {
    return media("play_pause", "Pausing/playing the media.");
  }
  if (/scroll down/u.test(text) || text === "scroll" || /^scroll$/u.test(text)) {
    return {
      action: { type: "scroll", dy: -600 },
      confirmation: "Scrolling down.",
      label: "Scroll down",
    };
  }
  if (/scroll up/u.test(text)) {
    return {
      action: { type: "scroll", dy: 600 },
      confirmation: "Scrolling up.",
      label: "Scroll up",
    };
  }
  if (/\bclose\s+(?:this\s+)?tab\b/u.test(text) || text === "close tab") {
    return {
      action: { type: "press_keys", keys: "^w" },
      confirmation: "Closing this tab.",
      label: "Close tab (^w)",
    };
  }
  if (["new tab", "open new tab", "open a new tab"].includes(text)) {
    return {
      action: { type: "press_keys", keys: "^t" },
      confirmation: "Opening a new tab.",
      label: "New tab (^t)",
    };
  }
  const click =
    text.match(/^(?:please\s+)?click\s+(?:on\s+)?(?:the\s+)?(.+?)\s*$/u) ??
    text.match(/^(?:please\s+)?press\s+(?:the\s+)?(.+?)\s+button$/u);
  if (click?.[1]) {
    const label = click[1]
      .replace(/\s+(?:button|please)$/u, "")
      .replace(/[.!?]+$/u, "")
      .trim();
    if (label && label.length <= 80) {
      return {
        action: { type: "ui_click", label },
        confirmation: `Clicking ${label}.`,
        label: `Click ${label}`,
      };
    }
  }
  // Only the literal "type" verb: "write a poem..." is general chat.
  const typed = text.match(
    /^(?:please\s+)?type\s+(.+?)(?:\s+in\s+(?:this|the)\s+(?:app|window|chat|box))?\s*$/u,
  );
  if (typed?.[1]) {
    const value = typed[1].replace(/[.!?]+$/u, "").trim();
    if (value && value.length <= 2000) {
      return {
        action: { type: "type_text", text: value, confirm: true },
        confirmation: "Typing that in the current app now.",
        label: "Type in current app",
      };
    }
  }
  return null;
}

/**
 * Parse a spoken/typed PC command into a local bridge action.
 * Returns null for informational, negated, ambiguous, or unsupported text.
 */
export function parseLocalCommand(input: string): LocalCommand | null {
  const original = normalizeText((input ?? "").trim());
  if (!original || original.length > 500) return null;
  const cleaned = clean(original);
  if (!cleaned) return null;
  // Negation runs on the unfolded text; informational questions run on the
  // folded text so alias variants ("what's app") can still be commands while
  // prose such as "what's app development" stays a question.
  if (isNegated(cleaned)) return null;
  const folded = foldAliases(original);
  const foldedClean = clean(folded);
  if (isInformational(foldedClean)) return null;
  const whatsapp = parseWhatsApp(folded, foldedClean);
  if (whatsapp) return whatsapp;
  const youtube = parseYouTube(folded, foldedClean);
  if (youtube) return youtube;
  const inApp = parseInApp(folded, foldedClean);
  if (inApp) return inApp;
  const known = parseOpen(folded, foldedClean);
  if (known) return known;
  return parseOpenGeneric(folded, foldedClean);
}

function readBridgeSecret(): string {
  if (typeof window === "undefined") return "";
  try {
    return window.localStorage.getItem(LOCAL_BRIDGE_SECRET_KEY) ?? "";
  } catch {
    return "";
  }
}

function bridgeHeaders(json = false): Record<string, string> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (json) headers["Content-Type"] = "application/json";
  const secret = readBridgeSecret();
  if (secret) headers["X-Nexora-Bridge-Secret"] = secret;
  return headers;
}

async function fetchWithTimeout(
  url: string,
  init: RequestInit,
  timeoutMs: number,
): Promise<Response> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...init, signal: controller.signal, cache: "no-store" });
  } finally {
    window.clearTimeout(timer);
  }
}

/**
 * Probe the bridge once (300ms budget) and cache the answer briefly.
 * Connection-refused (agent off / phone) resolves to null immediately.
 */
export async function probeLocalBridge(
  timeoutMs = 300,
  force = false,
): Promise<BridgeHealth | null> {
  if (typeof window === "undefined") return null;
  const now = Date.now();
  if (!force && healthCache && now - healthCache.at < 8_000) {
    return healthCache.value;
  }
  let value: BridgeHealth | null = null;
  try {
    const response = await fetchWithTimeout(
      `${LOCAL_BRIDGE_URL}/health`,
      { method: "GET", headers: { Accept: "application/json" }, mode: "cors" },
      timeoutMs,
    );
    if (response.ok) {
      const payload = (await response.json()) as Partial<BridgeHealth>;
      if (payload && payload.ok === true) {
        value = {
          ok: true,
          device: typeof payload.device === "string" ? payload.device : "NEXORA PC",
          version: typeof payload.version === "string" ? payload.version : undefined,
          tts: payload.tts === true,
          capabilities: Array.isArray(payload.capabilities)
            ? payload.capabilities.filter((item): item is string => typeof item === "string")
            : undefined,
        };
      }
    }
  } catch {
    value = null;
  }
  healthCache = { at: Date.now(), value };
  return value;
}

function actionArgs(action: LocalCommandAction): Record<string, unknown> {
  switch (action.type) {
    case "open_app":
      return { name: action.name, target: action.target ?? "desktop" };
    case "open_url":
      return { url: action.url };
    case "youtube_search":
      return { query: action.query };
    case "whatsapp_message":
      return { contact: action.contact, message: action.message };
    case "whatsapp_call":
      return { contact: action.contact, mode: action.mode };
    case "ui_click":
      return { label: action.label };
    case "type_text":
      return { text: action.text };
    case "press_keys":
      return { keys: action.keys };
    case "scroll":
      return { dy: action.dy };
    case "media_control":
      return { action: action.action };
  }
}

let contextCache: { at: number; value: BridgeActiveWindow | null } | null = null;

/**
 * Fetch the current foreground window (GET /context) so chat turns can
 * target "this tab/app" without switching windows. Best-effort: any
 * failure (agent off, phone, timeout) resolves to null and the turn is
 * sent exactly as before.
 */
export async function fetchBridgeContext(
  timeoutMs = 800,
): Promise<BridgeActiveWindow | null> {
  if (typeof window === "undefined") return null;
  const now = Date.now();
  if (contextCache && now - contextCache.at < 4_000) return contextCache.value;
  let value: BridgeActiveWindow | null = null;
  try {
    const response = await fetchWithTimeout(
      `${LOCAL_BRIDGE_URL}/context`,
      { method: "GET", headers: bridgeHeaders(), mode: "cors" },
      timeoutMs,
    );
    if (response.ok) {
      const payload = (await response.json()) as {
        active_window?: Record<string, unknown> | null;
      } | null;
      const win = payload?.active_window;
      if (win && typeof win === "object") {
        const picked: BridgeActiveWindow = {};
        if (typeof win.title === "string" && win.title.trim()) picked.title = win.title.slice(0, 200);
        if (typeof win.process === "string" && win.process.trim()) picked.process = win.process.slice(0, 80);
        if (typeof win.hwnd === "number") picked.hwnd = win.hwnd;
        if (typeof win.pid === "number") picked.pid = win.pid;
        if (picked.title || picked.process) value = picked;
      }
    }
  } catch {
    value = null;
  }
  contextCache = { at: Date.now(), value };
  return value;
}

/** Execute one safe action through the loopback bridge (never throws). */
export async function executeLocalAction(
  action: LocalCommandAction,
  timeoutMs = 2_500,
): Promise<BridgeExecution> {
  if (typeof window === "undefined") {
    return { ok: false, ms: 0, result: null, error: "Not a browser" };
  }
  const started = typeof performance !== "undefined" ? performance.now() : Date.now();
  try {
    const response = await fetchWithTimeout(
      `${LOCAL_BRIDGE_URL}/execute`,
      {
        method: "POST",
        headers: bridgeHeaders(true),
        mode: "cors",
        body: JSON.stringify({
          action: action.type,
          args: actionArgs(action),
          ...(action.type === "whatsapp_message" ||
          action.type === "whatsapp_call" ||
          action.type === "type_text"
            ? { confirm: true }
            : {}),
        }),
      },
      timeoutMs,
    );
    const payload = (await response.json().catch(() => null)) as
      | { ok?: unknown; result?: unknown; error?: { message?: unknown } }
      | null;
    const elapsed =
      (typeof performance !== "undefined" ? performance.now() : Date.now()) - started;
    const ok = response.ok && payload?.ok === true;
    return {
      ok,
      ms: Math.max(0, Math.round(elapsed)),
      result:
        payload?.result && typeof payload.result === "object"
          ? (payload.result as Record<string, unknown>)
          : null,
      error: ok
        ? null
        : typeof payload?.error?.message === "string"
          ? payload.error.message
          : `Bridge HTTP ${response.status}`,
    };
  } catch (caught) {
    const elapsed =
      (typeof performance !== "undefined" ? performance.now() : Date.now()) - started;
    return {
      ok: false,
      ms: Math.max(0, Math.round(elapsed)),
      result: null,
      error: caught instanceof Error ? caught.message : "Bridge unreachable",
    };
  }
}

/**
 * Fetch Edge Neural audio from the local agent (`/tts`). Returns null when the
 * bridge is unreachable, edge-tts is missing, or the response is not audio, so
 * the caller can fall back to cloud TTS.
 */
export async function fetchLocalSpeech(
  text: string,
  language: "bn-BD" | "en-US",
  gender: "female" | "male",
  timeoutMs = 8_000,
): Promise<Blob | null> {
  if (typeof window === "undefined") return null;
  const cleanText = text.trim().slice(0, 4000);
  if (!cleanText) return null;
  try {
    const response = await fetchWithTimeout(
      `${LOCAL_BRIDGE_URL}/tts`,
      {
        method: "POST",
        headers: bridgeHeaders(true),
        mode: "cors",
        body: JSON.stringify({ text: cleanText, language, gender }),
      },
      timeoutMs,
    );
    if (!response.ok) return null;
    const contentType = (response.headers.get("content-type") ?? "").toLowerCase();
    if (!contentType.includes("audio") && !contentType.includes("mpeg")) return null;
    const blob = await response.blob();
    return blob.size > 0 ? blob : null;
  } catch {
    return null;
  }
}
