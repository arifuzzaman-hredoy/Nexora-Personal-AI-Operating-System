"""Jarvis daily briefing data: SOUL preset, headlines and today's tasks.

* SOUL is a user-sourced memory (category ``preferences``, kind
  ``preference``, stable ``source_id``) so updates snapshot through the
  normal memory invariants — no schema migration is required.
* Headlines come from free public RSS feeds (no API key, $0.00), cached in
  process for 15 minutes. In test mode a deterministic sample is returned so
  CI never depends on the network.
* Today tasks reuse the ``life.tasks`` owner-scoped rows with the same
  completion semantics as the productivity ``/today`` endpoint, plus
  overdue-open items flagged as such.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, cast

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import resolve_embedding_provider
from app.core.config import Settings
from app.core.errors import ValidationFailed
from app.core.logging import get_logger
from app.db.base import utcnow
from app.modules.life.models import Task
from app.modules.memory.models import MemoryItem
from app.modules.memory.service import MemoryService
from app.modules.users.models import User

logger = get_logger("nexora.ai.briefing")

SoulPersonality = Literal["friendly", "focused", "creative", "calm", "professional"]
SoulTone = Literal["warm", "formal", "casual", "direct", "playful"]
SoulLanguage = Literal["auto", "bn-BD", "en-US"]

PERSONALITIES: tuple[str, ...] = ("friendly", "focused", "creative", "calm", "professional")
TONES: tuple[str, ...] = ("warm", "formal", "casual", "direct", "playful")
LANGUAGES: tuple[str, ...] = ("auto", "bn-BD", "en-US")

DEFAULT_SOUL: dict[str, str] = {
    "personality": "friendly",
    "tone": "warm",
    "language": "auto",
}

_SOUL_SOURCE_ID = "soul-preset"
_COMPLETED_STATES = {"done", "completed", "cancelled", "canceled"}


@dataclass(frozen=True, slots=True)
class SoulPreset:
    personality: SoulPersonality
    tone: SoulTone
    language: SoulLanguage
    is_custom: bool = False
    updated_at: datetime | None = None


def _pick(value: Any, allowed: tuple[str, ...], default: str) -> str:
    return value if isinstance(value, str) and value in allowed else default


def _preset_from_item(item: MemoryItem | None) -> SoulPreset:
    if item is None:
        return SoulPreset(**DEFAULT_SOUL)  # type: ignore[arg-type]
    meta = item.metadata_ if isinstance(item.metadata_, dict) else {}
    personality = _pick(meta.get("personality"), PERSONALITIES, "")
    tone = _pick(meta.get("tone"), TONES, "")
    language = _pick(meta.get("language"), LANGUAGES, "")
    if not (personality and tone and language):
        # Fallback: recover the preset from the human-readable content.
        match = re.search(
            r"personality=(\w+);\s*tone=(\w+);\s*language=([\w-]+)",
            item.content or "",
        )
        if match:
            personality = personality or match.group(1)
            tone = tone or match.group(2)
            language = language or match.group(3)
    return SoulPreset(
        personality=cast(
            SoulPersonality,
            _pick(personality, PERSONALITIES, DEFAULT_SOUL["personality"]),
        ),
        tone=cast(SoulTone, _pick(tone, TONES, DEFAULT_SOUL["tone"])),
        language=cast(
            SoulLanguage, _pick(language, LANGUAGES, DEFAULT_SOUL["language"])
        ),
        is_custom=True,
        updated_at=item.updated_at,
    )


async def _find_soul_item(db: AsyncSession, user: User) -> MemoryItem | None:
    return await db.scalar(
        select(MemoryItem)
        .where(
            MemoryItem.user_id == user.id,
            MemoryItem.category == "preferences",
            MemoryItem.kind == "preference",
            MemoryItem.source_id == _SOUL_SOURCE_ID,
            MemoryItem.status == "active",
        )
        .order_by(MemoryItem.created_at.desc())
        .limit(1)
    )


async def get_soul_preset(db: AsyncSession, user: User) -> SoulPreset:
    return _preset_from_item(await _find_soul_item(db, user))


def _soul_content(preset: dict[str, str]) -> str:
    return (
        "NEXORA SOUL preset: "
        f"personality={preset['personality']}; "
        f"tone={preset['tone']}; "
        f"language={preset['language']}."
    )


async def set_soul_preset(
    db: AsyncSession,
    settings: Settings,
    user: User,
    *,
    personality: str,
    tone: str,
    language: str,
) -> SoulPreset:
    preset = {
        "personality": _pick(personality, PERSONALITIES, personality),
        "tone": _pick(tone, TONES, tone),
        "language": _pick(language, LANGUAGES, language),
    }
    if preset["personality"] not in PERSONALITIES:
        raise ValidationFailed("personality is not a supported SOUL preset")
    if preset["tone"] not in TONES:
        raise ValidationFailed("tone is not a supported SOUL tone")
    if preset["language"] not in LANGUAGES:
        raise ValidationFailed("language must be auto, bn-BD or en-US")

    provider = await resolve_embedding_provider(db, settings)
    service = MemoryService(db, user=user, settings=settings, provider=provider)
    metadata: dict[str, Any] = {"soul_preset": True, **preset}
    content = _soul_content(preset)
    existing = await _find_soul_item(db, user)
    if existing is not None:
        item = await service.update(existing.id, content=content, metadata=metadata)
    else:
        item = await service.create(
            category="preferences",
            content=content,
            kind="preference",
            source_type="user",
            source_id=_SOUL_SOURCE_ID,
            metadata=metadata,
        )
    return _preset_from_item(item)


# ---------------------------------------------------------------------------
# Headlines (free RSS, cached)
# ---------------------------------------------------------------------------

_HEADLINE_FEEDS: dict[str, tuple[tuple[str, str], ...]] = {
    "bn-BD": (("BBC Bangla", "https://feeds.bbci.co.uk/bengali/rss.xml"),),
    "en-US": (
        ("BBC News", "https://feeds.bbci.co.uk/news/rss.xml"),
        ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    ),
}
_HEADLINE_CACHE: dict[str, tuple[datetime, list[dict[str, Any]]]] = {}
_HEADLINE_TTL = timedelta(minutes=15)
_HEADLINE_LIMIT = 6


@dataclass(slots=True)
class HeadlinesResult:
    items: list[dict[str, Any]]
    generated_at: datetime
    cached: bool


def _parse_rss(xml_text: str, source: str, limit: int) -> list[dict[str, Any]]:
    # Feeds are fixed https URLs and ElementTree never resolves external
    # entities; the size cap bounds any entity-expansion cost regardless.
    if len(xml_text) > 2_000_000:
        return []
    try:
        root = ET.fromstring(xml_text)  # noqa: S314
    except ET.ParseError:
        return []
    items: list[dict[str, Any]] = []
    for node in root.iter("item"):
        title = (node.findtext("title") or "").strip()
        link = (node.findtext("link") or "").strip()
        if not link:
            guid = (node.findtext("guid") or "").strip()
            link = guid if guid.startswith(("http://", "https://")) else ""
        if not title:
            continue
        items.append(
            {
                "title": title,
                "url": link,
                "source": source,
                "published_at": (node.findtext("pubDate") or "").strip() or None,
            }
        )
        if len(items) >= limit:
            break
    return items


def _test_headlines(language: str) -> list[dict[str, Any]]:
    if language == "bn-BD":
        return [
            {
                "title": "পরীক্ষা মোড: আজকের প্রধান শিরোনাম",
                "url": "https://example.com/headline-1",
                "source": "Test feed",
                "published_at": None,
            },
            {
                "title": "পরীক্ষা মোড: দ্বিতীয় শিরোনাম",
                "url": "https://example.com/headline-2",
                "source": "Test feed",
                "published_at": None,
            },
        ]
    return [
        {
            "title": "Test mode: today's top headline",
            "url": "https://example.com/headline-1",
            "source": "Test feed",
            "published_at": None,
        },
        {
            "title": "Test mode: second headline",
            "url": "https://example.com/headline-2",
            "source": "Test feed",
            "published_at": None,
        },
    ]


async def get_headlines(settings: Settings, language: str) -> HeadlinesResult:
    if language not in LANGUAGES:
        raise ValidationFailed("language must be auto, bn-BD or en-US")
    effective = "bn-BD" if language == "bn-BD" else "en-US"
    now = utcnow()
    if settings.env == "test":
        return HeadlinesResult(items=_test_headlines(effective), generated_at=now, cached=False)

    cached = _HEADLINE_CACHE.get(effective)
    if cached is not None and now - cached[0] < _HEADLINE_TTL:
        return HeadlinesResult(items=cached[1], generated_at=cached[0], cached=True)

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(5.0, connect=3.0), follow_redirects=True
    ) as client:
        for source, url in _HEADLINE_FEEDS[effective]:
            try:
                response = await client.get(
                    url, headers={"User-Agent": "NEXORA/0.1 headlines (rss reader)"}
                )
                response.raise_for_status()
                fetched = _parse_rss(response.text, source, _HEADLINE_LIMIT)
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("headline_feed_failed", source=source, error=str(exc)[:120])
                continue
            for item in fetched:
                key = item["url"] or item["title"]
                if key in seen:
                    continue
                seen.add(key)
                items.append(item)
            if len(items) >= _HEADLINE_LIMIT:
                break
    items = items[:_HEADLINE_LIMIT]
    if items:
        _HEADLINE_CACHE[effective] = (now, items)
        return HeadlinesResult(items=items, generated_at=now, cached=False)
    if cached is not None:
        return HeadlinesResult(items=cached[1], generated_at=cached[0], cached=True)
    return HeadlinesResult(items=[], generated_at=now, cached=False)


# ---------------------------------------------------------------------------
# Today tasks
# ---------------------------------------------------------------------------


async def get_today_tasks(db: AsyncSession, user: User) -> list[dict[str, Any]]:
    now = utcnow().astimezone(UTC)
    day_start = datetime(now.year, now.month, now.day, tzinfo=UTC)
    day_end = day_start + timedelta(days=1)
    rows = list(
        (
            await db.scalars(
                select(Task)
                .where(Task.user_id == user.id, Task.status != "deleted")
                .order_by(Task.deadline.asc())
            )
        ).all()
    )
    result: list[dict[str, Any]] = []
    for task in rows:
        if task.status in _COMPLETED_STATES:
            continue
        due_today = task.deadline is not None and day_start <= task.deadline < day_end
        scheduled_today = (
            task.deadline is None
            and task.start_at is not None
            and day_start <= task.start_at < day_end
        )
        overdue = task.deadline is not None and task.deadline < day_start
        if not (due_today or scheduled_today or overdue):
            continue
        result.append(
            {
                "id": task.id,
                "title": task.title,
                "priority": task.priority or "medium",
                "status": task.status,
                "deadline": task.deadline or task.start_at,
                "overdue": overdue,
            }
        )
        if len(result) >= 20:
            break
    return result


__all__ = [
    "DEFAULT_SOUL",
    "LANGUAGES",
    "PERSONALITIES",
    "TONES",
    "HeadlinesResult",
    "SoulPreset",
    "get_headlines",
    "get_soul_preset",
    "get_today_tasks",
    "set_soul_preset",
]
