"""Deterministic fast-path detection for obvious PC/browser voice commands.

Runs BEFORE any LLM planning so commands like "open WhatsApp", "Facebook
open koro" or "YouTube e <song> search koro" dispatch to the Local Agent in
milliseconds instead of waiting for a (possibly slow) model round-trip.

* ``kind="tool"`` — direct L1 tool invocation (open_app / open_url /
  youtube_search), executed immediately by the orchestrator.
* ``kind="proposal"`` — a one-step mutating plan (whatsapp_message) that
  still goes through the normal L2 approval-proposal flow, just without
  waiting for the LLM planner.

Anything ambiguous returns ``None`` and flows through the normal pipeline.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

FastPathKind = Literal["tool", "proposal"]


@dataclass(frozen=True, slots=True)
class FastPathAction:
    tool: str
    args: dict
    kind: FastPathKind
    intent: str


_APP_ALIASES: dict[str, str] = {
    "whatsapp": "whatsapp",
    "chrome": "chrome",
    "google chrome": "google chrome",
    "facebook": "facebook",
    "fb": "facebook",
    "youtube": "youtube",
    "spotify": "spotify",
    "calculator": "calculator",
    "calc": "calculator",
    "notepad": "notepad",
    "vscode": "vscode",
    "vs code": "vscode",
    "code": "vscode",
    "explorer": "explorer",
    "file explorer": "explorer",
    "file manager": "explorer",
    "this pc": "explorer",
    "my computer": "explorer",
    "terminal": "terminal",
    "telegram": "telegram",
    "discord": "discord",
    "instagram": "instagram",
    "twitter": "twitter",
    "gmail": "gmail",
    # Bangla may be typed/spoken with or without the English name.
    "হোয়াটসঅ্যাপ": "whatsapp",
    "হোয়াটসঅ্যাপে": "whatsapp",
    "হোয়াটসএপ": "whatsapp",
    "হোয়াটসএপে": "whatsapp",
    "ইউটিউব": "youtube",
    "ইউটিউবে": "youtube",
    "ফেসবুক": "facebook",
    "ফেসবুকে": "facebook",
    "গুগল": "google",
    "গুগলে": "google",
    "নোটপ্যাড": "notepad",
    "ক্যালকুলেটর": "calculator",
    "ক্রোম": "chrome",
    "টার্মিনাল": "terminal",
    "এক্সপ্লোরার": "explorer",
    "ফাইল ম্যানেজার": "explorer",
    "স্পটিফাই": "spotify",
    "টেলিগ্রাম": "telegram",
    "টেলিগ্রামে": "telegram",
    "ডিসকর্ড": "discord",
    "ডিসকর্ডে": "discord",
    "ইনস্টাগ্রাম": "instagram",
    "ইনস্টাগ্রামে": "instagram",
}

_SITE_URLS: dict[str, str] = {
    "facebook": "https://facebook.com",
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
    "instagram": "https://www.instagram.com",
    "tiktok": "https://www.tiktok.com",
}

# Desktop-first apps: a bare app request launches the installed Windows/Store
# app (agent-side discovery) and only falls back to _WEB_URLS when no desktop
# app exists. An explicit web/browser request goes straight to _WEB_URLS.
_DESKTOP_FIRST_APPS: frozenset[str] = frozenset(
    {
        "whatsapp",
        "facebook",
        "youtube",
        "spotify",
        "telegram",
        "discord",
        "instagram",
        "tiktok",
        "twitter",
    }
)

_WEB_URLS: dict[str, str] = {
    "whatsapp": "https://web.whatsapp.com",
    "facebook": "https://facebook.com",
    "youtube": "https://www.youtube.com",
    "spotify": "https://open.spotify.com",
    "telegram": "https://web.telegram.org",
    "discord": "https://discord.com/channels/@me",
    "instagram": "https://www.instagram.com",
    "tiktok": "https://www.tiktok.com",
    "twitter": "https://x.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
}

# Explicit web/browser intent: "WhatsApp web", "Facebook web-e open koro",
# "open YouTube in chrome", "ইউটিউব ব্রাউজারে খোলো".
_WEB_TARGET_RE = re.compile(
    r"\b(?:web|website|browser)\b|"
    r"\bin\s+(?:chrome|edge|firefox)\b|"
    r"\b(?:chrome|edge|firefox)\s*(?:e|এ|তে)(?![\w])|"
    r"ওয়েবে|ব্রাউজারে|ওয়েবসাইটে"
)

_OPEN_VERBS = (
    r"(?:open|oprn|opan|opn|khulo|kholo|khol|chalu\s+kor(?:o)?|koro|kor|chalao|launch|start|run|"
    r"খোলো|খুলো|খুলে\s+দাও|চালাও|চালু\s+করো|চালু\s+করে\s+দাও|চালিয়ে\s+দাও|"
    r"স্টার্ট\s+করো|ওপেন\s+করো|ওপেন\s+কর)"
)
_FILLER = r"(?:\s+(?:now|my|please|the|a|an|আমার|আমাকে|একটা|একটু|প্লিজ|দয়া\s+করে))*"
_YOUTUBE_FILLER = {
    "youtube",
    "web",
    "ইউটিউব",
    "ইউটিউবে",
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
}


_APOSTROPHES = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u02bc": "'",
        "\u0060": "'",
        "\u00b4": "'",
    }
)
_ZERO_WIDTH = re.compile(r"[\u200b\u200c\u200d\ufeff]")

# Fold common spoken/typed variants into the canonical alias BEFORE command
# matching. These patterns intentionally run after informational/negation
# guards so questions such as "what's app development" stay questions.
_ALIAS_FOLDS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bwhat(?:'s|s)\s*app\b", re.IGNORECASE), "whatsapp"),
    (re.compile(r"হোয়াটস[\s-]*অ্যাপে?", re.IGNORECASE), "whatsapp"),
    (re.compile(r"হোয়াটসএপে?", re.IGNORECASE), "whatsapp"),
    (re.compile(r"\byou\s*tube\b", re.IGNORECASE), "youtube"),
    (re.compile(r"ইউ[\s-]*টিউবে?", re.IGNORECASE), "youtube"),
    (re.compile(r"\bface\s*book\b", re.IGNORECASE), "facebook"),
    (re.compile(r"ফেস[\s-]*বুকে?", re.IGNORECASE), "facebook"),
    (re.compile(r"\binsta\s*gram\b", re.IGNORECASE), "instagram"),
    (re.compile(r"গুগলে?", re.IGNORECASE), "google"),
    (re.compile(r"টেলি[\s-]*গ্রামে?", re.IGNORECASE), "telegram"),
    (re.compile(r"ডিস[\s-]*কর্ডে?", re.IGNORECASE), "discord"),
    (re.compile(r"ইনস্টা[\s-]*গ্রামে?", re.IGNORECASE), "instagram"),
)

_INFORMATIONAL_RE = re.compile(
    r"^(?:tell\s+me|what\s+is|what's|whats|what\s+are|what\s+do\s+you\s+know|"
    r"explain|describe|who\s+is|how\s+does|how\s+to|where\s+is|can\s+you\s+explain|"
    r"bolo|কিভাবে|কীভাবে|কি\s+ভাবে|কেন|কী|কি|বলো)(?![\w])"
)

_NEGATED_RE = re.compile(
    r"\b(?:not|never|don't|dont|do\s+not)\b[^.]{0,40}"
    r"\b(?:open|oprn|opan|opn|khulo|kholo|chalao|launch|start|run|search|play)\b"
)
_NEGATED_SUFFIX_RE = re.compile(
    r"\b(?:open|khulo|kholo|chalao|launch|start|search|play)\b"
    r"[^.]{0,60}\b(?:na|nah)\s*$"
)
_NEGATED_ROMAN_SUFFIX_RE = re.compile(
    r"\b(?:open|khulo|kholo|koro|kor|chalao|launch|search|play|chalu)\s*na(?:h)?\b"
)
_BANGLA_NEGATED_RE = re.compile(
    r"(?:খোলো|খুলো|খুলে\s+দাও|চালাও|বাজাও|খোঁজো|খুঁজো|করো|ওপেন\s+করো|ওপেন\s+কর)"
    r"[^।.!?]{0,24}(?:না|নাই|নয়)(?![\w])"
)
_BANGLA_NEGATED_PREFIX_RE = re.compile(r"(?:না|নয়)\s*(?:খোলো|খুলো|চালাও|ওপেন)")

_PC_APP_HINT_RE = re.compile(
    r"\b(?:app|apps|application|browser|computer|pc|desktop|laptop|website|site|url|"
    r"tab|window|screen|whatsapp|facebook|youtube|spotify|instagram|tiktok|google|"
    r"github|gmail|chrome|edge|firefox|notepad|calculator|terminal|powershell|"
    r"explorer|file\s+manager|this\s+pc|my\s+computer|"
    r"zoom|telegram|discord|slack|netflix|linkedin|twitter)\b|"
    r"(?:অ্যাপ|ব্রাউজার|ফাইল\s*ম্যানেজার|ডেস্কটপ)"
)
_PC_ACTION_HINT_RE = re.compile(
    r"\b(?:open|oprn|opan|opn|launch|start|run|play|search|send|message|text|download|visit|"
    r"browse|chalao|bajao|khulo|kholo|koro|kor|chalu)\b|"
    r"(?:পাঠাও|পাঠিয়ে\s+দাও|মেসেজ|লিখে\s+দাও|খোলো|খুলো|খুলে\s+দাও|চালাও|চালু|স্টার্ট|বাজাও|খোঁজো|খুঁজো|করো)"
)
_PC_URL_RE = re.compile(r"(?:https?://|www\.)\S+|[\w-]+\.(?:com|org|io|net|dev)\b")
_BANGLA_OPEN_RE = re.compile(
    r"(?:খোলো|খুলো|খুলে\s+দাও|চালাও|চালু\s+করো|চালু\s+করে\s+দাও|চালিয়ে\s+দাও|"
    r"স্টার্ট\s+করো|ওপেন\s+করো|ওপেন\s+কর|বাজাও|খোঁজো|খুঁজো)"
)
_PC_REQUEST_PREFIX = (
    r"(?:please|kindly|now|ok|okay|hey|nexora|jarvis|can\s+you|could\s+you|"
    r"would\s+you|will\s+you|আমাকে|প্লিজ|দয়া\s+করে)"
)


def _prepare(message: str) -> str:
    """NFC-normalize, drop zero-width joiners, and canonicalize apostrophes."""
    text = unicodedata.normalize("NFC", message or "")
    text = _ZERO_WIDTH.sub("", text)
    return text.translate(_APOSTROPHES)


def _clean(message: str) -> str:
    return " ".join(_prepare(message).strip().lower().split()).strip(" .!?")


def _fold_aliases(cleaned: str) -> str:
    text = cleaned
    for pattern, replacement in _ALIAS_FOLDS:
        text = pattern.sub(replacement, text)
    return " ".join(text.split())


def _is_informational(cleaned: str) -> bool:
    return bool(_INFORMATIONAL_RE.match(cleaned))


def _is_negated(cleaned: str) -> bool:
    return bool(
        _NEGATED_RE.search(cleaned)
        or _NEGATED_SUFFIX_RE.search(cleaned)
        or _NEGATED_ROMAN_SUFFIX_RE.search(cleaned)
        or _BANGLA_NEGATED_RE.search(cleaned)
        or _BANGLA_NEGATED_PREFIX_RE.search(cleaned)
    )


def _wants_web_target(cleaned: str) -> bool:
    """True only for an explicit web/browser phrasing (desktop is the default)."""
    return bool(_WEB_TARGET_RE.search(cleaned))


def _youtube_query(original: str) -> str:
    words = re.findall(r"[^\s,.!?]+", original)
    kept = [w for w in words if w.lower().strip(".,!?") not in _YOUTUBE_FILLER]
    return " ".join(kept).strip()


_WA_MSG_NOUNS = r"(?:message|msg|sms|masses|massage)"
_WA_SEND_VERBS = r"(?:send|give|tell|write|pathao|dao|পাঠাও|পাঠিয়ে\s+দাও)"


def _clean_wa_contact(raw: str) -> str:
    contact = (raw or "").strip(" ,.!?")
    previous: str | None = None
    while previous != contact:
        previous = contact
        contact = re.sub(
            r"^(open|kore|koro|kor|e|te|ke)\s+", "", contact, flags=re.IGNORECASE
        ).strip(" ,.!?")
    contact = re.sub(
        r"\s+(?:on\s+whatsapp|koro|kor|dao|pathao|chalu\s+koro|send)\s*$",
        "",
        contact,
        flags=re.IGNORECASE,
    ).strip(" ,.!?")
    return contact


def _clean_wa_message(raw: str) -> str:
    message = (raw or "").strip(" ,.!?")
    message = re.sub(
        r"\s+(?:dao|pathao|send|পাঠাও|পাঠিয়ে\s+দাও)\s*$",
        "",
        message,
        flags=re.IGNORECASE,
    ).strip(" ,.!?")
    # STT often renders the word "message" as masses/msg/sms after the real
    # text ("give hello masses to mahi") — drop that trailing token only.
    message = re.sub(
        r"\s+(?:masses|massage|msg|sms)\s*$", "", message, flags=re.IGNORECASE
    ).strip(" ,.!?")
    return message


def _wa_message_action(contact: str, message: str) -> FastPathAction | None:
    if (
        contact
        and message
        and len(contact) <= 80
        and len(message) <= 2000
        and contact.lower() not in _YOUTUBE_FILLER
    ):
        return FastPathAction(
            tool="computer.whatsapp_message",
            args={"contact": contact, "message": message},
            kind="proposal",
            intent="whatsapp_message",
        )
    return None


def _detect_whatsapp_call(folded: str) -> FastPathAction | None:
    """Compound call actions must win over plain open_app("whatsapp")."""
    if "whatsapp" not in folded or not re.search(r"\bcall\b|\bphon", folded, re.IGNORECASE):
        return None
    mode = "video" if "video" in folded.lower() else "voice"
    patterns = [
        # "whatsapp call <contact>" / "call <contact> on whatsapp"
        r"\b(?:video\s+)?call\s+(.+?)\s*$",
        # "whatsapp e <contact> ke call koro"
        r"whatsapp\b.*?\b(.+?)\s+ke\s+(?:video\s+)?call"
        r"(?:\s+(?:koro|kor|dao|chalu\s+koro))?\s*$",
    ]
    for pattern in patterns:
        match = re.search(pattern, folded, flags=re.IGNORECASE)
        if not match:
            continue
        contact = _clean_wa_contact(match.group(1))
        if contact and len(contact) <= 80 and contact.lower() not in _YOUTUBE_FILLER:
            return FastPathAction(
                tool="computer.whatsapp_call",
                args={"contact": contact, "mode": mode},
                kind="proposal",
                intent="whatsapp_call",
            )
    return None


def _detect_whatsapp_message(folded: str) -> FastPathAction | None:
    # Compound actions are matched FIRST (before any plain open_app path in
    # detect_fast_path), so "open my WhatsApp and give hi message mahi
    # Bhaiya" sends the message instead of merely opening WhatsApp.
    # English: "send/give <message> to <contact> on whatsapp"
    match = re.search(
        r"(?:send|give|tell|write)\s+(.+?)\s+to\s+(.+?)(?:\s+on\s+whatsapp)?\s*$",
        folded,
        flags=re.IGNORECASE,
    )
    if match and "whatsapp" in folded:
        message = _clean_wa_message(match.group(1))
        contact: str = _clean_wa_contact(match.group(2))
        if contact and message and len(contact) <= 80 and len(message) <= 2000:
            return FastPathAction(
                tool="computer.whatsapp_message",
                args={"contact": contact, "message": message},
                kind="proposal",
                intent="whatsapp_message",
            )
    # Compound: "open my WhatsApp and give hi message mahi Bhaiya" (also STT
    # variants msg/sms/masses): <verb> <message> <noun> <contact>.
    match = re.search(
        rf"whatsapp\b\s*(?:and\s+)?{_WA_SEND_VERBS}\s+(.+?)\s+{_WA_MSG_NOUNS}"
        rf"\s+(?:to\s+)?(.+?)\s*$",
        folded,
        flags=re.IGNORECASE,
    )
    if match:
        action = _wa_message_action(
            _clean_wa_contact(match.group(2)), _clean_wa_message(match.group(1))
        )
        if action is not None:
            return action
    # Banglish/Bangla: "whatsapp e <contact> ke <message> dao/pathao"
    match = re.search(
        r"whatsapp\b.*?\b([A-Za-z\u0980-\u09FF][\w\u0980-\u09FF .-]{0,60}?)"
        r"\s+(?:ke|কে)\s+(.+?)(?:\s+(?:dao|pathao|send|পাঠাও|পাঠিয়ে\s+দাও))?\s*$",
        folded,
        flags=re.IGNORECASE,
    )
    if match:
        contact = match.group(1).strip(" ,.!?")
        # Strip leading filler verbs that precede the contact name.
        previous: str | None = None
        while previous != contact:
            previous = contact
            contact = re.sub(
                r"^(open|kore|koro|kor|e|te)\s+", "", contact, flags=re.IGNORECASE
            ).strip()
        message = match.group(2).strip()
        if (
            contact
            and message
            and len(contact) <= 80
            and len(message) <= 2000
            and contact.lower() not in _YOUTUBE_FILLER
        ):
            return FastPathAction(
                tool="computer.whatsapp_message",
                args={"contact": contact, "message": message},
                kind="proposal",
                intent="whatsapp_message",
            )
    # Bangla attached postposition: "whatsapp রহিমকে হ্যালো পাঠাও"
    match = re.search(
        r"whatsapp\b.*?([\w\u0980-\u09FF .-]{1,60})\s*কে\s+(.+?)"
        r"(?:\s+(?:পাঠাও|পাঠিয়ে\s+দাও|dao|pathao|send))?\s*$",
        folded,
        flags=re.IGNORECASE,
    )
    if match:
        contact = match.group(1).strip(" ,.!?")
        previous = None
        while previous != contact:
            previous = contact
            contact = re.sub(
                r"^(open|kore|koro|kor|e|te)\s+", "", contact, flags=re.IGNORECASE
            ).strip()
        message = match.group(2).strip()
        if (
            contact
            and message
            and len(contact) <= 80
            and len(message) <= 2000
            and contact.lower() not in _YOUTUBE_FILLER
        ):
            return FastPathAction(
                tool="computer.whatsapp_message",
                args={"contact": contact, "message": message},
                kind="proposal",
                intent="whatsapp_message",
            )
    # Generic noun form: "whatsapp <message> message <contact>" (STT variants
    # msg/sms/masses included via _WA_MSG_NOUNS). Runs last so the ke-forms
    # above keep priority.
    match = re.search(
        rf"whatsapp\b\s*(?:and\s+)?(.+?)\s+{_WA_MSG_NOUNS}\s+(?:to\s+)?(.+?)\s*$",
        folded,
        flags=re.IGNORECASE,
    )
    if match:
        action = _wa_message_action(
            _clean_wa_contact(match.group(2)), _clean_wa_message(match.group(1))
        )
        if action is not None:
            return action
    return None


def _detect_in_app_action(folded: str) -> FastPathAction | None:
    """Foreground-app commands: media, scroll, click, type, tab keys.

    These target whatever Windows app is currently in front (the agent
    resolves the foreground window at execution time). Anchored, short
    voice phrasings only — prose and questions never match here (the
    informational/negation guards already ran in detect_fast_path).
    """
    text = folded.strip()
    # Media transport on the foreground app / system media session.
    if re.search(r"\bvolume\s+up\b", text) or re.fullmatch(r"(?:volume\s+)?louder", text):
        return FastPathAction(
            tool="computer.media_control", args={"action": "volume_up"},
            kind="tool", intent="media_volume_up",
        )
    if re.search(r"\bvolume\s+down\b", text) or re.fullmatch(r"(?:volume\s+)?quieter|softer", text):
        return FastPathAction(
            tool="computer.media_control", args={"action": "volume_down"},
            kind="tool", intent="media_volume_down",
        )
    mute_re = r"(?:please\s+)?(?:mute|unmute|silent)(?:\s+(?:the\s+)?(?:sound|audio))?"
    if re.fullmatch(mute_re, text):
        return FastPathAction(
            tool="computer.media_control", args={"action": "mute"},
            kind="tool", intent="media_mute",
        )
    if re.search(r"\b(?:next|skip)\s+(?:song|track|video)\b", text) or text in {
        "next", "skip this", "next song", "next track",
    }:
        return FastPathAction(
            tool="computer.media_control", args={"action": "next"},
            kind="tool", intent="media_next",
        )
    if re.search(r"\bprevious\s+(?:song|track|video)\b", text) or text in {
        "previous", "previous song", "previous track",
    }:
        return FastPathAction(
            tool="computer.media_control", args={"action": "previous"},
            kind="tool", intent="media_previous",
        )
    if re.fullmatch(
        r"(?:please\s+)?(?:pause|play|resume|stop\s+the\s+(?:video|music|song))"
        r"(?:\s+(?:the\s+)?(?:video|music|song|audio|youtube))?",
        text,
    ):
        return FastPathAction(
            tool="computer.media_control", args={"action": "play_pause"},
            kind="tool", intent="media_play_pause",
        )
    # Scrolling the foreground app.
    if re.fullmatch(r"(?:please\s+)?scroll(?:\s+(?:down|up|please))?\s*", text) or (
        "scroll down" in text or "scroll up" in text
    ):
        down = "scroll up" not in text
        return FastPathAction(
            tool="computer.scroll", args={"dy": -600 if down else 600},
            kind="tool", intent="scroll_down" if down else "scroll_up",
        )
    # Tab/window keys on the foreground app.
    if re.search(r"\bclose\s+(?:this\s+)?tab\b", text) or text in {"close tab", "close this tab"}:
        return FastPathAction(
            tool="computer.press_keys", args={"keys": "^w"},
            kind="tool", intent="close_tab",
        )
    if text in {"new tab", "open new tab", "open a new tab"}:
        return FastPathAction(
            tool="computer.press_keys", args={"keys": "^t"},
            kind="tool", intent="new_tab",
        )
    # Click a labelled control in the foreground window (UI Automation).
    match = re.match(r"(?:please\s+)?click\s+(?:on\s+)?(?:the\s+)?(.+?)\s*$", text)
    if not match:
        match = re.match(r"(?:please\s+)?press\s+(?:the\s+)?(.+?)\s+button\s*$", text)
    if match:
        label = re.sub(r"\s+(?:button|please)\s*$", "", match.group(1)).strip(" .!?")
        if label and len(label) <= 80:
            return FastPathAction(
                tool="computer.ui_click", args={"label": label},
                kind="tool", intent="ui_click",
            )
    # Type free text into the foreground window (approval-gated L2 tool;
    # autonomous mode executes it directly via the orchestrator rewrite).
    # Only the literal "type" verb: "write a poem..." is general chat and
    # must stay on the conversational lane (the planner handles free-form
    # "write <text> in this app" requests with foreground context).
    match = re.match(
        r"(?:please\s+)?type\s+(.+?)(?:\s+in\s+(?:this|the)\s+"
        r"(?:app|window|chat|box))?\s*$",
        text,
    )
    if match:
        typed = match.group(1).strip(" .!?")
        if typed and len(typed) <= 2000:
            return FastPathAction(
                tool="computer.type_foreground", args={"text": typed},
                kind="proposal", intent="type_foreground",
            )
    return None


def _detect_youtube(original: str, folded: str) -> FastPathAction | None:
    if "youtube" not in folded:
        return None
    wants_search = any(
        word in folded
        for word in ("search", "play", "chalao", "bajao", "খুঁজ", "চালা", "বাজা", "song", "গান")
    )
    wants_open = bool(re.search(rf"(?<![\w]){_OPEN_VERBS}(?![\w])", folded)) or folded in (
        "youtube",
        "ইউটিউব",
    )
    if not wants_search and not wants_open:
        # Informational mentions ("tell me something about YouTube") are not commands.
        return None
    if wants_search:
        query = _youtube_query(original)
        if query:
            return FastPathAction(
                tool="computer.youtube_search",
                args={"query": query[:200]},
                kind="tool",
                intent="youtube_search",
            )
    if _wants_web_target(folded):
        return FastPathAction(
            tool="computer.open_url",
            args={"url": _WEB_URLS["youtube"]},
            kind="tool",
            intent="open_youtube_web",
        )
    # Desktop-first: the agent tries an installed YouTube/desktop app (PWA
    # shortcut/UWP) and falls back to the website only when none exists.
    return FastPathAction(
        tool="computer.open_app",
        args={"name": "youtube", "target": "desktop"},
        kind="tool",
        intent="open_youtube",
    )


def _detect_open_site(cleaned: str) -> FastPathAction | None:
    match = re.search(
        rf"(?<![\w]){_OPEN_VERBS}\s+([a-z0-9-]+\.(?:com|org|io|net|dev))(?![\w])",
        cleaned,
    )
    if match:
        return FastPathAction(
            tool="computer.open_url",
            args={"url": f"https://{match.group(1)}"},
            kind="tool",
            intent="open_site",
        )
    return None


def _detect_open_app(cleaned: str) -> FastPathAction | None:
    alias_pattern = "|".join(sorted((re.escape(a) for a in _APP_ALIASES), key=len, reverse=True))
    # Optional "desktop/app" suffix between alias and verb ("telegram desktop
    # khule dao") keeps flexible Bangla/Banglish word order working.
    suffix = r"(?:\s+(?:desktop|app|web(?:-?e)?|ডেস্কটপ|অ্যাপটা?))?"
    match = (
        re.search(
            rf"(?<![\w]){_OPEN_VERBS}{_FILLER}\s+({alias_pattern})(?![\w])",
            cleaned,
        )
        or re.search(
            rf"(?<![\w])({alias_pattern}){suffix}\s+{_OPEN_VERBS}(?![\w])", cleaned
        )
        or re.match(rf"^({alias_pattern})$", cleaned)
    )
    if not match:
        return None
    spoken = match.group(1)
    canonical = _APP_ALIASES[spoken]
    # Explicit web/browser phrasing skips the desktop app entirely.
    if _wants_web_target(cleaned) and canonical in _WEB_URLS:
        return FastPathAction(
            tool="computer.open_url",
            args={"url": _WEB_URLS[canonical]},
            kind="tool",
            intent=f"open_{canonical}_web",
        )
    # Desktop-first for app-like targets; pure websites stay browser opens.
    if canonical in _DESKTOP_FIRST_APPS:
        return FastPathAction(
            tool="computer.open_app",
            args={"name": canonical, "target": "desktop"},
            kind="tool",
            intent=f"open_{canonical.replace(' ', '_')}",
        )
    if canonical in _SITE_URLS:
        return FastPathAction(
            tool="computer.open_url",
            args={"url": _SITE_URLS[canonical]},
            kind="tool",
            intent=f"open_{canonical}",
        )
    return FastPathAction(
        tool="computer.open_app",
        args={"name": canonical, "target": "desktop"},
        kind="tool",
        intent=f"open_{canonical.replace(' ', '_')}",
    )


def _generic_app_name_ok(name: str) -> bool:
    """Guard for free-form app extraction: reject prose, not app names."""
    text = " ".join((name or "").split()).strip(" .!?")
    if not (2 <= len(text) <= 40):
        return False
    tokens = text.split()
    if len(tokens) > 5:
        return False
    if any(ch in text for ch in '/\\:*?"<>|;`$'):
        return False
    if "." in text and not re.fullmatch(r"[a-z0-9][a-z0-9 .-]*", text):
        return False
    stopwords = {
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
    }
    if tokens and tokens[0] in stopwords:
        return False
    if set(tokens) <= stopwords:
        return False
    question_starts = {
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
    }
    if tokens and tokens[0] in question_starts:
        return False
    return not any(token in {"and", "then"} for token in tokens)


def _strip_generic_leading_filler(name: str) -> str:
    tokens = name.split()
    filler = {"my", "the", "a", "an", "আমার", "আমাকে", "একটা", "একটু"}
    while tokens and tokens[0] in filler:
        tokens = tokens[1:]
    return " ".join(tokens)


def _detect_open_app_generic(cleaned: str) -> FastPathAction | None:
    """Dispatch ANY "open <app>" / "<app> open koro" phrasing dynamically.

    Runs only after the curated alias table missed, and only after the
    informational/negation guards in ``detect_fast_path`` have passed, so
    questions and negations never become app launches. The Local Agent
    resolves the name against actually-installed software (and fails
    honestly when nothing matches).
    """
    name: str | None = None
    verb_first = re.match(rf"^(?:{_OPEN_VERBS}){_FILLER}\s+(?P<name>.+?)$", cleaned)
    if verb_first:
        name = verb_first.group("name")
    else:
        alias_first = re.match(rf"^(?P<name>.+?)\s+(?:{_OPEN_VERBS})$", cleaned)
        if alias_first:
            name = alias_first.group("name")
    if not name:
        return None
    name = _strip_generic_leading_filler(name.strip(" .!?"))
    # Trailing politeness/urgency words are not part of the app name.
    name = re.sub(r"\s+(?:please|now|প্লিজ)\s*$", "", name).strip()
    if not _generic_app_name_ok(name):
        return None
    if _wants_web_target(cleaned):
        web_context_tokens = {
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
        }
        slug_tokens = [
            token for token in name.split() if token not in web_context_tokens
        ]
        slug = re.sub(r"[^a-z0-9]", "", "".join(slug_tokens))
        if len(slug) < 2:
            return None
        return FastPathAction(
            tool="computer.open_url",
            args={"url": f"https://www.{slug}.com"},
            kind="tool",
            intent=f"open_{slug}_web",
        )
    return FastPathAction(
        tool="computer.open_app",
        args={"name": name, "target": "desktop"},
        kind="tool",
        intent="open_" + re.sub(r"[^a-z0-9]+", "_", name).strip("_"),
    )


def detect_fast_path(message: str) -> FastPathAction | None:
    """Return a deterministic action for obvious PC commands, else None."""
    original = _prepare((message or "").strip())
    if not original or len(original) > 500:
        return None
    cleaned = _clean(original)
    if not cleaned:
        return None
    # Never dispatch negated requests. Informational guards run on the folded
    # text so "what's app development" stays a question while "whats app open
    # koro" (whatsapp = canonical alias) still dispatches.
    if _is_negated(cleaned):
        return None
    folded = _fold_aliases(cleaned)
    if _is_informational(folded):
        return None
    # Compound WhatsApp actions ALWAYS win over plain open_app("whatsapp").
    whatsapp_call = _detect_whatsapp_call(folded)
    if whatsapp_call is not None:
        return whatsapp_call
    whatsapp = _detect_whatsapp_message(folded)
    if whatsapp is not None:
        return whatsapp
    youtube = _detect_youtube(original, folded)
    if youtube is not None:
        return youtube
    site = _detect_open_site(folded)
    if site is not None:
        return site
    in_app = _detect_in_app_action(folded)
    if in_app is not None:
        return in_app
    known = _detect_open_app(folded)
    if known is not None:
        return known
    return _detect_open_app_generic(folded)


def has_pc_action_intent(message: str) -> bool:
    """Broad PC/app/URL/action detector used to keep turns off the tool-less lane.

    The deterministic fast-path only knows a fixed alias list. This guard is the
    safety net: when any phrasing plausibly asks to operate the owner's
    computer (open/launch/play/search/message + app/site hint, a URL, or a
    Bangla open verb), the turn must reach the tool planner instead of the
    one-pass conversational lane. False positives only cost latency, never
    permissions: the planner and L0-L5 approvals are unchanged.
    """
    cleaned = _clean(message)
    if not cleaned or len(cleaned) > 500:
        return False
    if _is_negated(cleaned):
        return False
    folded = _fold_aliases(cleaned)
    if _is_informational(folded):
        return False
    if detect_fast_path(message) is not None:
        return True
    if _PC_URL_RE.search(folded):
        return True
    if re.match(rf"^(?:{_PC_REQUEST_PREFIX}\s+)*(?:{_OPEN_VERBS})(?![\w])", folded):
        return True
    if _BANGLA_OPEN_RE.search(folded):
        return True
    return bool(_PC_APP_HINT_RE.search(folded) and _PC_ACTION_HINT_RE.search(folded))
