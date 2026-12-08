"""Phase 3 built-in tools.

The catalogue is deliberately small and honest: three read/preferences tools and
one conversation-management write. Domain packs (tasks, academics, memory, …)
arrive in later phases and plug into the same registry.
"""

from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, update

from app.ai.embeddings import resolve_embedding_provider
from app.ai.tools.base import ToolContext, ToolError
from app.core.authz import Level
from app.db.session import check_database
from app.modules.ai.models import Conversation
from app.modules.memory.search import search_memory
from app.modules.settings.models import UserSettings


class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _PreferencesArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: str | None = Field(default=None, pattern="^(system|light|dark)$")
    timezone: str | None = Field(default=None, max_length=64)
    locale: str | None = Field(default=None, max_length=16)
    units: str | None = Field(default=None, pattern="^(metric|imperial)$")
    week_start: int | None = Field(default=None, ge=0, le=6)

    @field_validator("timezone")
    @classmethod
    def _valid_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return value
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("unknown IANA timezone") from exc
        return value

    @field_validator("locale")
    @classmethod
    def _valid_locale(cls, value: str | None) -> str | None:
        if value is None:
            return value
        parts = value.replace("_", "-").split("-")
        if len(parts) != 2 or not all(part.isalpha() and 2 <= len(part) <= 3 for part in parts):
            raise ValueError("locale must look like en-US")
        return value

    def changes(self) -> dict[str, Any]:
        return {key: value for key, value in self.model_dump().items() if value is not None}


class _RenameArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def _clean(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("title must not be blank")
        return cleaned


async def system_health(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    ok, version, vector = await check_database()
    return {
        "database": {"status": "ok" if ok else "unavailable", "version": version},
        "pgvector": {"status": "ok" if vector else "missing", "version": vector},
    }


async def get_preferences(ctx: ToolContext, _args: BaseModel) -> dict[str, Any]:
    prefs = await ctx.db.get(UserSettings, ctx.user.id)
    if prefs is None:
        return {"theme": "system", "timezone": "UTC", "locale": "en-US", "units": "metric"}
    return {
        "theme": prefs.theme,
        "timezone": prefs.timezone,
        "locale": prefs.locale,
        "units": prefs.units,
        "week_start": prefs.week_start,
        "operating_mode": prefs.operating_mode,
        "autonomy_paused": prefs.autonomy_paused,
    }


async def update_preferences(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _PreferencesArgs.model_validate(raw.model_dump())
    changes = args.changes()
    if not changes:
        raise ToolError("TOOL_ARGUMENT_INVALID", "At least one preference must be provided")
    prefs = await ctx.db.get(UserSettings, ctx.user.id)
    if prefs is None:
        prefs = UserSettings(user_id=ctx.user.id)
        ctx.db.add(prefs)
        await ctx.db.flush()
    for key, value in changes.items():
        setattr(prefs, key, value)
    await ctx.db.flush()
    return {"updated": sorted(changes), "values": changes}


async def rename_conversation(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _RenameArgs.model_validate(raw.model_dump())
    if ctx.conversation_id is None:
        raise ToolError("CONVERSATION_REQUIRED", "This action needs an active conversation")
    result = await ctx.db.execute(
        update(Conversation)
        .where(
            Conversation.id == ctx.conversation_id,
            Conversation.user_id == ctx.user.id,
            Conversation.archived_at.is_(None),
        )
        .values(title=args.title, updated_at=func.now())
    )
    if not getattr(result, "rowcount", 0):
        raise ToolError("CONVERSATION_NOT_FOUND", "Conversation not found")
    return {"conversation_id": str(ctx.conversation_id), "title": args.title}


class _MemorySearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=512)
    category: str | None = Field(default=None, max_length=64)
    top_k: int = Field(default=5, ge=1, le=20)


async def memory_search_tool(ctx: ToolContext, raw: BaseModel) -> dict[str, Any]:
    args = _MemorySearchArgs.model_validate(raw.model_dump())
    provider = await resolve_embedding_provider(ctx.db, ctx.app_settings)
    results = await search_memory(
        ctx.db,
        user_id=ctx.user.id,
        query=args.query,
        provider=provider,
        settings=ctx.app_settings,
        category=args.category,
        include_sensitive=False,
        top_k=args.top_k,
    )
    return {
        "count": len(results),
        "items": [
            {
                "id": str(r.item.id),
                "category": r.item.category,
                "kind": r.item.kind,
                "content": r.item.content_redacted,
                "source_type": r.item.source_type,
                "source_ref": r.item.source_ref,
                "verification_status": r.item.verification_status,
                "confidence": float(r.item.confidence) if r.item.confidence is not None else None,
                "score": round(float(r.score), 4),
            }
            for r in results
        ],
    }


BUILTIN_TOOLS = (
    (
        "system.health",
        "system",
        "Report database and pgvector health.",
        Level.OBSERVE,
        EmptyArgs,
        system_health,
        False,
    ),
    (
        "settings.get",
        "settings",
        "Read the owner's preferences.",
        Level.OBSERVE,
        EmptyArgs,
        get_preferences,
        False,
    ),
    (
        "settings.update_preferences",
        "settings",
        "Update display preferences (theme, timezone, locale, units, week start). "
        "Never changes the operating mode or autonomy pause.",
        Level.EXECUTE_APPROVED,
        _PreferencesArgs,
        update_preferences,
        True,
    ),
    (
        "conversation.rename",
        "system",
        "Rename the current conversation.",
        Level.EXECUTE_APPROVED,
        _RenameArgs,
        rename_conversation,
        True,
    ),
    (
        "memory.search",
        "memory",
        "Search the owner's non-sensitive long-term memory with provenance.",
        Level.OBSERVE,
        _MemorySearchArgs,
        memory_search_tool,
        False,
    ),
)
