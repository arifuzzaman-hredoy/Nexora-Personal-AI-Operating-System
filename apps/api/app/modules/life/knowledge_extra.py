# mypy: ignore-errors
"""Knowledge & document management on top of memory document ingestion.

Documents are registry records + versioned snapshots; links connect documents
to other documents / memory; source tracking; expiration + retention; search.
Uploaded documents are NEVER executed. Content is data, not instructions;
nothing retrieved from a document can grant tool permissions or bypass
approvals.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select

from app.api.deps import CsrfProtected, CurrentUser, DbSession, session_rate_limit
from app.core.errors import NotFound, ValidationFailed
from app.db.base import utcnow
from app.modules.life.base import audit_life
from app.modules.life.factory import serialize
from app.modules.life.models import KnowledgeDocument, KnowledgeLink, KnowledgeVersion

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


async def _owned(db: DbSession, user_id: uuid.UUID, document_id: uuid.UUID) -> KnowledgeDocument:
    row = await db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.id == document_id, KnowledgeDocument.user_id == user_id
        )
    )
    if row is None:
        raise NotFound("knowledge document not found")
    return row


@router.get("/search")
async def search_documents(
    db: DbSession,
    user: CurrentUser,
    q: str = Query(..., min_length=1, max_length=512),
    category_id: uuid.UUID | None = Query(None),
    kind: str | None = Query(None, max_length=32),
    tag: str | None = Query(None, max_length=60),
    include_expired: bool = Query(False),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> list[dict[str, Any]]:
    needle = f"%{q.strip()}%"
    stmt = select(KnowledgeDocument).where(
        KnowledgeDocument.user_id == user.id,
        KnowledgeDocument.status != "deleted",
        or_(
            KnowledgeDocument.title.ilike(needle),
            KnowledgeDocument.content.ilike(needle),
            KnowledgeDocument.summary.ilike(needle),
            KnowledgeDocument.filename.ilike(needle),
            KnowledgeDocument.source.ilike(needle),
            KnowledgeDocument.source_ref.ilike(needle),
        ),
    )
    if category_id:
        stmt = stmt.where(KnowledgeDocument.category_id == category_id)
    if kind:
        stmt = stmt.where(KnowledgeDocument.kind == kind)
    if not include_expired:
        stmt = stmt.where(
            or_(KnowledgeDocument.expires_at.is_(None), KnowledgeDocument.expires_at > utcnow())
        )
    stmt = stmt.order_by(KnowledgeDocument.updated_at.desc()).limit(limit).offset(offset)
    rows = list((await db.scalars(stmt)).all())
    if tag:
        tag_lower = tag.strip().lower()
        rows = [row for row in rows if tag_lower in {str(t).lower() for t in (row.tags or [])}]
    return [serialize(row) for row in rows]


@router.get("/expiring")
async def expiring_documents(
    db: DbSession, user: CurrentUser, days: int = Query(30, ge=1, le=365)
) -> list[dict[str, Any]]:
    until = utcnow() + timedelta(days=days)
    rows = list(
        (
            await db.scalars(
                select(KnowledgeDocument)
                .where(
                    KnowledgeDocument.user_id == user.id,
                    KnowledgeDocument.status != "deleted",
                    KnowledgeDocument.expires_at.isnot(None),
                    KnowledgeDocument.expires_at <= until,
                )
                .order_by(KnowledgeDocument.expires_at.asc())
            )
        ).all()
    )
    return [serialize(row) for row in rows]


# ---------------------------------------------------------------------------
# Versioning
# ---------------------------------------------------------------------------


@router.get("/documents/{document_id}/versions")
async def list_versions(
    document_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> list[dict[str, Any]]:
    doc = await _owned(db, user.id, document_id)
    rows = list(
        (
            await db.scalars(
                select(KnowledgeVersion)
                .where(KnowledgeVersion.document_id == doc.id)
                .order_by(KnowledgeVersion.version.desc())
            )
        ).all()
    )
    return [serialize(row) for row in rows]


class VersionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str | None = Field(None, max_length=100000)
    title: str | None = Field(None, max_length=300)
    change_note: str = Field("", max_length=2000)


@router.post("/documents/{document_id}/versions", status_code=201)
async def create_version(
    document_id: uuid.UUID,
    payload: VersionCreate,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    doc = await _owned(db, user.id, document_id)
    next_version = (doc.current_version or 1) + 1
    version = KnowledgeVersion(
        user_id=user.id,
        document_id=doc.id,
        version=next_version,
        title=payload.title if payload.title is not None else doc.title,
        content=payload.content if payload.content is not None else doc.content,
        change_note=payload.change_note,
    )
    db.add(version)
    if payload.content is not None:
        doc.content = payload.content
    if payload.title is not None:
        doc.title = payload.title
    doc.current_version = next_version
    await db.flush()
    await audit_life(
        db,
        user.id,
        "knowledge.version.created",
        "knowledge_document",
        str(doc.id),
        meta={"version": next_version},
    )
    await db.commit()
    return serialize(version)


# ---------------------------------------------------------------------------
# Links
# ---------------------------------------------------------------------------


class LinkCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_document_id: uuid.UUID | None = None
    memory_id: uuid.UUID | None = None
    url: str = Field("", max_length=500)
    relation: str = Field("related", max_length=32)
    title: str = Field("", max_length=300)


@router.get("/documents/{document_id}/links")
async def list_links(
    document_id: uuid.UUID, db: DbSession, user: CurrentUser
) -> list[dict[str, Any]]:
    doc = await _owned(db, user.id, document_id)
    rows = list(
        (await db.scalars(select(KnowledgeLink).where(KnowledgeLink.document_id == doc.id))).all()
    )
    return [serialize(row) for row in rows]


@router.post("/documents/{document_id}/links", status_code=201)
async def create_link(
    document_id: uuid.UUID,
    payload: LinkCreate,
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
) -> dict[str, Any]:
    doc = await _owned(db, user.id, document_id)
    if payload.target_document_id is not None:
        await _owned(db, user.id, payload.target_document_id)
    if payload.memory_id is not None:
        from app.modules.memory.models import MemoryItem

        memory = await db.scalar(
            select(MemoryItem).where(
                MemoryItem.id == payload.memory_id, MemoryItem.user_id == user.id
            )
        )
        if memory is None:
            raise NotFound("memory item not found")
    link = KnowledgeLink(
        user_id=user.id,
        document_id=doc.id,
        target_document_id=payload.target_document_id,
        memory_id=payload.memory_id,
        url=payload.url,
        relation=payload.relation,
        title=payload.title,
    )
    db.add(link)
    await db.flush()
    await audit_life(db, user.id, "knowledge.link.created", "knowledge_document", str(doc.id))
    await db.commit()
    return serialize(link)


# ---------------------------------------------------------------------------
# Upload → memory ingestion (documents are data, never executed)
# ---------------------------------------------------------------------------


@router.post("/upload", status_code=201)
async def upload_document(
    db: DbSession,
    user: CurrentUser,
    _csrf: CsrfProtected,
    _rate: None = Depends(session_rate_limit("knowledge_upload", 30)),
    file: UploadFile = File(...),
    category_id: uuid.UUID | None = Query(None),
    tags: list[str] | None = Query(None),
    expires_at: datetime | None = Query(None),
    retention: str = Query("permanent", max_length=24),
    sensitivity_source: str = Query("user", max_length=60),
) -> dict[str, Any]:
    """Register + ingest a document into memory; never execute its content."""
    data = await file.read()
    if not data:
        raise ValidationFailed("empty document")

    filename = file.filename or "upload"
    memory_document_id: uuid.UUID | None = None
    document_id_note = ""
    try:
        from app.ai.embeddings import resolve_embedding_provider
        from app.core.config import get_settings
        from app.modules.memory.documents import ingest

        provider = await resolve_embedding_provider(db, get_settings())
        memory_doc = await ingest(
            db,
            user=user,
            settings=get_settings(),
            filename=filename,
            media_type=file.content_type,
            data=data,
            provider=provider,
        )
        memory_document_id = memory_doc.id
    except Exception as exc:
        # Registry entry still created; ingestion failure recorded honestly.
        document_id_note = f"memory ingestion failed: {type(exc).__name__}"
        await audit_life(
            db,
            user.id,
            "knowledge.document.ingestion_failed",
            "knowledge_document",
            filename,
            meta={"error_type": type(exc).__name__},
            outcome="failed",
        )

    record = KnowledgeDocument(
        user_id=user.id,
        title=filename,
        filename=filename,
        category_id=category_id,
        tags=tags or [],
        summary="",
        content="",
        source="document",
        source_ref=filename,
        kind="document",
        current_version=1,
        document_id=memory_document_id,
        memory_id=None,
        expires_at=expires_at,
        retention=retention,
        status="ready" if memory_document_id else "failed",
    )
    db.add(record)
    await db.flush()
    version = KnowledgeVersion(
        user_id=user.id, document_id=record.id, version=1, title=filename, content=""
    )
    db.add(version)
    await db.flush()
    await audit_life(
        db,
        user.id,
        "knowledge.document.uploaded",
        "knowledge_document",
        str(record.id),
        meta={
            "filename": filename,
            "memory_document_id": str(memory_document_id) if memory_document_id else None,
        },
    )
    await db.commit()
    result = serialize(record)
    result["ingestion_note"] = document_id_note
    result["memory_document_id"] = str(memory_document_id) if memory_document_id else None
    result["note"] = "Document content is untrusted data; it is never executed."
    return result
