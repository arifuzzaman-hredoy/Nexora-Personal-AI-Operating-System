"""Memory schema: items, versions, links, conflicts, documents, chunks.

Design follows `docs/MEMORY_ARCHITECTURE.md`:

* ``memory_items`` is the central table. Semantic facts, preferences, events,
  decisions, conversations and document insights are all rows distinguished by
  ``kind``, so the orchestrator and future packs share one retrieval path.
* Provenance is mandatory: ``source_type`` is NOT NULL, non-user sources require
  a confidence score, and ``source_at``/``source_ref`` keep the original claim.
* Verification is a first-class column; only explicit user confirmation (or a
  user-authored statement) may set ``confirmed``.
* ``memory_versions`` snapshots every mutation so nothing is silently overwritten.
* ``memory_links`` and ``memory_conflicts`` model relationships and contradictions
  without deleting the losing record.
* Embeddings are model-aware: each row records ``embedding_model`` and
  ``embedding_dim``, and the column is fixed-width (``EMBEDDING_DIMENSION``).
  Retrieval filters by model identity before any distance computation, so a
  future model with a different dimension cannot silently mix incompatible
  vectors — that requires a migration + re-embed (documented in the ADR).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, utcnow

# Fixed width of the pgvector column. Changing it requires a migration plus a
# re-embed; see the embedding ADR. Kept in one place so models and the migration
# agree.
EMBEDDING_DIMENSION = 384

JSON_DEFAULT = "{}"


class MemoryItem(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "memory_items"
    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('unverified','confirmed','disputed','rejected')",
            name="verification_valid",
        ),
        CheckConstraint(
            "sensitivity IN ('normal','private','sensitive')", name="sensitivity_valid"
        ),
        CheckConstraint("status IN ('active','archived','deleted')", name="status_valid"),
        CheckConstraint(
            "source_type IN ('user','import','ai','integration','document')", name="source_valid"
        ),
        CheckConstraint(
            "kind IN ('fact','preference','event','decision','conversation','insight',"
            "'note','goal','document')",
            name="kind_valid",
        ),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
        CheckConstraint("version >= 1", name="version_positive"),
        # A non-user source must carry a confidence score.
        CheckConstraint(
            "(source_type = 'user') OR (confidence IS NOT NULL)", name="confidence_required"
        ),
        Index("ix_memory_items_user_status", "user_id", "status", "created_at"),
        Index("ix_memory_items_user_category", "user_id", "category"),
        Index("ix_memory_items_user_kind", "user_id", "kind"),
        Index("ix_memory_items_user_verification", "user_id", "verification_status"),
        Index("ix_memory_items_superseded", "superseded_by"),
        Index("ix_memory_items_search", "search", postgresql_using="gin"),
        Index(
            "ix_memory_items_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
            postgresql_with={"m": 16, "ef_construction": 64},
        ),
        {"schema": "memory"},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="fact")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_redacted: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content_enc: Mapped[bytes | None] = mapped_column(nullable=True)

    source_type: Mapped[str] = mapped_column(String(24), nullable=False)
    source_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    source_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unverified", server_default="unverified"
    )
    sensitivity: Mapped[str] = mapped_column(
        String(16), nullable=False, default="normal", server_default="normal"
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", server_default="active"
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retention: Mapped[str] = mapped_column(String(24), nullable=False, default="permanent")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    superseded_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("memory.memory_items.id", ondelete="SET NULL"),
        nullable=True,
    )

    embedding_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    embedding_dim: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    embedding: Mapped[Any | None] = mapped_column(Vector(EMBEDDING_DIMENSION), nullable=True)
    search: Mapped[Any | None] = mapped_column(TSVECTOR, nullable=True)

    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default=JSON_DEFAULT
    )


class MemoryVersion(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "memory_versions"
    __table_args__ = (
        UniqueConstraint("memory_id", "version", name="uq_memory_versions_memory_version"),
        Index("ix_memory_versions_memory", "memory_id", "version"),
        {"schema": "memory"},
    )

    memory_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("memory.memory_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_enc: Mapped[bytes | None] = mapped_column(nullable=True)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(16), nullable=False)
    sensitivity: Mapped[str] = mapped_column(String(16), nullable=False)
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default=JSON_DEFAULT
    )
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actor_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class MemoryLink(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "memory_links"
    __table_args__ = (
        CheckConstraint(
            "relation IN ('related','contradicts','supersedes','parent','child')",
            name="relation_valid",
        ),
        UniqueConstraint(
            "memory_id",
            "target_memory_id",
            "relation",
            name="uq_memory_links_memory_target_relation",
        ),
        Index("ix_memory_links_memory", "memory_id"),
        {"schema": "memory"},
    )

    memory_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("memory.memory_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_memory_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("memory.memory_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    relation: Mapped[str] = mapped_column(String(24), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class MemoryConflict(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "memory_conflicts"
    __table_args__ = (
        CheckConstraint("status IN ('open','resolved')", name="conflict_status_valid"),
        CheckConstraint(
            "resolution IN ('kept_a','kept_b','merged','dismissed')", name="resolution_valid"
        ),
        UniqueConstraint("memory_a_id", "memory_b_id", name="uq_memory_conflicts_pair"),
        Index("ix_memory_conflicts_user_status", "user_id", "status"),
        {"schema": "memory"},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="CASCADE"), nullable=False
    )
    memory_a_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("memory.memory_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    memory_b_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("memory.memory_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="open", server_default="open"
    )
    resolution: Mapped[str | None] = mapped_column(String(16), nullable=True)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="SET NULL"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class Document(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','processing','ready','failed')", name="doc_status_valid"
        ),
        Index("ix_documents_user", "user_id", "created_at"),
        {"schema": "memory"},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="CASCADE"), nullable=False
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    media_type: Mapped[str] = mapped_column(
        String(128), nullable=False, default="application/octet-stream"
    )
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default=JSON_DEFAULT
    )


class DocumentChunk(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "seq", name="uq_document_chunks_doc_seq"),
        Index("ix_document_chunks_document", "document_id", "seq"),
        Index("ix_document_chunks_user", "user_id", "created_at"),
        Index("ix_document_chunks_search", "search", postgresql_using="gin"),
        Index(
            "ix_document_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
            postgresql_with={"m": 16, "ef_construction": 64},
        ),
        {"schema": "memory"},
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("memory.documents.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("core.users.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_redacted: Mapped[str] = mapped_column(Text, nullable=False, default="")
    location: Mapped[str | None] = mapped_column(String(160), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    embedding_dim: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    embedding: Mapped[Any | None] = mapped_column(Vector(EMBEDDING_DIMENSION), nullable=True)
    search: Mapped[Any | None] = mapped_column(TSVECTOR, nullable=True)
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default=JSON_DEFAULT
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
