"""Memory schema: items, versions, links, conflicts, documents, chunks.

Revision ID: 0004_memory
Revises: 0003_ai_step_status
Create Date: 2026-12-08

Creates the ``memory`` schema and the central memory/knowledge tables described
in `docs/MEMORY_ARCHITECTURE.md`. Embeddings use fixed-width ``vector(384)``
columns with HNSW indexes; full-text search uses ``tsvector`` with GIN indexes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0004_memory"
down_revision: str | None = "0003_ai_step_status"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS memory")

    op.create_table(
        "documents",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("media_type", sa.String(length=128), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("error", sa.String(length=255), nullable=True),
        sa.Column("chunk_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "metadata", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending','processing','ready','failed')",
            name=op.f("ck_documents_doc_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["core.users.id"],
            name=op.f("fk_documents_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
        sa.UniqueConstraint("sha256", name=op.f("uq_documents_sha256")),
        schema="memory",
    )
    op.create_index(
        "ix_documents_user", "documents", ["user_id", "created_at"], unique=False, schema="memory"
    )
    op.create_table(
        "memory_items",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_redacted", sa.Text(), nullable=False),
        sa.Column("content_enc", sa.LargeBinary(), nullable=True),
        sa.Column("source_type", sa.String(length=24), nullable=False),
        sa.Column("source_id", sa.String(length=160), nullable=True),
        sa.Column("source_ref", sa.Text(), nullable=True),
        sa.Column("source_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("confidence", sa.Numeric(precision=3, scale=2), nullable=True),
        sa.Column(
            "verification_status", sa.String(length=16), server_default="unverified", nullable=False
        ),
        sa.Column("sensitivity", sa.String(length=16), server_default="normal", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("status", sa.String(length=16), server_default="active", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retention", sa.String(length=24), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("superseded_by", sa.UUID(), nullable=True),
        sa.Column("embedding_model", sa.String(length=64), nullable=True),
        sa.Column("embedding_dim", sa.SmallInteger(), nullable=True),
        sa.Column("embedding", Vector(dim=384), nullable=True),
        sa.Column("search", postgresql.TSVECTOR(), nullable=True),
        sa.Column(
            "metadata", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(source_type = 'user') OR (confidence IS NOT NULL)",
            name=op.f("ck_memory_items_confidence_required"),
        ),
        sa.CheckConstraint(
            "kind IN ('fact','preference','event','decision','conversation','insight','note','goal','document')",
            name=op.f("ck_memory_items_kind_valid"),
        ),
        sa.CheckConstraint(
            "sensitivity IN ('normal','private','sensitive')",
            name=op.f("ck_memory_items_sensitivity_valid"),
        ),
        sa.CheckConstraint(
            "source_type IN ('user','import','ai','integration','document')",
            name=op.f("ck_memory_items_source_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('active','archived','deleted')", name=op.f("ck_memory_items_status_valid")
        ),
        sa.CheckConstraint(
            "verification_status IN ('unverified','confirmed','disputed','rejected')",
            name=op.f("ck_memory_items_verification_valid"),
        ),
        sa.CheckConstraint(
            "confidence >= 0 AND confidence <= 1", name=op.f("ck_memory_items_confidence_range")
        ),
        sa.CheckConstraint("version >= 1", name=op.f("ck_memory_items_version_positive")),
        sa.ForeignKeyConstraint(
            ["superseded_by"],
            ["memory.memory_items.id"],
            name=op.f("fk_memory_items_superseded_by_memory_items"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["core.users.id"],
            name=op.f("fk_memory_items_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_memory_items")),
        schema="memory",
    )
    op.create_index(
        "ix_memory_items_embedding",
        "memory_items",
        ["embedding"],
        unique=False,
        schema="memory",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
        postgresql_with={"m": 16, "ef_construction": 64},
    )
    op.create_index(
        "ix_memory_items_search",
        "memory_items",
        ["search"],
        unique=False,
        schema="memory",
        postgresql_using="gin",
    )
    op.create_index(
        "ix_memory_items_superseded",
        "memory_items",
        ["superseded_by"],
        unique=False,
        schema="memory",
    )
    op.create_index(
        "ix_memory_items_user_category",
        "memory_items",
        ["user_id", "category"],
        unique=False,
        schema="memory",
    )
    op.create_index(
        "ix_memory_items_user_kind",
        "memory_items",
        ["user_id", "kind"],
        unique=False,
        schema="memory",
    )
    op.create_index(
        "ix_memory_items_user_status",
        "memory_items",
        ["user_id", "status", "created_at"],
        unique=False,
        schema="memory",
    )
    op.create_index(
        "ix_memory_items_user_verification",
        "memory_items",
        ["user_id", "verification_status"],
        unique=False,
        schema="memory",
    )
    op.create_table(
        "document_chunks",
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_redacted", sa.Text(), nullable=False),
        sa.Column("location", sa.String(length=160), nullable=True),
        sa.Column("embedding_model", sa.String(length=64), nullable=True),
        sa.Column("embedding_dim", sa.SmallInteger(), nullable=True),
        sa.Column("embedding", Vector(dim=384), nullable=True),
        sa.Column("search", postgresql.TSVECTOR(), nullable=True),
        sa.Column(
            "metadata", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["memory.documents.id"],
            name=op.f("fk_document_chunks_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["core.users.id"],
            name=op.f("fk_document_chunks_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_chunks")),
        sa.UniqueConstraint("document_id", "seq", name="uq_document_chunks_doc_seq"),
        schema="memory",
    )
    op.create_index(
        "ix_document_chunks_document",
        "document_chunks",
        ["document_id", "seq"],
        unique=False,
        schema="memory",
    )
    op.create_index(
        "ix_document_chunks_embedding",
        "document_chunks",
        ["embedding"],
        unique=False,
        schema="memory",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
        postgresql_with={"m": 16, "ef_construction": 64},
    )
    op.create_index(
        "ix_document_chunks_search",
        "document_chunks",
        ["search"],
        unique=False,
        schema="memory",
        postgresql_using="gin",
    )
    op.create_index(
        "ix_document_chunks_user",
        "document_chunks",
        ["user_id", "created_at"],
        unique=False,
        schema="memory",
    )
    op.create_table(
        "memory_conflicts",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("memory_a_id", sa.UUID(), nullable=False),
        sa.Column("memory_b_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="open", nullable=False),
        sa.Column("resolution", sa.String(length=16), nullable=True),
        sa.Column("resolved_by", sa.UUID(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "resolution IN ('kept_a','kept_b','merged','dismissed')",
            name=op.f("ck_memory_conflicts_resolution_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('open','resolved')", name=op.f("ck_memory_conflicts_conflict_status_valid")
        ),
        sa.ForeignKeyConstraint(
            ["memory_a_id"],
            ["memory.memory_items.id"],
            name=op.f("fk_memory_conflicts_memory_a_id_memory_items"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["memory_b_id"],
            ["memory.memory_items.id"],
            name=op.f("fk_memory_conflicts_memory_b_id_memory_items"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["resolved_by"],
            ["core.users.id"],
            name=op.f("fk_memory_conflicts_resolved_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["core.users.id"],
            name=op.f("fk_memory_conflicts_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_memory_conflicts")),
        sa.UniqueConstraint("memory_a_id", "memory_b_id", name="uq_memory_conflicts_pair"),
        schema="memory",
    )
    op.create_index(
        "ix_memory_conflicts_user_status",
        "memory_conflicts",
        ["user_id", "status"],
        unique=False,
        schema="memory",
    )
    op.create_table(
        "memory_links",
        sa.Column("memory_id", sa.UUID(), nullable=False),
        sa.Column("target_memory_id", sa.UUID(), nullable=False),
        sa.Column("relation", sa.String(length=24), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.CheckConstraint(
            "relation IN ('related','contradicts','supersedes','parent','child')",
            name=op.f("ck_memory_links_relation_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["memory_id"],
            ["memory.memory_items.id"],
            name=op.f("fk_memory_links_memory_id_memory_items"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["target_memory_id"],
            ["memory.memory_items.id"],
            name=op.f("fk_memory_links_target_memory_id_memory_items"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["core.users.id"],
            name=op.f("fk_memory_links_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_memory_links")),
        sa.UniqueConstraint(
            "memory_id",
            "target_memory_id",
            "relation",
            name="uq_memory_links_memory_target_relation",
        ),
        schema="memory",
    )
    op.create_index(
        "ix_memory_links_memory", "memory_links", ["memory_id"], unique=False, schema="memory"
    )
    op.create_table(
        "memory_versions",
        sa.Column("memory_id", sa.UUID(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_enc", sa.LargeBinary(), nullable=True),
        sa.Column("confidence", sa.Numeric(precision=3, scale=2), nullable=True),
        sa.Column("verification_status", sa.String(length=16), nullable=False),
        sa.Column("sensitivity", sa.String(length=16), nullable=False),
        sa.Column(
            "metadata", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("reason", sa.String(length=64), nullable=True),
        sa.Column("actor_type", sa.String(length=16), nullable=True),
        sa.Column("actor_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["memory_id"],
            ["memory.memory_items.id"],
            name=op.f("fk_memory_versions_memory_id_memory_items"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_memory_versions")),
        sa.UniqueConstraint("memory_id", "version", name="uq_memory_versions_memory_version"),
        schema="memory",
    )
    op.create_index(
        "ix_memory_versions_memory",
        "memory_versions",
        ["memory_id", "version"],
        unique=False,
        schema="memory",
    )
    # ### end Alembic commands ###


def downgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_index("ix_memory_versions_memory", table_name="memory_versions", schema="memory")
    op.drop_table("memory_versions", schema="memory")
    op.drop_index("ix_memory_links_memory", table_name="memory_links", schema="memory")
    op.drop_table("memory_links", schema="memory")
    op.drop_index("ix_memory_conflicts_user_status", table_name="memory_conflicts", schema="memory")
    op.drop_table("memory_conflicts", schema="memory")
    op.drop_index("ix_document_chunks_user", table_name="document_chunks", schema="memory")
    op.drop_index(
        "ix_document_chunks_search",
        table_name="document_chunks",
        schema="memory",
        postgresql_using="gin",
    )
    op.drop_index(
        "ix_document_chunks_embedding",
        table_name="document_chunks",
        schema="memory",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
        postgresql_with={"m": 16, "ef_construction": 64},
    )
    op.drop_index("ix_document_chunks_document", table_name="document_chunks", schema="memory")
    op.drop_table("document_chunks", schema="memory")
    op.drop_index("ix_memory_items_user_verification", table_name="memory_items", schema="memory")
    op.drop_index("ix_memory_items_user_status", table_name="memory_items", schema="memory")
    op.drop_index("ix_memory_items_user_kind", table_name="memory_items", schema="memory")
    op.drop_index("ix_memory_items_user_category", table_name="memory_items", schema="memory")
    op.drop_index("ix_memory_items_superseded", table_name="memory_items", schema="memory")
    op.drop_index(
        "ix_memory_items_search", table_name="memory_items", schema="memory", postgresql_using="gin"
    )
    op.drop_index(
        "ix_memory_items_embedding",
        table_name="memory_items",
        schema="memory",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
        postgresql_with={"m": 16, "ef_construction": 64},
    )
    op.drop_table("memory_items", schema="memory")
    op.drop_index("ix_documents_user", table_name="documents", schema="memory")
    op.drop_table("documents", schema="memory")
    # ### end Alembic commands ###
