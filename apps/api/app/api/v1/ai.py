"""Chat streaming, conversations, runs, approvals, and AI configuration."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.cancel import active_runs
from app.ai.embeddings import (
    ALLOWED_EMBEDDING_MODELS,
    EMBEDDING_CONFIG_PROVIDER,
    read_embedding_config,
    resolve_embedding_provider,
)
from app.ai.orchestrator import Orchestrator
from app.ai.tools.base import ToolContext
from app.ai.tools.registry import tool_registry
from app.api.deps import (
    AppSettings,
    CsrfProtected,
    CurrentSession,
    CurrentUser,
    DbSession,
    audit_actor,
    session_rate_limit,
)
from app.api.schemas_ai import (
    ApprovalRequest,
    ChatStreamRequest,
    ConversationCreate,
    ConversationOut,
    EmbeddingConfigOut,
    EmbeddingConfigUpdate,
    EmbeddingModelOption,
    EmbeddingReembedOut,
    MessageOut,
    ModelOut,
    ModelUpdate,
    ProposalOut,
    ProviderOut,
    ProviderUpdate,
    RejectRequest,
    RunOut,
    RunStepOut,
    ToolOut,
    UsageDayOut,
    UsageResponse,
    UsageTotalsOut,
)
from app.core.authz import OperatingMode
from app.core.crypto import SecretBox, mask_secret
from app.core.errors import Conflict, NotFound, Unauthenticated, ValidationFailed
from app.core.logging import get_logger, redact
from app.db.base import utcnow
from app.modules.ai import conversations as conversation_service
from app.modules.ai import execution
from app.modules.ai import usage as usage_service
from app.modules.ai.models import AgentRun, AgentStep, AIModel, AIProvider, ToolDefinition
from app.modules.audit import service as audit
from app.modules.memory.models import EMBEDDING_DIMENSION, DocumentChunk, MemoryItem
from app.modules.sessions import service as session_service
from app.modules.settings.models import UserSettings
from app.modules.users.models import User

logger = get_logger("nexora.ai.api")

router = APIRouter(tags=["ai"])

ChatRateLimit = Annotated[None, Depends(session_rate_limit("chat", 20))]
ApprovalRateLimit = Annotated[None, Depends(session_rate_limit("approvals", 60))]
_TERMINAL_RUNS = {"completed", "failed", "cancelled"}


async def _prefs(db: AsyncSession, user: User) -> UserSettings:
    prefs = await db.get(UserSettings, user.id)
    if prefs is None:
        prefs = UserSettings(user_id=user.id)
        db.add(prefs)
        await db.flush()
    return prefs


def _sse(item: dict[str, Any]) -> str:
    payload = json.dumps(item["data"], ensure_ascii=False, default=str)
    return f"event: {item['event']}\ndata: {payload}\n\n"


async def _sse_stream(events: AsyncIterator[dict[str, Any]]) -> AsyncIterator[str]:
    try:
        async for item in events:
            yield _sse(item)
    except Exception:
        logger.exception("sse_stream_failed")
        yield _sse(
            {
                "event": "error",
                "data": {"code": "INTERNAL_ERROR", "message": "The stream failed."},
            }
        )


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------


@router.post("/chat/stream")
async def chat_stream(
    payload: ChatStreamRequest,
    db: DbSession,
    session: CurrentSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: ChatRateLimit,
) -> StreamingResponse:
    prefs = await _prefs(db, user)
    if payload.conversation_id is not None:
        conversation = await conversation_service.get_owned(
            db, user_id=user.id, conversation_id=payload.conversation_id
        )
        history_rows = await conversation_service.list_messages(
            db, conversation_id=conversation.id, limit=settings.ai_history_messages
        )
        history = [
            {"role": row.role, "content": row.content}
            for row in history_rows
            if row.role in {"user", "assistant"} and row.content
        ]
    else:
        title = " ".join(payload.message.split())[:60] or "New conversation"
        conversation = await conversation_service.create(
            db, user_id=user.id, title=title, mode=prefs.operating_mode
        )
        history = []

    await conversation_service.append_message(
        db,
        conversation_id=conversation.id,
        role="user",
        content=payload.message,
    )
    run = AgentRun(
        conversation_id=conversation.id,
        user_id=user.id,
        trigger="chat",
        mode=prefs.operating_mode,
        status="queued",
    )
    db.add(run)
    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.chat.start",
        outcome="allowed",
        target_type="conversation",
        target_id=str(conversation.id),
        level=0,
        run_id=str(run.id),
        meta={"run_id": str(run.id), "message_chars": len(payload.message)},
    )
    await db.commit()

    orchestrator = Orchestrator(
        db=db,
        user=user,
        app_settings=settings,
        user_settings=prefs,
        requested_model=payload.model,
    )
    events = orchestrator.stream(
        run=run,
        conversation=conversation,
        user_message=payload.message,
        history=history,
        cancel=None,
    )
    return StreamingResponse(
        _sse_stream(events),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    db: DbSession,
    user: CurrentUser,
    cursor: datetime | None = None,
    limit: int = Query(30, ge=1, le=100),
) -> list[ConversationOut]:
    rows = await conversation_service.list_for_user(
        db, user_id=user.id, cursor=cursor, limit=limit
    )
    return [ConversationOut.model_validate(row) for row in rows]


@router.post(
    "/conversations", response_model=ConversationOut, status_code=status.HTTP_201_CREATED
)
async def create_conversation(
    payload: ConversationCreate,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> ConversationOut:
    prefs = await _prefs(db, user)
    conversation = await conversation_service.create(
        db,
        user_id=user.id,
        title=payload.title or "New conversation",
        mode=prefs.operating_mode,
    )
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.conversation.created",
        outcome="allowed",
        target_type="conversation",
        target_id=str(conversation.id),
    )
    await db.commit()
    return ConversationOut.model_validate(conversation)


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
async def get_conversation(
    conversation_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> ConversationOut:
    conversation = await conversation_service.get_owned(
        db, user_id=user.id, conversation_id=conversation_id
    )
    return ConversationOut.model_validate(conversation)


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
async def list_messages(
    conversation_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    limit: int = Query(100, ge=1, le=500),
) -> list[MessageOut]:
    await conversation_service.get_owned(db, user_id=user.id, conversation_id=conversation_id)
    rows = await conversation_service.list_messages(
        db, conversation_id=conversation_id, limit=limit
    )
    return [MessageOut.model_validate(row) for row in rows]


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def archive_conversation(
    conversation_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> Response:
    conversation = await conversation_service.archive(
        db, user_id=user.id, conversation_id=conversation_id
    )
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.conversation.archived",
        outcome="allowed",
        target_type="conversation",
        target_id=str(conversation.id),
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


async def _owned_run(db: AsyncSession, user: User, run_id: uuid.UUID) -> AgentRun:
    run = await db.get(AgentRun, run_id)
    if run is None or run.user_id != user.id:
        raise NotFound("Run not found")
    return run


@router.get("/runs/{run_id}", response_model=RunOut)
async def get_run(run_id: uuid.UUID, db: DbSession, user: CurrentUser) -> RunOut:
    run = await _owned_run(db, user, run_id)
    steps = await db.scalars(
        select(AgentStep).where(AgentStep.run_id == run.id).order_by(AgentStep.seq)
    )
    body = RunOut.model_validate(run)
    body.steps = [RunStepOut.model_validate(step) for step in steps.all()]
    return body


@router.post("/runs/{run_id}/cancel")
async def cancel_run(
    run_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    run = await _owned_run(db, user, run_id)
    if run.status in _TERMINAL_RUNS:
        raise Conflict("Run already finished", code="RUN_FINISHED")
    signal_was_watched = active_runs.cancel(run.id)
    if not signal_was_watched:
        run.status = "cancelled"
        run.finished_at = utcnow()
    await db.commit()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.run.cancelled",
        outcome="allowed",
        target_type="run",
        target_id=str(run.id),
        level=0,
        run_id=str(run.id),
        meta={"active": signal_was_watched},
    )
    await db.commit()
    return {"run_id": str(run.id), "status": "cancelled", "active": signal_was_watched}


# ---------------------------------------------------------------------------
# Approvals
# ---------------------------------------------------------------------------


@router.get("/approvals", response_model=list[ProposalOut])
async def list_approvals(db: DbSession, user: CurrentUser) -> list[ProposalOut]:
    rows = await execution.list_pending(db, user_id=user.id)
    await db.commit()
    return [ProposalOut.model_validate(row) for row in rows]


@router.post(
    "/approvals/{proposal_id}/approve", response_model=ProposalOut
)
async def approve_proposal(
    proposal_id: uuid.UUID,
    payload: ApprovalRequest,
    db: DbSession,
    session: CurrentSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: ApprovalRateLimit,
    reauth_token: Annotated[str | None, Header(alias="X-Reauth-Token")] = None,
) -> ProposalOut:
    if not session_service.reauth_valid(session, reauth_token):
        raise Unauthenticated(
            "Re-authentication required to approve this action", code="REAUTH_REQUIRED"
        )
    prefs = await _prefs(db, user)
    proposal = await execution.approve(
        db,
        user_id=user.id,
        proposal_id=proposal_id,
        reauth_used=True,
        note=payload.note,
    )
    # Single-use grant: consumed even when the tool itself fails.
    session.reauth_token_hash = None
    session.reauth_expires_at = None
    ctx = ToolContext(
        db=db,
        user=user,
        app_settings=settings,
        mode=OperatingMode(prefs.operating_mode),
        autonomy_paused=prefs.autonomy_paused,
        run_id=proposal.run_id,
        conversation_id=proposal.conversation_id,
    )
    proposal = await execution.execute_approved(db, ctx=ctx, proposal=proposal)
    await db.commit()
    return ProposalOut.model_validate(proposal)


@router.post("/approvals/{proposal_id}/reject", response_model=ProposalOut)
async def reject_proposal(
    proposal_id: uuid.UUID,
    payload: RejectRequest,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> ProposalOut:
    proposal = await execution.reject(
        db,
        user_id=user.id,
        proposal_id=proposal_id,
        note=payload.reason,
    )
    await db.commit()
    return ProposalOut.model_validate(proposal)


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------

_ALLOWED_PROVIDERS = {"openai", "anthropic", "openai_compatible", "fake"}


def _key_box(settings: AppSettings) -> SecretBox:
    return SecretBox.from_base64(settings.master_key.get_secret_value(), "ai_provider")


async def _provider_out(db: AsyncSession, row: AIProvider, settings: AppSettings) -> ProviderOut:
    hint: str | None = None
    if row.api_key_enc:
        try:
            hint = mask_secret(
                _key_box(settings).decrypt_text(
                    row.api_key_enc, associated_data=row.name.encode("utf-8")
                )
            )
        except Exception:
            hint = "••••"
    count = await db.scalar(
        select(func.count()).select_from(AIModel).where(AIModel.provider_name == row.name)
    )
    return ProviderOut(
        name=row.name,
        configured=row.api_key_enc is not None or row.name == "fake",
        is_enabled=row.is_enabled,
        base_url=row.base_url,
        health_status=row.health_status,
        last_checked_at=row.last_checked_at,
        key_hint=hint,
        model_count=int(count or 0),
    )


@router.get("/ai/providers", response_model=list[ProviderOut])
async def list_providers(
    db: DbSession, user: CurrentUser, settings: AppSettings
) -> list[ProviderOut]:
    rows = await db.scalars(
        select(AIProvider)
        .where(AIProvider.name.in_(_ALLOWED_PROVIDERS))
        .order_by(AIProvider.name)
    )
    return [await _provider_out(db, row, settings) for row in rows.all()]


@router.put("/ai/providers/{name}", response_model=ProviderOut)
async def update_provider(
    name: str,
    payload: ProviderUpdate,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> ProviderOut:
    if name not in _ALLOWED_PROVIDERS:
        raise NotFound("Unknown provider")
    if name == "fake":
        raise Conflict("The fake provider is managed by the environment", code="PROVIDER_MANAGED")
    row = await db.get(AIProvider, name)
    if row is None:
        row = AIProvider(name=name)
        db.add(row)
        await db.flush()

    key_changed = False
    if payload.api_key is not None:
        if payload.api_key == "":
            row.api_key_enc = None
            row.is_enabled = False
        else:
            row.api_key_enc = _key_box(settings).encrypt_text(
                payload.api_key, associated_data=name.encode("utf-8")
            )
            row.health_status = "unknown"
            key_changed = True
            if payload.is_enabled is None:
                row.is_enabled = True
    if payload.base_url is not None:
        row.base_url = payload.base_url or None
    if payload.is_enabled is not None:
        if payload.is_enabled and row.api_key_enc is None and name != "fake":
            raise ValidationFailed("An API key is required before enabling a provider")
        row.is_enabled = payload.is_enabled
    if row.is_enabled and name == "openai_compatible" and not row.base_url:
        raise ValidationFailed("openai_compatible requires a base URL")
    await db.flush()

    from app.ai.catalog import sync_catalog

    if row.is_enabled:
        await sync_catalog(db, name)
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.provider.updated",
        outcome="allowed",
        target_type="ai_provider",
        target_id=name,
        level=3,
        meta={"enabled": row.is_enabled, "key_changed": key_changed},
    )
    await db.commit()
    return await _provider_out(db, row, settings)


@router.delete("/ai/providers/{name}", response_model=ProviderOut)
async def remove_provider_key(
    name: str,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> ProviderOut:
    if name not in _ALLOWED_PROVIDERS:
        raise NotFound("Unknown provider")
    if name == "fake":
        raise Conflict("The fake provider is managed by the environment", code="PROVIDER_MANAGED")
    row = await db.get(AIProvider, name)
    if row is None:
        raise NotFound("Unknown provider")
    row.api_key_enc = None
    row.is_enabled = False
    row.health_status = "unknown"
    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.provider.key_removed",
        outcome="allowed",
        target_type="ai_provider",
        target_id=name,
        level=3,
    )
    await db.commit()
    return await _provider_out(db, row, settings)


# ---------------------------------------------------------------------------
# Models, tools, usage
# ---------------------------------------------------------------------------


@router.get("/ai/models", response_model=list[ModelOut])
async def list_models(db: DbSession, user: CurrentUser) -> list[ModelOut]:
    rows = await db.scalars(
        select(AIModel).order_by(AIModel.provider_name, AIModel.model_id)
    )
    return [ModelOut.model_validate(row) for row in rows.all()]


@router.patch("/ai/models/{model_id}", response_model=ModelOut)
async def update_model(
    model_id: uuid.UUID,
    payload: ModelUpdate,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> ModelOut:
    row = await db.get(AIModel, model_id)
    if row is None:
        raise NotFound("Model not found")
    changes: list[str] = []
    if payload.input_cost_per_mtok is not None:
        row.input_cost_per_mtok = Decimal(str(payload.input_cost_per_mtok))
        changes.append("input_cost_per_mtok")
    if payload.output_cost_per_mtok is not None:
        row.output_cost_per_mtok = Decimal(str(payload.output_cost_per_mtok))
        changes.append("output_cost_per_mtok")
    if payload.tier is not None:
        row.tier = payload.tier
        changes.append("tier")
    if payload.is_enabled is not None:
        row.is_enabled = payload.is_enabled
        changes.append("is_enabled")
    if payload.is_default is not None:
        row.is_default = payload.is_default
        changes.append("is_default")
        if payload.is_default:
            await db.execute(
                update(AIModel)
                .where(
                    AIModel.provider_name == row.provider_name,
                    AIModel.id != row.id,
                )
                .values(is_default=False)
            )
    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.model.updated",
        outcome="allowed",
        target_type="ai_model",
        target_id=str(row.id),
        level=2,
        meta={"fields": changes, "model": row.qualified_name},
    )
    await db.commit()
    return ModelOut.model_validate(row)


@router.get("/ai/tools", response_model=list[ToolOut])
async def list_tools(db: DbSession, user: CurrentUser) -> list[ToolOut]:
    await tool_registry.sync_catalog(db)
    await db.commit()
    rows = {
        row.name: row
        for row in (
            await db.scalars(select(ToolDefinition).order_by(ToolDefinition.name))
        ).all()
    }
    result: list[ToolOut] = []
    for spec in tool_registry.all():
        row = rows.get(spec.name)
        result.append(
            ToolOut(
                name=spec.name,
                pack=spec.pack,
                description=spec.description,
                level=int(spec.level),
                mutating=spec.mutating,
                requires_approval=spec.requires_approval,
                is_enabled=True if row is None else row.is_enabled,
                input_schema=spec.json_schema(),
            )
        )
    return result


@router.get("/ai/usage", response_model=UsageResponse)
async def get_usage(
    db: DbSession, user: CurrentUser, settings: AppSettings
) -> UsageResponse:
    rows = await usage_service.list_daily(db, user_id=user.id, limit=30)
    daily = [
        UsageDayOut(
            day=row.day,
            calls=row.calls,
            prompt_tokens=row.prompt_tokens,
            completion_tokens=row.completion_tokens,
            cost_usd=float(row.cost_usd),
        )
        for row in rows
    ]
    totals = UsageTotalsOut(
        calls=sum(item.calls for item in daily),
        prompt_tokens=sum(item.prompt_tokens for item in daily),
        completion_tokens=sum(item.completion_tokens for item in daily),
        cost_usd=round(sum(item.cost_usd for item in daily), 6),
    )
    today_row = await usage_service.day_totals(db, user_id=user.id)
    today = UsageDayOut(
        day=usage_service.utc_day(),
        calls=today_row.calls if today_row else 0,
        prompt_tokens=today_row.prompt_tokens if today_row else 0,
        completion_tokens=today_row.completion_tokens if today_row else 0,
        cost_usd=float(today_row.cost_usd) if today_row else 0.0,
    )
    return UsageResponse(
        today=today,
        last_30_days=daily,
        totals_30_days=totals,
        daily_budget_usd=settings.ai_daily_budget_usd,
        run_budget_usd=settings.ai_run_budget_usd,
    )


# ---------------------------------------------------------------------------
# Embeddings configuration & safe re-embed
# ---------------------------------------------------------------------------


async def _embedding_config_out(db: AsyncSession, settings: AppSettings) -> EmbeddingConfigOut:
    config = await read_embedding_config(db, settings)
    openai_row = await db.get(AIProvider, "openai")
    openai_configured = openai_row is not None and openai_row.api_key_enc is not None
    options = [
        EmbeddingModelOption(
            provider=prov,
            model=model_name,
            dimension=config.dimension,
            requires_key=(prov != "fake"),
        )
        for prov, models in ALLOWED_EMBEDDING_MODELS.items()
        for model_name in models
    ]
    model_rows = (
        await db.execute(
            select(MemoryItem.embedding_model, func.count())
            .where(MemoryItem.status == "active")
            .group_by(MemoryItem.embedding_model)
        )
    ).all()
    indexed_counts: dict[str, int] = {
        (model_name or "unindexed"): int(count) for model_name, count in model_rows
    }
    return EmbeddingConfigOut(
        provider=config.provider,
        model=config.model,
        dimension=config.dimension,
        openai_configured=openai_configured,
        available_models=options,
        indexed_counts=indexed_counts,
    )


@router.get("/ai/embeddings", response_model=EmbeddingConfigOut)
async def get_embedding_config(
    db: DbSession, user: CurrentUser, settings: AppSettings
) -> EmbeddingConfigOut:
    return await _embedding_config_out(db, settings)


@router.put("/ai/embeddings", response_model=EmbeddingConfigOut)
async def update_embedding_config(
    payload: EmbeddingConfigUpdate,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> EmbeddingConfigOut:
    allowed = ALLOWED_EMBEDDING_MODELS.get(payload.provider, ())
    if payload.model not in allowed:
        raise ValidationFailed(
            f"Model {payload.model!r} is not valid for provider {payload.provider!r}"
        )
    if payload.provider == "openai":
        openai_row = await db.get(AIProvider, "openai")
        if openai_row is None or openai_row.api_key_enc is None:
            raise ValidationFailed(
                "Configure the OpenAI API key in Settings before selecting OpenAI embeddings"
            )

    row = await db.get(AIProvider, EMBEDDING_CONFIG_PROVIDER)
    if row is None:
        row = AIProvider(name=EMBEDDING_CONFIG_PROVIDER, is_enabled=False)
        db.add(row)
        await db.flush()
    row.is_enabled = False
    row.notes = json.dumps(
        {
            "provider": payload.provider,
            "model": payload.model,
            "dimension": settings.embedding_dimension,
        }
    )
    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.embedding.updated",
        outcome="allowed",
        target_type="ai_embedding",
        target_id=f"{payload.provider}:{payload.model}",
        level=2,
        meta={
            "provider": payload.provider,
            "model": payload.model,
            "dimension": settings.embedding_dimension,
        },
    )
    await db.commit()
    return await _embedding_config_out(db, settings)


@router.post("/ai/embeddings/reembed", response_model=EmbeddingReembedOut)
async def reembed_memories(
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> EmbeddingReembedOut:
    provider = await resolve_embedding_provider(db, settings)
    items = list(
        (
            await db.scalars(
                select(MemoryItem).where(
                    MemoryItem.user_id == user.id,
                    MemoryItem.status != "deleted",
                    (MemoryItem.embedding_model.is_(None))
                    | (MemoryItem.embedding_model != provider.model),
                )
            )
        ).all()
    )
    chunks = list(
        (
            await db.scalars(
                select(DocumentChunk).where(
                    DocumentChunk.user_id == user.id,
                    (DocumentChunk.embedding_model.is_(None))
                    | (DocumentChunk.embedding_model != provider.model),
                )
            )
        ).all()
    )

    if items:
        vectors = await provider.embed([redact(item.content_redacted) for item in items])
        if any(len(vec) != EMBEDDING_DIMENSION for vec in vectors):
            raise ValidationFailed("Embedding dimension mismatch during re-embed")
        for item, vec in zip(items, vectors, strict=True):
            item.embedding = vec
            item.embedding_model = provider.model
            item.embedding_dim = EMBEDDING_DIMENSION

    if chunks:
        chunk_vectors = await provider.embed([redact(chunk.content_redacted) for chunk in chunks])
        if any(len(vec) != EMBEDDING_DIMENSION for vec in chunk_vectors):
            raise ValidationFailed("Embedding dimension mismatch during chunk re-embed")
        for chunk, vec in zip(chunks, chunk_vectors, strict=True):
            chunk.embedding = vec
            chunk.embedding_model = provider.model
            chunk.embedding_dim = EMBEDDING_DIMENSION

    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="memory.reembed",
        outcome="allowed",
        target_type="ai_embedding",
        target_id=provider.model,
        level=2,
        meta={"memories_updated": len(items), "chunks_updated": len(chunks)},
    )
    await db.commit()
    return EmbeddingReembedOut(
        provider="openai" if provider.model != "nexora-fake-embed-1" else "fake",
        model=provider.model,
        dimension=EMBEDDING_DIMENSION,
        memories_updated=len(items),
        chunks_updated=len(chunks),
    )
