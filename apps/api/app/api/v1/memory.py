"""Memory Management API: CRUD, search, lifecycle, versions, links, conflicts, documents."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy import func, select

from app.ai.embeddings import resolve_embedding_provider
from app.api.deps import (
    AppSettings,
    CsrfProtected,
    CurrentUser,
    DbSession,
    session_rate_limit,
)
from app.api.schemas_memory import (
    CreateMemoryRequest,
    DocumentChunkOut,
    DocumentOut,
    MemoryConflictOut,
    MemoryConflictResolve,
    MemoryExportItem,
    MemoryExportOut,
    MemoryImportRequest,
    MemoryImportResult,
    MemoryLinkCreate,
    MemoryLinkOut,
    MemoryOnboardingRequest,
    MemoryOnboardingResponse,
    MemoryOut,
    MemorySearchResultOut,
    MemoryVersionOut,
    UpdateMemoryRequest,
)
from app.core.errors import Conflict
from app.db.base import utcnow
from app.modules.audit import service as audit
from app.modules.memory.documents import (
    delete_document,
    get_document,
    ingest,
    list_chunks,
    list_documents,
)
from app.modules.memory.models import (
    Document,
    DocumentChunk,
    MemoryConflict,
    MemoryItem,
    MemoryLink,
    MemoryVersion,
)
from app.modules.memory.search import search_memory
from app.modules.memory.service import MemoryService, purge_expired

router = APIRouter(prefix="/memory", tags=["memory"])

MemoryWriteRateLimit = Annotated[None, Depends(session_rate_limit("memory_write", 30))]
MemorySearchRateLimit = Annotated[None, Depends(session_rate_limit("memory_search", 60))]


# ---------------------------------------------------------------------------
# Serialization helpers (owner-safe projections)
# ---------------------------------------------------------------------------


def _memory_out(item: MemoryItem) -> MemoryOut:
    return MemoryOut(
        id=item.id,
        user_id=item.user_id,
        category=item.category,
        kind=item.kind,
        content=item.content_redacted,
        source_type=item.source_type,
        source_id=item.source_id,
        source_ref=item.source_ref,
        source_at=item.source_at,
        confidence=float(item.confidence) if item.confidence is not None else None,
        verification_status=item.verification_status,
        sensitivity=item.sensitivity,
        version=item.version,
        status=item.status,
        expires_at=item.expires_at,
        retention=item.retention,
        archived_at=item.archived_at,
        deleted_at=item.deleted_at,
        superseded_by=item.superseded_by,
        metadata=item.metadata_ or {},
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def _version_out(row: MemoryVersion, *, redacted: bool = True) -> MemoryVersionOut:
    from app.core.logging import redact as _redact

    return MemoryVersionOut(
        memory_id=row.memory_id,
        version=row.version,
        category=row.category,
        kind=row.kind,
        content=_redact(row.content) if redacted else row.content,
        confidence=float(row.confidence) if row.confidence is not None else None,
        verification_status=row.verification_status,
        sensitivity=row.sensitivity,
        metadata=row.metadata_ or {},
        reason=row.reason,
        actor_type=row.actor_type,
        actor_id=row.actor_id,
        created_at=row.created_at,
    )


def _link_out(row: MemoryLink) -> MemoryLinkOut:
    return MemoryLinkOut(
        id=row.id,
        memory_id=row.memory_id,
        target_memory_id=row.target_memory_id,
        relation=row.relation,
        user_id=row.user_id,
        created_at=row.created_at,
    )


def _conflict_out(row: MemoryConflict) -> MemoryConflictOut:
    return MemoryConflictOut(
        id=row.id,
        user_id=row.user_id,
        memory_a_id=row.memory_a_id,
        memory_b_id=row.memory_b_id,
        status=row.status,
        resolution=row.resolution,
        resolved_by=row.resolved_by,
        resolved_at=row.resolved_at,
        note=row.note,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _document_out(document: Document) -> DocumentOut:
    return DocumentOut(
        id=document.id,
        user_id=document.user_id,
        filename=document.filename,
        media_type=document.media_type,
        sha256=document.sha256,
        size_bytes=document.size_bytes,
        status=document.status,
        error=document.error,
        chunk_count=document.chunk_count,
        metadata=document.metadata_ or {},
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


def _chunk_out(chunk: DocumentChunk) -> DocumentChunkOut:
    return DocumentChunkOut(
        id=chunk.id,
        document_id=chunk.document_id,
        user_id=chunk.user_id,
        seq=chunk.seq,
        content=chunk.content,
        content_redacted=chunk.content_redacted,
        location=chunk.location,
        embedding_model=chunk.embedding_model,
        embedding_dim=chunk.embedding_dim,
        created_at=chunk.created_at,
    )


def _search_out(result: Any) -> MemorySearchResultOut:
    item = result.item
    return MemorySearchResultOut(
        memory_id=item.id,
        content=item.content_redacted,
        score=float(result.score),
        matched_by=result.matched_by,
        vector_sim=float(result.vector_sim),
        keyword_rank=float(result.keyword_rank),
        category=item.category,
        kind=item.kind,
        source_type=item.source_type,
        verification_status=item.verification_status,
        confidence=float(item.confidence) if item.confidence is not None else None,
        sensitivity=item.sensitivity,
    )


# ---------------------------------------------------------------------------
# Static sub-resource routes (must register before /{memory_id})
# ---------------------------------------------------------------------------


@router.get("/stats", response_model=dict[str, int])
async def memory_stats(
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
) -> dict[str, int]:
    status_rows = (
        await db.execute(
            select(MemoryItem.status, MemoryItem.verification_status, func.count())
            .where(MemoryItem.user_id == user.id)
            .group_by(MemoryItem.status, MemoryItem.verification_status)
        )
    ).all()
    total = 0
    confirmed = 0
    unverified = 0
    disputed = 0
    archived = 0
    for row_status, verification_status, count in status_rows:
        if row_status == "active":
            total += int(count)
            if verification_status == "confirmed":
                confirmed += int(count)
            elif verification_status == "unverified":
                unverified += int(count)
            elif verification_status == "disputed":
                disputed += int(count)
        elif row_status == "archived":
            archived += int(count)
    docs_count = int(
        (
            await db.scalar(
                select(func.count()).select_from(Document).where(Document.user_id == user.id)
            )
        )
        or 0
    )
    open_conflicts_count = int(
        (
            await db.scalar(
                select(func.count())
                .select_from(MemoryConflict)
                .where(MemoryConflict.user_id == user.id, MemoryConflict.status == "open")
            )
        )
        or 0
    )
    return {
        "total": total,
        "confirmed": confirmed,
        "unverified": unverified,
        "disputed": disputed,
        "archived": archived,
        "documents": docs_count,
        "open_conflicts": open_conflicts_count,
    }


@router.post("/documents", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: MemoryWriteRateLimit,
    file: UploadFile = File(...),
) -> DocumentOut:
    provider = await resolve_embedding_provider(db, settings)
    document = await ingest(
        db,
        user=user,
        settings=settings,
        filename=file.filename or "upload",
        media_type=file.content_type,
        data=await file.read(),
        provider=provider,
    )
    await db.commit()
    return _document_out(document)


@router.get("/documents", response_model=list[DocumentOut])
async def list_user_documents(
    db: DbSession,
    user: CurrentUser,
    limit: int = Query(50, ge=1, le=100),
) -> list[DocumentOut]:
    rows = await list_documents(db, user_id=user.id, limit=limit)
    return [_document_out(row) for row in rows]


@router.get("/documents/{document_id}", response_model=DocumentOut)
async def get_user_document(
    document_id: uuid.UUID, db: DbSession, user: CurrentUser, settings: AppSettings
) -> DocumentOut:
    document = await get_document(db, user_id=user.id, document_id=document_id)
    return _document_out(document)


@router.get("/documents/{document_id}/chunks", response_model=list[DocumentChunkOut])
async def list_user_document_chunks(
    document_id: uuid.UUID, db: DbSession, user: CurrentUser, settings: AppSettings
) -> list[DocumentChunkOut]:
    document = await get_document(db, user_id=user.id, document_id=document_id)
    chunks = await list_chunks(db, document=document)
    return [_chunk_out(chunk) for chunk in chunks]


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user_document(
    document_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: MemoryWriteRateLimit,
) -> None:
    document = await get_document(db, user_id=user.id, document_id=document_id)
    await delete_document(db, user=user, document=document)
    await db.commit()


@router.get("/conflicts", response_model=list[MemoryConflictOut])
async def list_memory_conflicts(
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    status: str | None = Query(None, max_length=16),
) -> list[MemoryConflictOut]:
    service = MemoryService(db, user=user, settings=settings)
    rows = await service.conflicts(status=status)
    return [_conflict_out(row) for row in rows]


@router.post("/conflicts/{conflict_id}/resolve", response_model=MemoryConflictOut)
async def resolve_memory_conflict(
    conflict_id: uuid.UUID,
    payload: MemoryConflictResolve,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: MemoryWriteRateLimit,
) -> MemoryConflictOut:
    provider = await resolve_embedding_provider(db, settings)
    service = MemoryService(db, user=user, settings=settings, provider=provider)
    conflict = await service.resolve_conflict(
        conflict_id,
        payload.resolution,
        note=payload.note,
        merged_content=payload.merged_content,
    )
    await db.commit()
    return _conflict_out(conflict)


# ---------------------------------------------------------------------------
# Memory writes
# ---------------------------------------------------------------------------


@router.post("", response_model=MemoryOut, status_code=status.HTTP_201_CREATED)
async def create_memory(
    payload: CreateMemoryRequest,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: MemoryWriteRateLimit,
) -> MemoryOut:
    provider = await resolve_embedding_provider(db, settings)
    service = MemoryService(db, user=user, settings=settings, provider=provider)
    item = await service.create(
        category=payload.category,
        content=payload.content,
        kind=payload.kind,
        source_type=payload.source_type,
        source_id=payload.source_id,
        source_ref=payload.source_ref,
        source_at=payload.source_at,
        confidence=Decimal(str(payload.confidence)) if payload.confidence is not None else None,
        verification_status=payload.verification_status,
        sensitivity=payload.sensitivity,
        expires_at=payload.expires_at,
        retention=payload.retention,
        metadata=payload.metadata,
    )
    await db.commit()
    return _memory_out(item)


@router.post(
    "/onboarding",
    response_model=MemoryOnboardingResponse,
    status_code=status.HTTP_201_CREATED,
)
async def memory_onboarding(
    payload: MemoryOnboardingRequest,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: MemoryWriteRateLimit,
) -> MemoryOnboardingResponse:
    """Guided owner onboarding (Mission 5.6): store ONLY owner-supplied statements.

    No facts are inferred or seeded. Duplicates are reported, never merged
    silently. Each stored item is user-sourced (confirmed) via MemoryService.
    """
    provider = await resolve_embedding_provider(db, settings)
    service = MemoryService(db, user=user, settings=settings, provider=provider)

    pending: list[tuple[str, str, str, str]] = []  # (category, content, kind, sensitivity)
    if payload.profile and payload.profile.strip():
        pending.append(("personal", payload.profile.strip(), "fact", "normal"))
    if payload.education and payload.education.strip():
        pending.append(("academic", payload.education.strip(), "fact", "normal"))
    if payload.career_goal and payload.career_goal.strip():
        pending.append(("career", payload.career_goal.strip(), "goal", "normal"))
    for skill in payload.skills:
        if skill.strip():
            pending.append(("skills", f"Skill: {skill.strip()}", "fact", "normal"))
    for project in payload.projects:
        if project.strip():
            pending.append(("projects", project.strip(), "fact", "normal"))
    for goal in payload.goals:
        if goal.strip():
            pending.append(("goals", goal.strip(), "goal", "normal"))
    for pref in payload.preferences:
        if pref.strip():
            pending.append(("preferences", pref.strip(), "preference", "normal"))
    for stmt in payload.statements:
        if stmt.content.strip():
            pending.append(
                (stmt.category.strip(), stmt.content.strip(), stmt.kind, stmt.sensitivity)
            )

    created: list[MemoryOut] = []
    skipped: list[str] = []
    for category, content, kind, sensitivity in pending:
        try:
            item = await service.create(
                category=category,
                content=content,
                kind=kind,
                source_type="user",
                sensitivity=sensitivity,
                metadata={"onboarding": True},
            )
        except Conflict as exc:
            if exc.code != "DUPLICATE_MEMORY":
                raise
            skipped.append(content)
            continue
        created.append(_memory_out(item))
    await db.commit()
    return MemoryOnboardingResponse(
        created=created,
        skipped_duplicates=skipped,
        created_count=len(created),
    )


# ---------------------------------------------------------------------------
# Memory graph (knowledge-graph relations, Mission 5.3)
# ---------------------------------------------------------------------------


@router.get("/graph")
async def memory_graph(
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    limit: int = Query(200, ge=1, le=1000),
) -> dict[str, Any]:
    """Owner-scoped knowledge graph: memory nodes + relationship edges.

    Nodes are active memories (label = truncated redacted content); edges are
    ``memory_links`` rows whose endpoints are both present in the node set.
    Defined before ``GET /{memory_id}`` so "graph" is not captured as an id.
    """
    items = list(
        (
            await db.scalars(
                select(MemoryItem)
                .where(MemoryItem.user_id == user.id, MemoryItem.status == "active")
                .order_by(MemoryItem.created_at.desc())
                .limit(limit)
            )
        ).all()
    )
    node_ids = {item.id for item in items}
    links: list[MemoryLink] = []
    if node_ids:
        links = list(
            (
                await db.scalars(
                    select(MemoryLink).where(
                        MemoryLink.user_id == user.id,
                        MemoryLink.memory_id.in_(node_ids),
                        MemoryLink.target_memory_id.in_(node_ids),
                    )
                )
            ).all()
        )
    return {
        "nodes": [
            {
                "id": str(item.id),
                "category": item.category,
                "kind": item.kind,
                "label": (item.content_redacted or "")[:80],
                "verification_status": item.verification_status,
            }
            for item in items
        ],
        "edges": [
            {
                "source": str(link.memory_id),
                "target": str(link.target_memory_id),
                "relation": link.relation,
            }
            for link in links
        ],
        "truncated": len(items) >= limit,
    }


# ---------------------------------------------------------------------------
# Memory reads / search / list
# ---------------------------------------------------------------------------


@router.get("", response_model=list[MemoryOut])
async def list_memories(
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    category: str | None = Query(None, max_length=64),
    kind: str | None = Query(None, max_length=32),
    source_type: str | None = Query(None, max_length=24),
    verification_status: str | None = Query(None, max_length=16),
    sensitivity: str | None = Query(None, max_length=16),
    status: str = Query("active", max_length=16),
    confidence_min: float | None = Query(None, ge=0, le=1),
    confidence_max: float | None = Query(None, ge=0, le=1),
    include_sensitive: bool = Query(False),
    domain_scope: list[str] | None = Query(None),
    cursor: datetime | None = Query(None),
    limit: int = Query(50, ge=1, le=100),
) -> list[MemoryOut]:
    service = MemoryService(db, user=user, settings=settings)
    items = await service.list_items(
        category=category,
        kind=kind,
        source_type=source_type,
        verification_status=verification_status,
        sensitivity=sensitivity,
        status=status,
        cursor=cursor,
        limit=limit,
        confidence_min=confidence_min,
        confidence_max=confidence_max,
        include_sensitive=include_sensitive,
        allowed_categories=set(domain_scope) if domain_scope else None,
    )
    if include_sensitive:
        await db.commit()
    return [_memory_out(item) for item in items]


@router.get("/search", response_model=list[MemorySearchResultOut])
async def search_memories(
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _rate: MemorySearchRateLimit,
    q: str = Query(..., min_length=1, max_length=512),
    category: str | None = Query(None, max_length=64),
    kind: str | None = Query(None, max_length=32),
    source_type: str | None = Query(None, max_length=24),
    verification_status: str | None = Query(None, max_length=16),
    sensitivity: str | None = Query(None, max_length=16),
    include_sensitive: bool = Query(False),
    domain_scope: list[str] | None = Query(None),
    top_k: int = Query(8, ge=1, le=50),
) -> list[MemorySearchResultOut]:
    provider = await resolve_embedding_provider(db, settings)
    results = await search_memory(
        db,
        user_id=user.id,
        query=q,
        provider=provider,
        settings=settings,
        category=category,
        kind=kind,
        source_type=source_type,
        verification_status=verification_status,
        sensitivity=sensitivity,
        include_sensitive=include_sensitive,
        allowed_categories=set(domain_scope) if domain_scope else None,
        top_k=top_k,
    )
    if include_sensitive:
        await db.commit()
    return [_search_out(result) for result in results]


@router.get("/categories")
async def memory_categories(user: CurrentUser) -> dict[str, Any]:
    """Vocabulary for owner UIs (no data is read or inferred)."""
    from app.modules.memory import categories as memory_categories_module

    return {
        "categories": list(memory_categories_module.DEFAULT_CATEGORIES),
        "kinds": list(memory_categories_module.MEMORY_KINDS),
        "source_types": list(memory_categories_module.SOURCE_TYPES),
        "verification_statuses": list(memory_categories_module.VERIFICATION_STATUSES),
        "sensitivity_levels": list(memory_categories_module.SENSITIVITY_LEVELS),
        "statuses": list(memory_categories_module.MEMORY_STATUSES),
        "relations": list(memory_categories_module.RELATION_TYPES),
        "retention": ["permanent", "standard", "short"],
    }


@router.post("/purge-expired")
async def purge_expired_memories(
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
    _rl: MemoryWriteRateLimit,
    limit: int = Query(500, ge=1, le=1000),
) -> dict[str, Any]:
    """Permanently delete expired memories (batched, owner-scoped).

    Expired rows are already hidden everywhere; this is explicit cleanup.
    The response reports a count only, never deleted content.
    """
    deleted = await purge_expired(db, user_id=user.id, limit=limit)
    await db.commit()
    return {"deleted": deleted, "limit": limit}


# ---------------------------------------------------------------------------
# Owner import / export (Mission 18) - static routes before /{memory_id}
# ---------------------------------------------------------------------------


@router.get("/export", response_model=MemoryExportOut)
async def export_memories(
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    include_sensitive: bool = Query(False),
    limit: int = Query(1000, ge=1, le=5000),
) -> MemoryExportOut:
    """Export the owner's active memories as portable JSON.

    Sensitive items are excluded unless the owner explicitly opts in; the
    export contains the redacted projection (never the encrypted blob).
    """
    stmt = select(MemoryItem).where(
        MemoryItem.user_id == user.id, MemoryItem.status == "active"
    )
    if not include_sensitive:
        stmt = stmt.where(MemoryItem.sensitivity != "sensitive")
    stmt = stmt.where(
        (MemoryItem.expires_at.is_(None)) | (MemoryItem.expires_at > utcnow())
    )
    stmt = stmt.order_by(MemoryItem.created_at.desc()).limit(limit)
    rows = list((await db.scalars(stmt)).all())
    await audit.record(
        db,
        actor_type="user",
        actor_id=str(user.id),
        action="memory.export",
        outcome="allowed",
        target_type="memory_item",
        target_id=str(user.id),
        level=1 if include_sensitive else 0,
        meta={"count": len(rows), "include_sensitive": include_sensitive},
    )
    await db.commit()
    return MemoryExportOut(
        exported_at=utcnow(),
        item_count=len(rows),
        items=[
            MemoryExportItem(
                category=item.category,
                kind=item.kind,
                content=item.content_redacted,
                source_type=item.source_type,
                source_ref=item.source_ref,
                source_at=item.source_at,
                confidence=float(item.confidence) if item.confidence is not None else None,
                verification_status=item.verification_status,
                sensitivity=item.sensitivity,
                expires_at=item.expires_at,
                retention=item.retention,
                metadata=item.metadata_ or {},
                created_at=item.created_at,
            )
            for item in rows
        ],
    )


@router.post("/import", response_model=MemoryImportResult)
async def import_memories(
    payload: MemoryImportRequest,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: MemoryWriteRateLimit,
) -> MemoryImportResult:
    """Import owner-provided memories with duplicate detection.

    Imported rows are recorded as ``source_type="import"`` and remain
    ``unverified`` unless the payload explicitly says otherwise; an AI or web
    page can never call this endpoint without the owner's session + CSRF.
    """
    service = MemoryService(db, user=user, settings=settings)
    imported = 0
    skipped: list[dict[str, str]] = []
    for index, item in enumerate(payload.items):
        if payload.dry_run:
            imported += 1
            continue
        try:
            await service.create(
                category=item.category,
                content=item.content,
                kind=item.kind,
                source_type="import",
                confidence=(
                    Decimal(str(item.confidence)) if item.confidence is not None else None
                ),
                # Imported data is user-supplied but not re-verified here:
                # "confirmed" must come from an explicit confirm action.
                verification_status=(
                    "unverified"
                    if item.verification_status in (None, "confirmed")
                    else item.verification_status
                ),
                sensitivity=item.sensitivity,
                metadata=item.metadata,
            )
        except Conflict as exc:
            skipped.append(
                {
                    "index": str(index),
                    "reason": exc.code or "CONFLICT",
                    "message": str(exc)[:200],
                }
            )
            continue
        imported += 1
    if not payload.dry_run:
        await audit.record(
            db,
            actor_type="user",
            actor_id=str(user.id),
            action="memory.import",
            outcome="allowed",
            target_type="memory_item",
            target_id=str(user.id),
            level=1,
            meta={"imported": imported, "skipped": len(skipped)},
        )
        await db.commit()
    return MemoryImportResult(
        imported_count=imported,
        skipped_count=len(skipped),
        skipped=skipped,
        dry_run=payload.dry_run,
    )


# ---------------------------------------------------------------------------
# Memory dynamic routes (/{memory_id})
# ---------------------------------------------------------------------------


@router.get("/{memory_id}", response_model=MemoryOut)
async def get_memory(
    memory_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    include_sensitive: bool = Query(False),
) -> MemoryOut:
    service = MemoryService(db, user=user, settings=settings)
    item = await service.get(memory_id, include_sensitive=include_sensitive)
    if include_sensitive:
        await db.commit()
    return _memory_out(item)


@router.get("/{memory_id}/conflicts", response_model=list[MemoryConflictOut])
async def list_memory_item_conflicts(
    memory_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
) -> list[MemoryConflictOut]:
    service = MemoryService(db, user=user, settings=settings)
    rows = await service.conflicts_for(memory_id)
    return [_conflict_out(row) for row in rows]


@router.patch("/{memory_id}", response_model=MemoryOut)
async def update_memory(
    memory_id: uuid.UUID,
    payload: UpdateMemoryRequest,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: MemoryWriteRateLimit,
) -> MemoryOut:
    provider = await resolve_embedding_provider(db, settings)
    service = MemoryService(db, user=user, settings=settings, provider=provider)
    item = await service.update(
        memory_id,
        content=payload.content,
        category=payload.category,
        kind=payload.kind,
        sensitivity=payload.sensitivity,
        confidence=Decimal(str(payload.confidence)) if payload.confidence is not None else None,
        metadata=payload.metadata,
    )
    await db.commit()
    return _memory_out(item)


@router.post("/{memory_id}/archive", response_model=MemoryOut)
async def archive_memory(
    memory_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: MemoryWriteRateLimit,
) -> MemoryOut:
    service = MemoryService(db, user=user, settings=settings)
    item = await service.archive(memory_id)
    await db.commit()
    return _memory_out(item)


@router.post("/{memory_id}/restore", response_model=MemoryOut)
async def restore_memory(
    memory_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: MemoryWriteRateLimit,
) -> MemoryOut:
    service = MemoryService(db, user=user, settings=settings)
    item = await service.restore(memory_id)
    await db.commit()
    return _memory_out(item)


@router.post("/{memory_id}/delete", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: MemoryWriteRateLimit,
    force: bool = Query(False),
) -> None:
    service = MemoryService(db, user=user, settings=settings)
    await service.delete(memory_id, force=force)
    await db.commit()


@router.post("/{memory_id}/confirm", response_model=MemoryOut)
async def confirm_memory(
    memory_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: MemoryWriteRateLimit,
) -> MemoryOut:
    service = MemoryService(db, user=user, settings=settings)
    item = await service.confirm(memory_id)
    await db.commit()
    return _memory_out(item)


@router.post("/{memory_id}/dispute", response_model=MemoryOut)
async def dispute_memory(
    memory_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: MemoryWriteRateLimit,
) -> MemoryOut:
    service = MemoryService(db, user=user, settings=settings)
    item = await service.dispute(memory_id)
    await db.commit()
    return _memory_out(item)


@router.post("/{memory_id}/reject", response_model=MemoryOut)
async def reject_memory(
    memory_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: MemoryWriteRateLimit,
) -> MemoryOut:
    service = MemoryService(db, user=user, settings=settings)
    item = await service.reject(memory_id)
    await db.commit()
    return _memory_out(item)


@router.get("/{memory_id}/versions", response_model=list[MemoryVersionOut])
async def list_memory_versions(
    memory_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    include_sensitive: bool = Query(False),
) -> list[MemoryVersionOut]:
    service = MemoryService(db, user=user, settings=settings)
    rows = await service.versions(memory_id, include_sensitive=include_sensitive)
    if include_sensitive:
        await db.commit()
    return [_version_out(row) for row in rows]


@router.get("/{memory_id}/links", response_model=list[MemoryLinkOut])
async def list_memory_links(
    memory_id: uuid.UUID, db: DbSession, user: CurrentUser, settings: AppSettings
) -> list[MemoryLinkOut]:
    service = MemoryService(db, user=user, settings=settings)
    rows = await service.links(memory_id)
    return [_link_out(row) for row in rows]


@router.post("/{memory_id}/links", response_model=MemoryLinkOut)
async def create_memory_link(
    memory_id: uuid.UUID,
    payload: MemoryLinkCreate,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
    _csrf: CsrfProtected,
    _rate: MemoryWriteRateLimit,
) -> MemoryLinkOut:
    service = MemoryService(db, user=user, settings=settings)
    link = await service.link(memory_id, payload.target_id, payload.relation)
    await db.commit()
    return _link_out(link)
