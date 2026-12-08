"""Document ingestion: extraction, chunking, hashing, dedupe, lifecycle.

Only explicitly uploaded bytes are ever processed; no filesystem path is opened
(so there is no path-traversal surface), and uploaded content is treated as
untrusted — extracted text is never executed and is redacted before embedding.
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingProvider, resolve_embedding_provider
from app.core.config import Settings
from app.core.errors import Conflict, ValidationFailed
from app.core.logging import get_logger, redact
from app.modules.audit import service as audit
from app.modules.memory.models import EMBEDDING_DIMENSION, Document, DocumentChunk
from app.modules.users.models import User

logger = get_logger("nexora.memory.documents")

MAX_FILE_BYTES = 20 * 1024 * 1024  # 20 MB
EXTRACT_TIMEOUT_SECONDS = 30.0
CHUNK_SIZE = 500
CHUNK_OVERLAP = 80

_TEXT_MEDIA = {"text/plain", "text/markdown", "text/x-markdown"}
_DOCX_MEDIA = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
}


class UnsupportedFormat(ValidationFailed):
    code = "UNSUPPORTED_FORMAT"


class ExtractionFailed(ValidationFailed):
    code = "EXTRACTION_FAILED"


def media_type_for(filename: str) -> str:
    lowered = filename.lower()
    if lowered.endswith(".pdf"):
        return "application/pdf"
    if lowered.endswith(".docx"):
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if lowered.endswith((".txt",)):
        return "text/plain"
    if lowered.endswith((".md", ".markdown")):
        return "text/markdown"
    if lowered.endswith(".csv"):
        return "text/csv"
    if lowered.endswith(".json"):
        return "application/json"
    return "application/octet-stream"


def _extract_pdf(data: bytes) -> list[tuple[str, str | None]]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages: list[tuple[str, str | None]] = []
    for index, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append((text, f"page {index}"))
    return pages


def _extract_docx(data: bytes) -> list[tuple[str, str | None]]:
    import docx

    document = docx.Document(io.BytesIO(data))
    paragraphs = [p.text for p in document.paragraphs if p.text.strip()]
    return [(("\n".join(paragraphs)), "document")] if paragraphs else []


def _extract_plain(data: bytes) -> list[tuple[str, str | None]]:
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ExtractionFailed("Could not decode the text file")
    return [(text, None)] if text.strip() else []


def _extract_csv(data: bytes) -> list[tuple[str, str | None]]:
    text = data.decode("utf-8", errors="replace")
    reader = csv.reader(io.StringIO(text))
    rows = ["\t".join(row) for row in reader]
    return [("\n".join(rows), None)] if rows else []


def _extract_json(data: bytes) -> list[tuple[str, str | None]]:
    text = data.decode("utf-8", errors="replace")
    payload = json.loads(text)
    if isinstance(payload, list):
        blocks = [json.dumps(item, ensure_ascii=False, indent=2) for item in payload]
    else:
        blocks = [json.dumps(payload, ensure_ascii=False, indent=2)]
    return [(block, None) for block in blocks if block.strip()]


def extract_text(
    filename: str, media_type: str, data: bytes
) -> list[tuple[str, str | None]]:
    """Return a list of (text, location) pairs for a document's sections."""
    if media_type == "application/pdf":
        return _extract_pdf(data)
    if media_type in _DOCX_MEDIA:
        return _extract_docx(data)
    if media_type == "text/csv":
        return _extract_csv(data)
    if media_type == "application/json":
        return _extract_json(data)
    if media_type in _TEXT_MEDIA or filename.lower().endswith((".txt", ".md", ".markdown")):
        return _extract_plain(data)
    raise UnsupportedFormat(f"Unsupported file type: {media_type}")


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    text = " ".join(text.split())
    if len(text) <= size:
        return [text] if text else []
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            # Break at a whitespace boundary near the end.
            boundary = text.rfind(" ", start + size // 2, end)
            if boundary != -1:
                end = boundary
        chunks.append(text[start:end].strip())
        start = max(end - overlap, start + 1)
    return [chunk for chunk in chunks if chunk]


async def ingest(
    db: AsyncSession,
    *,
    user: User,
    settings: Settings,
    filename: str,
    media_type: str | None,
    data: bytes,
    provider: EmbeddingProvider | None = None,
) -> Document:
    if len(data) > MAX_FILE_BYTES:
        raise ValidationFailed(f"File exceeds the {MAX_FILE_BYTES // (1024 * 1024)} MB limit")
    if not filename or len(filename) > 255:
        raise ValidationFailed("Invalid filename")

    provider = provider or await resolve_embedding_provider(db, settings)
    media_type = media_type or media_type_for(filename)
    digest = hashlib.sha256(data).hexdigest()

    existing = await db.scalar(select(Document).where(Document.sha256 == digest))
    if existing is not None:
        raise Conflict(
            "This document was already ingested",
            code="DUPLICATE_DOCUMENT",
            details={"existing_id": str(existing.id), "filename": existing.filename},
        )

    document = Document(
        user_id=user.id,
        filename=filename,
        media_type=media_type,
        sha256=digest,
        size_bytes=len(data),
        status="pending",
    )
    db.add(document)
    await db.flush()
    document.status = "processing"
    await db.flush()

    try:
        sections = await asyncio.wait_for(
            asyncio.to_thread(extract_text, filename, media_type, data),
            timeout=EXTRACT_TIMEOUT_SECONDS,
        )
        chunks: list[tuple[str, str | None]] = []
        for text, location in sections:
            for chunk in chunk_text(text):
                chunks.append((chunk, location))

        if not chunks:
            raise ExtractionFailed("No text could be extracted from this file")

        vectors = await provider.embed([redact(chunk) for chunk, _ in chunks])
        if any(len(v) != EMBEDDING_DIMENSION for v in vectors):
            raise ValidationFailed("Embedding dimension mismatch")

        for seq, ((chunk, location), vector) in enumerate(
            zip(chunks, vectors, strict=True), start=1
        ):
            redacted = redact(chunk)
            db.add(
                DocumentChunk(
                    document_id=document.id,
                    user_id=user.id,
                    seq=seq,
                    content=chunk,
                    content_redacted=redacted,
                    location=location,
                    embedding_model=provider.model,
                    embedding_dim=EMBEDDING_DIMENSION,
                    embedding=vector,
                    search=func.to_tsvector("english", redacted),
                )
            )

        document.status = "ready"
        document.chunk_count = len(chunks)
        await db.flush()
        await audit.record(
            db,
            actor_type="user",
            actor_id=str(user.id),
            action="document.ingested",
            outcome="allowed",
            target_type="document",
            target_id=str(document.id),
            level=1,
            meta={"filename": filename, "chunks": len(chunks), "sha256": digest},
        )
        return document
    except TimeoutError as exc:
        document.status = "failed"
        document.error = "Processing timed out"
        await db.flush()
        await audit.record(
            db,
            actor_type="user",
            actor_id=str(user.id),
            action="document.failed",
            outcome="failed",
            target_type="document",
            target_id=str(document.id),
            meta={"reason": "timeout"},
        )
        raise ExtractionFailed("Processing timed out") from exc
    except ValidationFailed:
        document.status = "failed"
        document.error = "Extraction failed"
        await db.flush()
        raise
    except Exception as exc:  # pragma: no cover - defensive
        logger.exception("document_ingestion_failed", document_id=str(document.id))
        document.status = "failed"
        document.error = "Extraction failed"
        await db.flush()
        await audit.record(
            db,
            actor_type="user",
            actor_id=str(user.id),
            action="document.failed",
            outcome="failed",
            target_type="document",
            target_id=str(document.id),
            meta={"reason": type(exc).__name__},
        )
        raise ExtractionFailed("Could not process this document") from exc


async def list_documents(
    db: AsyncSession, *, user_id: uuid.UUID, cursor: Any = None, limit: int = 50
) -> list[Document]:
    stmt = (
        select(Document)
        .where(Document.user_id == user_id)
        .order_by(Document.created_at.desc())
        .limit(max(1, min(limit, 100)))
    )
    return list((await db.scalars(stmt)).all())


async def get_document(db: AsyncSession, *, user_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    document = await db.get(Document, document_id)
    if document is None or document.user_id != user_id:
        from app.core.errors import NotFound

        raise NotFound("Document not found")
    return document


async def delete_document(
    db: AsyncSession, *, user: User, document: Document
) -> None:
    await db.delete(document)  # cascades to document_chunks
    await audit.record(
        db,
        actor_type="user",
        actor_id=str(user.id),
        action="document.deleted",
        outcome="allowed",
        target_type="document",
        target_id=str(document.id),
        level=2,
        meta={"filename": document.filename},
    )


async def list_chunks(
    db: AsyncSession, *, document: Document, limit: int = 500
) -> list[DocumentChunk]:
    rows = await db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == document.id)
        .order_by(DocumentChunk.seq)
        .limit(max(1, min(limit, 1000)))
    )
    return list(rows.all())
