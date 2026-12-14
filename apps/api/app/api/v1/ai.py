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
from app.ai.vision import analyze_image, parse_image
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
    AgentAssignmentOut,
    AgentAssignmentUpdate,
    ApprovalRequest,
    BenchmarkOut,
    ChatStreamRequest,
    ConversationCreate,
    ConversationOut,
    EmbeddingConfigOut,
    EmbeddingConfigUpdate,
    EmbeddingModelOption,
    EmbeddingReembedOut,
    FreePolicyOut,
    HeadlineOut,
    HeadlinesOut,
    MessageOut,
    ModelCreate,
    ModelOut,
    ModelUpdate,
    ProposalOut,
    ProviderOut,
    ProviderUpdate,
    RejectRequest,
    RunOut,
    RunStepOut,
    SoulOut,
    SoulUpdate,
    TodayTaskOut,
    ToolOut,
    UsageDayOut,
    UsageResponse,
    UsageTotalsOut,
    VisionAnalyzeOut,
    VisionAnalyzeRequest,
)
from app.core.authz import OperatingMode
from app.core.crypto import SecretBox, mask_secret
from app.core.errors import Conflict, NotFound, Unauthenticated, ValidationFailed
from app.core.logging import get_logger, redact
from app.db.base import utcnow
from app.modules.ai import briefing as briefing_service
from app.modules.ai import conversations as conversation_service
from app.modules.ai import execution
from app.modules.ai import usage as usage_service
from app.modules.ai.models import (
    AGENT_ROLES,
    AgentModelAssignment,
    AgentRun,
    AgentStep,
    AIModel,
    AIProvider,
    ModelBenchmark,
    ToolDefinition,
)
from app.modules.audit import service as audit
from app.modules.memory.models import EMBEDDING_DIMENSION, DocumentChunk, MemoryItem
from app.modules.sessions import service as session_service
from app.modules.settings.models import UserSettings
from app.modules.users.models import User

logger = get_logger("nexora.ai.api")

router = APIRouter(tags=["ai"])

ChatRateLimit = Annotated[None, Depends(session_rate_limit("chat", 20))]
ApprovalRateLimit = Annotated[None, Depends(session_rate_limit("approvals", 60))]
VisionRateLimit = Annotated[None, Depends(session_rate_limit("vision", 30))]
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
        active_window=payload.active_window,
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
    rows = await conversation_service.list_for_user(db, user_id=user.id, cursor=cursor, limit=limit)
    return [ConversationOut.model_validate(row) for row in rows]


@router.post("/conversations", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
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


@router.post("/approvals/{proposal_id}/approve", response_model=ProposalOut)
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

_ALLOWED_PROVIDERS = {
    "openai",
    "anthropic",
    "openai_compatible",
    "fake",
    "groq",
    "cerebras",
    "openrouter",
    "huggingface",
    "github_models",
    "google_ai_studio",
    "ollama",
}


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
    env_configured = settings.provider_env_key(row.name) is not None
    return ProviderOut(
        name=row.name,
        configured=(
            row.api_key_enc is not None
            or env_configured
            or row.name in {"fake", "ollama"}
        ),
        is_enabled=row.is_enabled,
        base_url=row.base_url,
        health_status=row.health_status,
        last_checked_at=row.last_checked_at,
        key_hint=hint,
        model_count=int(count or 0),
        billing_class=row.billing_class,
        hosting=row.hosting,
        data_policy_note=row.data_policy_note,
        free_tier_note=row.free_tier_note,
    )


@router.get("/ai/providers", response_model=list[ProviderOut])
async def list_providers(
    db: DbSession, user: CurrentUser, settings: AppSettings
) -> list[ProviderOut]:
    rows = await db.scalars(
        select(AIProvider).where(AIProvider.name.in_(_ALLOWED_PROVIDERS)).order_by(AIProvider.name)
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
    if payload.api_key is not None and name != "ollama":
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
        if (
            payload.is_enabled
            and row.api_key_enc is None
            and settings.provider_env_key(name) is None
            and name not in {"fake", "ollama"}
        ):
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
    if name != "ollama":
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
    rows = await db.scalars(select(AIModel).order_by(AIModel.provider_name, AIModel.model_id))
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
    for field_name in (
        "billing",
        "hosting",
        "supports_coding",
        "supports_reasoning",
        "supports_audio",
        "supports_embedding",
        "quota_note",
    ):
        value = getattr(payload, field_name)
        if value is not None:
            setattr(row, field_name, value)
            changes.append(field_name)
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
    # sync_catalog only inserts missing rows; avoid a write transaction on
    # this hot read path when the catalogue is already complete.
    created = await tool_registry.sync_catalog(db)
    if created:
        await db.commit()
    else:
        await db.rollback()
    rows = {
        row.name: row
        for row in (await db.scalars(select(ToolDefinition).order_by(ToolDefinition.name))).all()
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
async def get_usage(db: DbSession, user: CurrentUser, settings: AppSettings) -> UsageResponse:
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


# ---------------------------------------------------------------------------
# Vision (Step 4): explicit camera / screen-share still frames, $0 routes
# ---------------------------------------------------------------------------


@router.post("/ai/vision/analyze", response_model=VisionAnalyzeOut)
async def analyze_vision_frame(
    payload: VisionAnalyzeRequest,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: VisionRateLimit,
) -> VisionAnalyzeOut:
    """Analyze one user-captured still frame. The image is never stored."""
    image = parse_image(payload.image_base64)
    outcome = await analyze_image(
        db,
        settings,
        image=image,
        prompt=payload.prompt or "",
        source=payload.source,
        language=payload.language,
    )
    await usage_service.record_call(
        db,
        user_id=user.id,
        run_id=None,
        provider=outcome.provider,
        model_id=outcome.model_id,
        purpose="classify",
        usage=outcome.usage,
        cost=Decimal("0"),
        latency_ms=outcome.latency_ms,
        status="ok",
    )
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.vision_analyze",
        outcome="allowed",
        target_type="vision_frame",
        target_id=f"{payload.source}:{image.media_type}",
        level=0,
        meta={
            "source": payload.source,
            "language": payload.language,
            "provider": outcome.provider,
            "model_id": outcome.model_id,
            "mode": outcome.mode,
            "media_type": image.media_type,
            "image_bytes": image.size_bytes,
            "prompt_chars": len(payload.prompt or ""),
            "cost_usd": "0",
        },
    )
    await db.commit()
    return VisionAnalyzeOut(
        analysis=outcome.analysis,
        source=payload.source,
        language=payload.language,
        provider=outcome.provider,
        model_id=outcome.model_id,
        mode=outcome.mode,
        media_type=image.media_type,
        image_bytes=image.size_bytes,
        prompt_tokens=outcome.usage.prompt_tokens,
        completion_tokens=outcome.usage.completion_tokens,
        cost_usd=0.0,
    )


# ---------------------------------------------------------------------------
# SOUL preset + daily briefing (Step 4)
# ---------------------------------------------------------------------------


@router.get("/ai/soul", response_model=SoulOut)
async def get_soul(db: DbSession, user: CurrentUser) -> SoulOut:
    preset = await briefing_service.get_soul_preset(db, user)
    return SoulOut(
        personality=preset.personality,
        tone=preset.tone,
        language=preset.language,
        is_custom=preset.is_custom,
        updated_at=preset.updated_at,
    )


@router.put("/ai/soul", response_model=SoulOut)
async def update_soul(
    payload: SoulUpdate,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> SoulOut:
    preset = await briefing_service.set_soul_preset(
        db,
        settings,
        user,
        personality=payload.personality,
        tone=payload.tone,
        language=payload.language,
    )
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.soul.updated",
        outcome="allowed",
        target_type="soul_preset",
        target_id=str(user.id),
        level=0,
        meta={
            "personality": preset.personality,
            "tone": preset.tone,
            "language": preset.language,
        },
    )
    await db.commit()
    return SoulOut(
        personality=preset.personality,
        tone=preset.tone,
        language=preset.language,
        is_custom=preset.is_custom,
        updated_at=preset.updated_at,
    )


@router.get("/ai/briefing/headlines", response_model=HeadlinesOut)
async def get_headlines(
    user: CurrentUser,
    settings: AppSettings,
    language: str = Query("auto"),
) -> HeadlinesOut:
    result = await briefing_service.get_headlines(settings, language)
    return HeadlinesOut(
        items=[HeadlineOut.model_validate(item) for item in result.items],
        generated_at=result.generated_at,
        cached=result.cached,
    )


@router.get("/ai/briefing/tasks", response_model=list[TodayTaskOut])
async def get_today_tasks(db: DbSession, user: CurrentUser) -> list[TodayTaskOut]:
    rows = await briefing_service.get_today_tasks(db, user)
    return [TodayTaskOut.model_validate(row) for row in rows]


# ---------------------------------------------------------------------------
# Phase 6: free-first registry operations (create / discover / verify /
# benchmark / agent assignments / free policy)
# ---------------------------------------------------------------------------


@router.post("/ai/models", response_model=ModelOut, status_code=status.HTTP_201_CREATED)
async def create_model(
    payload: ModelCreate,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> ModelOut:
    """Manual registration (discovery is impossible for some vendors).

    ``free_tier`` rows stay unroutable under free-only mode until a live
    verify/benchmark stamps ``last_verified_at`` — registration alone never
    makes a paid model free.
    """
    if settings.ai_free_only and payload.billing == "paid" and payload.is_enabled:
        raise ValidationFailed(
            "Free-only mode: paid models cannot be enabled (PAID_PROVIDER_BLOCKED)"
        )
    provider = await db.get(AIProvider, payload.provider_name)
    if provider is None:
        raise NotFound("Unknown provider")
    duplicate = await db.scalar(
        select(AIModel.id).where(
            AIModel.provider_name == payload.provider_name,
            AIModel.model_id == payload.model_id,
        )
    )
    if duplicate is not None:
        raise Conflict("Model already registered for this provider", code="MODEL_EXISTS")
    row = AIModel(
        **payload.model_dump(),
        rate_limits={},
        meta={"catalog": "manual-phase6"},
    )
    db.add(row)
    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.model.created",
        outcome="allowed",
        target_type="ai_model",
        target_id=str(row.id),
        level=2,
        meta={"model": row.qualified_name, "billing": row.billing},
    )
    await db.commit()
    return ModelOut.model_validate(row)


@router.post("/ai/models/discover")
async def discover_models(
    payload: dict[str, Any],
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    """Best-effort ``GET {base}/models`` discovery (OpenRouter/HF/Groq style).

    Discovered rows are ``billing='unknown'`` + disabled: discovery lists what
    exists; it never classifies anything as free.
    """
    name = str(payload.get("provider_name") or "")
    if name not in _ALLOWED_PROVIDERS or name == "fake":
        raise ValidationFailed("provider_name must be a discoverable provider")
    prow = await db.get(AIProvider, name)
    if prow is None:
        raise NotFound("Unknown provider")
    base = (prow.base_url or "").rstrip("/")
    if not base:
        raise ValidationFailed("Provider has no base URL configured")
    headers: dict[str, str] = {"accept": "application/json"}
    if prow.api_key_enc:
        key = _key_box(settings).decrypt_text(prow.api_key_enc, associated_data=name.encode())
        headers["authorization"] = f"Bearer {key}"
    elif settings.provider_env_key(name):
        headers["authorization"] = f"Bearer {settings.provider_env_key(name)}"
    elif name != "ollama":
        raise ValidationFailed("Store an API key for this provider before discovery")
    import httpx

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.get(f"{base}/models", headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        return {"status": "blocked", "error": type(exc).__name__, "created": 0, "seen": 0}
    raw_data: Any = data.get("data") if isinstance(data, dict) else None
    if not isinstance(raw_data, list):
        raw_data = data.get("models") if isinstance(data, dict) else []
    entries: list[Any] = raw_data if isinstance(raw_data, list) else []
    seen = len(entries)
    existing = set(
        (await db.scalars(select(AIModel.model_id).where(AIModel.provider_name == name))).all()
    )
    created = 0
    for entry in entries[:100]:
        if not isinstance(entry, dict):
            continue
        mid = str(entry.get("id") or entry.get("name") or "")
        if not mid or mid in existing:
            continue
        ctx = entry.get("context_length") or entry.get("context_window") or 32_768
        db.add(
            AIModel(
                provider_name=name,
                model_id=mid[:120],
                display_name=mid[:120],
                context_window=int(ctx) if isinstance(ctx, int) and ctx > 0 else 32_768,
                max_output=8_192,
                supports_tools=False,
                supports_vision=False,
                supports_json=False,
                billing="unknown",
                hosting="local" if name == "ollama" else "hosted",
                tier="standard",
                is_enabled=False,
                meta={"catalog": "discovered-phase6"},
            )
        )
        existing.add(mid)
        created += 1
    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.model.discovered",
        outcome="allowed",
        target_type="ai_provider",
        target_id=name,
        level=2,
        meta={"created": created, "seen": seen},
    )
    await db.commit()
    return {"status": "ok", "created": created, "seen": seen}


async def _live_route_for_model(
    db: AsyncSession, settings: AppSettings, model: AIModel
) -> Any | None:
    """Build a one-off provider+model route ignoring free-only filtering

    (verification must be able to test a free-tier candidate). Returns None
    when the provider has no usable credentials.
    """
    from app.ai.providers.registry import ProviderRegistry, Route

    prow = await db.get(AIProvider, model.provider_name)
    if prow is None or not prow.is_enabled:
        return None
    provider = ProviderRegistry._build(prow, settings)
    if provider is None:
        return None
    return Route(provider=provider, model=model)


@router.post("/ai/models/{model_id}/verify", response_model=ModelOut)
async def verify_model(
    model_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> ModelOut:
    """One tiny live completion. Success stamps ``last_verified_at`` so a

    ``free_tier`` model becomes routable under free-only mode. Failure is an
    honest 502/409 — never a silent pass.
    """
    import time as _time

    from app.ai.providers.base import ChatMessage, CompletionRequest, ProviderError

    row = await db.get(AIModel, model_id)
    if row is None:
        raise NotFound("Model not found")
    route = await _live_route_for_model(db, settings, row)
    if route is None:
        raise Conflict(
            "Provider not configured (no key or disabled); live verification pending",
            code="NOT_VERIFIED",
        )
    started = _time.perf_counter()
    try:
        result = await route.provider.complete(
            CompletionRequest(
                model=row.model_id,
                messages=(ChatMessage(role="user", content="Reply with: ok"),),
                max_tokens=16,
                temperature=0,
            )
        )
    except ProviderError as exc:
        raise Conflict(f"Live verification failed: {exc.code}", code="NOT_VERIFIED") from exc
    latency = int((_time.perf_counter() - started) * 1000)
    row.last_verified_at = utcnow()
    row.avg_latency_ms = latency
    if row.billing == "unknown" and not result.text:
        row.last_verified_at = None
    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.model.verified",
        outcome="allowed",
        target_type="ai_model",
        target_id=str(row.id),
        level=2,
        meta={"model": row.qualified_name, "latency_ms": latency, "billing": row.billing},
    )
    await db.commit()
    return ModelOut.model_validate(row)


_BENCH_CASES: tuple[tuple[str, str, str], ...] = (
    ("math", "What is 17 + 25? Answer with only the number.", "42"),
    ("json", 'Return exactly this JSON object: {"ok": true}', '"ok"'),
    ("bangla", "বাংলায় উত্তর দিন: ২ + ২ = কত?", "৪"),  # noqa: RUF001 - intentional Bengali digit needle
    ("code", "Write a Python function that returns the square of its argument. Code only.", "def"),
)


@router.post("/ai/models/{model_id}/benchmark", response_model=BenchmarkOut)
async def benchmark_model(
    model_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
) -> BenchmarkOut:
    """Run the deterministic core suite against one model and record it.

    Against the fake provider this proves the harness, not any hosted claim.
    A passing hosted free-tier run stamps verification (same rule as verify).
    """
    import time as _time

    from app.ai.providers.base import ChatMessage, CompletionRequest, ProviderError

    row = await db.get(AIModel, model_id)
    if row is None:
        raise NotFound("Model not found")
    route = await _live_route_for_model(db, settings, row)
    if route is None:
        raise Conflict(
            "Provider not configured (no key or disabled); benchmark not verified",
            code="NOT_VERIFIED",
        )
    started = _time.perf_counter()
    detail: dict[str, Any] = {"cases": {}}
    passed_count = 0
    for case_id, prompt, needle in _BENCH_CASES:
        try:
            res = await route.provider.complete(
                CompletionRequest(
                    model=row.model_id,
                    messages=(ChatMessage(role="user", content=prompt),),
                    max_tokens=256,
                    temperature=0,
                )
            )
            ok = needle.lower() in (res.text or "").lower()
            detail["cases"][case_id] = {"passed": ok}
            passed_count += int(ok)
        except ProviderError as exc:
            detail["cases"][case_id] = {"passed": False, "error": exc.code}
        except Exception as exc:
            detail["cases"][case_id] = {"passed": False, "error": type(exc).__name__}
    latency = int((_time.perf_counter() - started) * 1000)
    score = round(passed_count / len(_BENCH_CASES), 4)
    passed = passed_count == len(_BENCH_CASES)
    bench = ModelBenchmark(
        provider_name=row.provider_name,
        model_id=row.model_id,
        suite="nexora-core-v1",
        score=Decimal(str(score)),
        passed=passed,
        latency_ms=latency,
        detail=detail,
        created_by=user.id,
    )
    db.add(bench)
    if passed and row.provider_name != "fake":
        row.last_verified_at = utcnow()
        row.avg_latency_ms = latency
    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.model.benchmarked",
        outcome="allowed" if passed else "denied",
        target_type="ai_model",
        target_id=str(row.id),
        level=2,
        meta={"score": score, "passed": passed, "model": row.qualified_name},
    )
    await db.commit()
    return BenchmarkOut.model_validate(bench)


@router.get("/ai/models/{model_id}/benchmarks", response_model=list[BenchmarkOut])
async def list_benchmarks(
    model_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> list[BenchmarkOut]:
    row = await db.get(AIModel, model_id)
    if row is None:
        raise NotFound("Model not found")
    rows = (
        await db.scalars(
            select(ModelBenchmark)
            .where(
                ModelBenchmark.provider_name == row.provider_name,
                ModelBenchmark.model_id == row.model_id,
            )
            .order_by(ModelBenchmark.created_at.desc())
            .limit(20)
        )
    ).all()
    return [BenchmarkOut.model_validate(b) for b in rows]


@router.get("/ai/agent-models", response_model=list[AgentAssignmentOut])
async def list_agent_assignments(db: DbSession, user: CurrentUser) -> list[AgentAssignmentOut]:
    rows = (
        await db.scalars(select(AgentModelAssignment).order_by(AgentModelAssignment.role))
    ).all()
    by_role = {r.role: r for r in rows}
    out: list[AgentAssignmentOut | AgentModelAssignment] = []
    for role in AGENT_ROLES:
        existing = by_role.get(role)
        if existing is None:
            out.append(
                AgentAssignmentOut(
                    id=uuid.UUID(int=0),
                    role=role,
                    provider_name=None,
                    model_id=None,
                    fallback_chain=[],
                    is_enabled=True,
                )
            )
        else:
            out.append(existing)
    result: list[AgentAssignmentOut] = []
    for item in out:
        if isinstance(item, AgentAssignmentOut):
            result.append(item)
        else:
            result.append(AgentAssignmentOut.model_validate(item))
    return result


@router.put("/ai/agent-models/{role}", response_model=AgentAssignmentOut)
async def update_agent_assignment(
    role: str,
    payload: AgentAssignmentUpdate,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> AgentAssignmentOut:
    if role not in AGENT_ROLES:
        raise ValidationFailed(f"role must be one of {AGENT_ROLES}")
    if payload.provider_name and payload.model_id:
        found = await db.scalar(
            select(AIModel.id).where(
                AIModel.provider_name == payload.provider_name,
                AIModel.model_id == payload.model_id,
            )
        )
        if found is None:
            raise ValidationFailed("Assigned model is not registered")
    row = await db.scalar(
        select(AgentModelAssignment).where(AgentModelAssignment.role == role)
    )
    if row is None:
        row = AgentModelAssignment(role=role)
        db.add(row)
    row.provider_name = payload.provider_name or None
    row.model_id = payload.model_id or None
    row.fallback_chain = list(payload.fallback_chain)
    row.is_enabled = payload.is_enabled
    row.updated_by = user.id
    await db.flush()
    await audit.record(
        db,
        actor_type="user",
        actor_id=audit_actor(user),
        action="ai.agent_model.updated",
        outcome="allowed",
        target_type="ai_agent_assignment",
        target_id=role,
        level=2,
        meta={"model": row.qualified_name, "fallback": row.fallback_chain},
    )
    await db.commit()
    return AgentAssignmentOut.model_validate(row)


@router.get("/ai/free-policy", response_model=FreePolicyOut)
async def free_policy(db: DbSession, user: CurrentUser, settings: AppSettings) -> FreePolicyOut:
    models = (await db.scalars(select(AIModel))).all()
    routable = sorted(m.qualified_name for m in models if m.is_verified_free and m.is_enabled)
    blocked = sorted(m.qualified_name for m in models if not m.is_verified_free)
    return FreePolicyOut(
        free_only=settings.ai_free_only,
        paid_providers_enabled=settings.ai_paid_providers_enabled,
        paid_fallback_enabled=settings.ai_paid_fallback_enabled,
        max_paid_spend_usd=settings.ai_max_paid_spend_usd,
        paid_spend_allowed=settings.paid_spend_allowed,
        routable_models=routable,
        blocked_models=blocked,
        note=(
            "FREE AI FIRST. While free-only is on, paid/unknown/unverified models "
            "are never invoked (PAID_PROVIDER_BLOCKED); there is no paid fallback."
            if settings.ai_free_only
            else "Free-only mode is OFF; paid spend limits still apply."
        ),
    )
