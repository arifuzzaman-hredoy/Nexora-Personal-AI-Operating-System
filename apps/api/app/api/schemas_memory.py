"""Pydantic schemas for the Memory Management API.

Request models are strict (`extra="forbid"`); response models expose owner-safe
projections (redacted content, never the encrypted blob, never internal vector
columns).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CreateMemoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(..., min_length=1, max_length=64)
    content: str = Field(..., min_length=1, max_length=8000)
    kind: str = Field("fact")
    source_type: str = Field("user")
    source_id: str | None = Field(None, max_length=160)
    source_ref: str | None = Field(None, max_length=512)
    source_at: datetime | None = None
    confidence: float | None = Field(None, ge=0, le=1)
    verification_status: str | None = None
    sensitivity: str = Field("normal")
    expires_at: datetime | None = None
    retention: str = Field("permanent")
    metadata: dict[str, Any] | None = None


class OnboardingStatement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(..., min_length=1, max_length=64)
    content: str = Field(..., min_length=1, max_length=8000)
    kind: str = Field("fact")
    sensitivity: str = Field("normal")


class MemoryOnboardingRequest(BaseModel):
    """Owner-provided onboarding statements (Mission 5.6).

    Every field is optional and owner-authored. Nothing is inferred or
    seeded: only the exact statements supplied here are stored (as
    user-sourced, confirmed memories), with duplicate detection applied.
    """

    model_config = ConfigDict(extra="forbid")

    profile: str | None = Field(None, max_length=8000)
    education: str | None = Field(None, max_length=8000)
    career_goal: str | None = Field(None, max_length=8000)
    skills: list[str] = Field(default_factory=list, max_length=100)
    projects: list[str] = Field(default_factory=list, max_length=100)
    goals: list[str] = Field(default_factory=list, max_length=100)
    preferences: list[str] = Field(default_factory=list, max_length=100)
    statements: list[OnboardingStatement] = Field(default_factory=list, max_length=200)


class UpdateMemoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str | None = Field(None, min_length=1, max_length=8000)
    category: str | None = Field(None, min_length=1, max_length=64)
    kind: str | None = None
    sensitivity: str | None = None
    confidence: float | None = Field(None, ge=0, le=1)
    metadata: dict[str, Any] | None = None


class MemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    category: str
    kind: str
    content: str
    source_type: str
    source_id: str | None
    source_ref: str | None
    source_at: datetime | None
    confidence: float | None
    verification_status: str
    sensitivity: str
    version: int
    status: str
    expires_at: datetime | None
    retention: str
    archived_at: datetime | None
    deleted_at: datetime | None
    superseded_by: uuid.UUID | None
    metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class MemoryOnboardingResponse(BaseModel):
    created: list[MemoryOut]
    skipped_duplicates: list[str]
    created_count: int


class MemoryExportItem(BaseModel):
    """Owner-portable memory record (Mission 18 import/export).

    Content is the redacted projection; ``sensitive`` items are only included
    when the owner explicitly asks for them on export.
    """

    category: str
    kind: str
    content: str
    source_type: str
    source_ref: str | None = None
    source_at: datetime | None = None
    confidence: float | None = None
    verification_status: str
    sensitivity: str
    expires_at: datetime | None = None
    retention: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class MemoryExportOut(BaseModel):
    version: int = 1
    exported_at: datetime
    item_count: int
    items: list[MemoryExportItem]


class MemoryImportItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(..., min_length=1, max_length=64)
    content: str = Field(..., min_length=1, max_length=8000)
    kind: str = Field("fact")
    confidence: float | None = Field(None, ge=0, le=1)
    verification_status: str | None = None
    sensitivity: str = Field("normal")
    metadata: dict[str, Any] | None = None


class MemoryImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[MemoryImportItem] = Field(..., min_length=1, max_length=500)
    dry_run: bool = False


class MemoryImportResult(BaseModel):
    imported_count: int
    skipped_count: int
    skipped: list[dict[str, str]] = Field(default_factory=list)
    dry_run: bool = False


class MemoryVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    memory_id: uuid.UUID
    version: int
    category: str
    kind: str
    content: str
    confidence: float | None
    verification_status: str
    sensitivity: str
    metadata: dict[str, Any]
    reason: str | None
    actor_type: str | None
    actor_id: str | None
    created_at: datetime


class MemoryLinkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    memory_id: uuid.UUID
    target_memory_id: uuid.UUID
    relation: str
    user_id: uuid.UUID
    created_at: datetime


class MemoryConflictOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    memory_a_id: uuid.UUID
    memory_b_id: uuid.UUID
    status: str
    resolution: str | None
    resolved_by: uuid.UUID | None
    resolved_at: datetime | None
    note: str | None
    created_at: datetime
    updated_at: datetime


class MemorySearchResultOut(BaseModel):
    memory_id: uuid.UUID
    content: str
    score: float
    matched_by: str
    vector_sim: float
    keyword_rank: float
    category: str
    kind: str
    source_type: str
    verification_status: str
    confidence: float | None
    sensitivity: str


class MemoryLinkCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_id: uuid.UUID
    relation: str = "related"


class MemoryConflictResolve(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution: str
    note: str | None = Field(None, max_length=2000)
    merged_content: str | None = Field(None, min_length=1, max_length=8000)


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    filename: str
    media_type: str
    sha256: str
    size_bytes: int
    status: str
    error: str | None
    chunk_count: int
    metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class DocumentChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    user_id: uuid.UUID
    seq: int
    content: str
    content_redacted: str
    location: str | None
    embedding_model: str | None
    embedding_dim: int | None
    created_at: datetime
