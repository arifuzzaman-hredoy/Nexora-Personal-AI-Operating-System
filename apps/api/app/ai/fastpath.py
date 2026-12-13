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
    "terminal": "terminal",
}

_SITE_URLS: dict[str, str] = {
    "facebook": "https://facebook.com",
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
    "instagram": "https://www.instagram.com",
    "tiktok": "https://www.tiktok.com",
}

_OPEN_VERBS = r"(?:open|khulo|kholo|koro|kor|chalao|launch|chalu\s+kor)"
_YOUTUBE_FILLER = {
    "youtube",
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
}


def _clean(message: str) -> str:
    return " ".join((message or "").strip().lower().split()).strip(" .!?")


def _youtube_query(original: str) -> str:
    words = re.findall(r"[^\s,.!?]+", original)
    kept = [w for w in words if w.lower().strip(".,!?") not in _YOUTUBE_FILLER]
    return " ".join(kept).strip()


def _detect_whatsapp_message(original: str, cleaned: str) -> FastPathAction | None:
    # English: "send <message> to <contact> on whatsapp"
    match = re.search(
        r"send\s+(.+?)\s+to\s+(.+?)(?:\s+on\s+whatsapp)?\s*$",
        original,
        flags=re.IGNORECASE,
    )
    if match and "whatsapp" in cleaned:
        message = match.group(1).strip()
        contact: str = match.group(2).strip()
        if contact and message and len(contact) <= 80 and len(message) <= 2000:
            return FastPathAction(
                tool="computer.whatsapp_message",
                args={"contact": contact, "message": message},
                kind="proposal",
                intent="whatsapp_message",
            )
    # Banglish: "whatsapp open kore <contact> ke <message> dao/pathao"
    match = re.search(
        r"whats?app\b.*?\b([A-Za-z\u0980-\u09FF][\w .-]{0,60}?)"
        r"\s+ke\s+(.+?)(?:\s+(?:dao|pathao|send|likhe\s+dao))?\s*$",
        original,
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
    return None


def _detect_youtube(original: str, cleaned: str) -> FastPathAction | None:
    if "youtube" not in cleaned and "ইউটিউব" not in cleaned:
        return None
    wants_search = any(
        word in cleaned
        for word in ("search", "play", "chalao", "bajao", "খুঁজ", "চালা", "বাজা", "song", "গান")
    )
    wants_open = bool(re.search(rf"\b{_OPEN_VERBS}\b", cleaned)) or cleaned in (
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
    return FastPathAction(
        tool="computer.open_url",
        args={"url": _SITE_URLS["youtube"]},
        kind="tool",
        intent="open_youtube",
    )


def _detect_open_site(cleaned: str) -> FastPathAction | None:
    match = re.search(rf"\b{_OPEN_VERBS}\s+([a-z0-9-]+\.(?:com|org|io|net|dev))\b", cleaned)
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
    filler = r"(?:\s+(?:now|my|please|the|a|an))*"
    match = re.search(rf"\b{_OPEN_VERBS}{filler}\s+({alias_pattern})\b", cleaned) or re.search(
        rf"\b({alias_pattern})\s+{_OPEN_VERBS}\b", cleaned
    ) or re.match(rf"^({alias_pattern})$", cleaned)
    if not match:
        return None
    spoken = match.group(1)
    canonical = _APP_ALIASES[spoken]
    if canonical in _SITE_URLS:
        return FastPathAction(
            tool="computer.open_url",
            args={"url": _SITE_URLS[canonical]},
            kind="tool",
            intent=f"open_{canonical}",
        )
    return FastPathAction(
        tool="computer.open_app",
        args={"name": canonical},
        kind="tool",
        intent=f"open_{canonical.replace(' ', '_')}",
    )


def detect_fast_path(message: str) -> FastPathAction | None:
    """Return a deterministic action for obvious PC commands, else None."""
    original = (message or "").strip()
    if not original or len(original) > 500:
        return None
    cleaned = _clean(original)
    if not cleaned:
        return None
    # Never dispatch informational or negated requests as PC commands.
    if re.match(
        r"^(tell me|what is|what's|explain|describe|who is|how does|bolo)\b", cleaned
    ):
        return None
    if re.search(
        r"\b(?:not|never|don't|dont)\b[^.]{0,40}\b(?:open|khulo|kholo|chalao|launch|search|play)\b",
        cleaned,
    ):
        return None
    whatsapp = _detect_whatsapp_message(original, cleaned)
    if whatsapp is not None:
        return whatsapp
    youtube = _detect_youtube(original, cleaned)
    if youtube is not None:
        return youtube
    site = _detect_open_site(cleaned)
    if site is not None:
        return site
    return _detect_open_app(cleaned)
