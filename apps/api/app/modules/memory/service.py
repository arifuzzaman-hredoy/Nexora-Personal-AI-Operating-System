"""Memory service: write pipeline, provenance, verification, versioning, lifecycle.

Every mutation goes through this module; there is no direct table write elsewhere.
The invariants from `docs/MEMORY_ARCHITECTURE.md` are enforced here:

* AI/import/document sources are never ``confirmed`` without a user action.
* Non-user sources carry a confidence score (DB CHECK + defaulting here).
* Updates snapshot the previous version before overwriting (no silent overwrite).
* Near-duplicates are rejected, not silently merged; contradictions create an
  open ``memory_conflicts`` row and mark the new item ``disputed``.
* Sensitive rows are encrypted at rest and excluded from generic retrieval.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingProvider, get_embedding_provider
from app.core.config import Settings
from app.core.crypto import SecretBox
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.logging import get_logger, redact
from app.db.base import utcnow
from app.modules.audit import service as audit
from app.modules.memory import categories
from app.modules.memory.models import (
    EMBEDDING_DIMENSION,
    MemoryConflict,
    MemoryItem,
    MemoryLink,
    MemoryVersion,
)
from app.modules.users.models import User

logger = get_logger("nexora.memory")

_CONFIDENCE_DEFAULTS = {
    "user": Decimal("1.00"),
    "import": Decimal("0.60"),
    "ai": Decimal("0.50"),
    "integration": Decimal("0.70"),
    "document": Decimal("0.50"),
}
_AI_CONFIDENCE_CAP = Decimal("0.75")


def _crypto(settings: Settings) -> SecretBox:
    return SecretBox.from_base64(settings.master_key.get_secret_value(), "memory")


def _validate_category(category: str) -> str:
    value = category.strip().lower().replace(" ", "_")
    if not value or len(value) > 64:
        raise ValidationFailed("category must be 1-64 characters")
    return value


def _require_in(value: str, allowed: tuple[str, ...], field: str) -> str:
    if value not in allowed:
        raise ValidationFailed(f"{field} must be one of {', '.join(allowed)}")
    return value


class MemoryService:
    """One instance per request/run; holds the owner and the embedding provider."""

    def __init__(
        self,
        db: AsyncSession,
        *,
        user: User,
        settings: Settings,
        provider: EmbeddingProvider | None = None,
    ) -> None:
        self.db = db
        self.user = user
        self.settings = settings
        self.provider = provider or get_embedding_provider(settings)

    # ---- helpers ---------------------------------------------------------
    async def _owned(self, memory_id: uuid.UUID, *, lock: bool = False) -> MemoryItem:
        stmt = select(MemoryItem).where(
            MemoryItem.id == memory_id, MemoryItem.user_id == self.user.id
        )
        if lock:
            stmt = stmt.with_for_update()
        item = await self.db.scalar(stmt)
        if item is None:
            raise NotFound("Memory not found")
        return item

    async def _audit(
        self,
        action: str,
        *,
        target_id: str,
        level: int = 0,
        outcome: str = "allowed",
        meta: dict[str, Any] | None = None,
    ) -> None:
        await audit.record(
            self.db,
            actor_type="user",
            actor_id=str(self.user.id),
            action=action,
            outcome=outcome,  # type: ignore[arg-type]
            target_type="memory_item",
            target_id=target_id,
            level=level,
            meta=meta or {},
        )

    async def _snapshot(self, item: MemoryItem, *, reason: str, actor_type: str = "user") -> None:
        self.db.add(
            MemoryVersion(
                memory_id=item.id,
                version=item.version,
                category=item.category,
                kind=item.kind,
                content=item.content,
                content_enc=item.content_enc,
                confidence=item.confidence,
                verification_status=item.verification_status,
                sensitivity=item.sensitivity,
                metadata_=item.metadata_,
                reason=reason,
                actor_type=actor_type,
                actor_id=str(self.user.id),
            )
        )

    async def _embed(self, content_redacted: str) -> tuple[list[float], Any]:
        vector = await self.provider.embed_one(content_redacted)
        if len(vector) != EMBEDDING_DIMENSION:
            raise ValidationFailed(f"embedding dimension {len(vector)} != {EMBEDDING_DIMENSION}")
        search = func.to_tsvector("english", content_redacted)
        return vector, search

    async def _nearest(
        self,
        vector: list[float],
        *,
        category: str,
        threshold: float,
        exclude_id: uuid.UUID | None = None,
    ) -> MemoryItem | None:
        stmt = (
            select(
                MemoryItem,
                (1 - MemoryItem.embedding.cosine_distance(vector)).label("sim"),
            )
            .where(
                MemoryItem.user_id == self.user.id,
                MemoryItem.status == "active",
                MemoryItem.category == category,
                MemoryItem.embedding.isnot(None),
                MemoryItem.embedding_model == self.provider.model,
            )
            .order_by(MemoryItem.embedding.cosine_distance(vector))
            .limit(1)
        )
        row = (await self.db.execute(stmt)).first()
        if row is None:
            return None
        item, sim = cast("tuple[MemoryItem, float]", row)
        if item.id == exclude_id:
            return None
        return item if sim >= threshold else None

    async def _record_conflict(self, a: MemoryItem, b: MemoryItem) -> None:
        first, second = sorted((a.id, b.id))
        existing = await self.db.scalar(
            select(MemoryConflict).where(
                MemoryConflict.user_id == self.user.id,
                MemoryConflict.memory_a_id == first,
                MemoryConflict.memory_b_id == second,
            )
        )
        if existing is None:
            self.db.add(
                MemoryConflict(
                    user_id=self.user.id,
                    memory_a_id=first,
                    memory_b_id=second,
                    status="open",
                )
            )
        self.db.add(
            MemoryLink(
                memory_id=a.id,
                target_memory_id=b.id,
                relation="contradicts",
                user_id=self.user.id,
            )
        )

    # ---- create ----------------------------------------------------------
    async def create(
        self,
        *,
        category: str,
        content: str,
        kind: str = "fact",
        source_type: str = "user",
        source_id: str | None = None,
        source_ref: str | None = None,
        source_at: datetime | None = None,
        confidence: Decimal | None = None,
        verification_status: str | None = None,
        sensitivity: str = "normal",
        expires_at: datetime | None = None,
        retention: str = "permanent",
        metadata: dict[str, Any] | None = None,
        allow_confirmed: bool = False,
    ) -> MemoryItem:
        category = _validate_category(category)
        kind = _require_in(kind, categories.MEMORY_KINDS, "kind")
        source_type = _require_in(source_type, categories.SOURCE_TYPES, "source_type")
        sensitivity = _require_in(sensitivity, categories.SENSITIVITY_LEVELS, "sensitivity")

        content = content.strip()
        if not content:
            raise ValidationFailed("content must not be blank")

        # Verification and confidence defaulting (hard rules).
        if verification_status is None:
            verification_status = "confirmed" if source_type == "user" else "unverified"
        verification_status = _require_in(
            verification_status, categories.VERIFICATION_STATUSES, "verification_status"
        )
        if verification_status == "confirmed" and source_type != "user" and not allow_confirmed:
            raise Conflict(
                "Only a user-authored statement may be confirmed directly",
                code="MEMORY_CONFIRM_REQUIRED",
            )
        if confidence is None:
            confidence = _CONFIDENCE_DEFAULTS[source_type]
        if source_type == "ai" and confidence > _AI_CONFIDENCE_CAP:
            confidence = _AI_CONFIDENCE_CAP
        if confidence < 0 or confidence > 1:
            raise ValidationFailed("confidence must be between 0 and 1")

        content_redacted = redact(content)
        vector, search = await self._embed(content_redacted)

        # Deduplicate: a near-identical same-category item is rejected, never merged.
        duplicate = await self._nearest(
            vector, category=category, threshold=self.settings.memory_dedup_threshold
        )
        if duplicate is not None:
            raise Conflict(
                "This memory already exists",
                code="DUPLICATE_MEMORY",
                details={"existing_id": str(duplicate.id)},
            )

        item = MemoryItem(
            user_id=self.user.id,
            category=category,
            kind=kind,
            content=content,
            content_redacted=content_redacted,
            source_type=source_type,
            source_id=source_id,
            source_ref=source_ref,
            source_at=source_at,
            confidence=confidence,
            verification_status=verification_status,
            sensitivity=sensitivity,
            version=1,
            expires_at=expires_at,
            retention=retention,
            metadata_=metadata or {},
            embedding_model=self.provider.model,
            embedding_dim=EMBEDDING_DIMENSION,
            embedding=vector,
            search=search,
        )
        if sensitivity in categories.ENCRYPTED_SENSITIVITIES:
            item.content_enc = _crypto(self.settings).encrypt_text(content)
        contender: MemoryItem | None = None
        if verification_status != "disputed":
            contender = await self._nearest(
                vector,
                category=category,
                threshold=self.settings.memory_conflict_threshold,
            )
            if contender is not None and contender.content.strip() != content:
                item.verification_status = "disputed"

        self.db.add(item)
        await self.db.flush()
        await self.db.refresh(item, attribute_names=["search"])
        await self._snapshot(item, reason="create")

        if item.verification_status == "disputed" and contender is not None:
            await self._record_conflict(contender, item)

        await self._audit(
            "memory.created",
            target_id=str(item.id),
            level=1 if sensitivity == "sensitive" else 0,
            meta={
                "category": category,
                "kind": kind,
                "source_type": source_type,
                "sensitivity": sensitivity,
                "verification": item.verification_status,
            },
        )
        return item

    # ---- read ------------------------------------------------------------
    async def get(self, memory_id: uuid.UUID, *, include_sensitive: bool = False) -> MemoryItem:
        item = await self._owned(memory_id)
        if item.sensitivity == "sensitive":
            if not include_sensitive:
                await self._audit(
                    "memory.read.sensitive",
                    target_id=str(item.id),
                    level=1,
                    outcome="denied",
                    meta={"reason": "explicit_authorization_required"},
                )
                raise PermissionDenied(
                    "Sensitive memory requires explicit authorization (include_sensitive=true)",
                    code="SENSITIVE_ACCESS_REQUIRED",
                )
            await self._audit(
                "memory.read.sensitive",
                target_id=str(item.id),
                level=1,
                outcome="allowed",
                meta={"category": item.category},
            )
        return item

    async def list_items(
        self,
        *,
        category: str | None = None,
        kind: str | None = None,
        source_type: str | None = None,
        verification_status: str | None = None,
        sensitivity: str | None = None,
        status: str = "active",
        confidence_min: float | None = None,
        confidence_max: float | None = None,
        include_sensitive: bool = False,
        allowed_categories: set[str] | None = None,
        cursor: datetime | None = None,
        limit: int = 50,
    ) -> list[MemoryItem]:
        if sensitivity == "sensitive" and not include_sensitive:
            await self._audit(
                "memory.list.sensitive",
                target_id=str(self.user.id),
                level=1,
                outcome="denied",
                meta={"reason": "explicit_authorization_required"},
            )
            raise PermissionDenied(
                "Listing sensitive memories requires explicit authorization "
                "(include_sensitive=true)",
                code="SENSITIVE_ACCESS_REQUIRED",
            )
        if (
            allowed_categories is not None
            and category is not None
            and category not in allowed_categories
        ):
            await self._audit(
                "memory.list.domain_denied",
                target_id=str(self.user.id),
                level=2,
                outcome="denied",
                meta={"requested_category": category},
            )
            raise PermissionDenied(
                "Cross-domain memory access denied",
                code="DOMAIN_ACCESS_DENIED",
            )

        stmt = select(MemoryItem).where(MemoryItem.user_id == self.user.id)
        if status:
            stmt = stmt.where(MemoryItem.status == status)
        if category:
            stmt = stmt.where(MemoryItem.category == category)
        elif allowed_categories is not None:
            stmt = stmt.where(MemoryItem.category.in_(sorted(allowed_categories)))
        if kind:
            stmt = stmt.where(MemoryItem.kind == kind)
        if source_type:
            stmt = stmt.where(MemoryItem.source_type == source_type)
        if verification_status:
            stmt = stmt.where(MemoryItem.verification_status == verification_status)
        if sensitivity:
            stmt = stmt.where(MemoryItem.sensitivity == sensitivity)
        if not include_sensitive:
            stmt = stmt.where(MemoryItem.sensitivity != "sensitive")
        if confidence_min is not None:
            stmt = stmt.where(MemoryItem.confidence >= Decimal(str(confidence_min)))
        if confidence_max is not None:
            stmt = stmt.where(MemoryItem.confidence <= Decimal(str(confidence_max)))
        if cursor is not None:
            stmt = stmt.where(MemoryItem.created_at < cursor)
        # Expired memories are never returned by generic reads. They remain in
        # the table until the owner (or a retention purge) truly deletes them.
        now = utcnow()
        stmt = stmt.where(
            or_(MemoryItem.expires_at.is_(None), MemoryItem.expires_at > now)
        )
        stmt = stmt.order_by(MemoryItem.created_at.desc()).limit(max(1, min(limit, 100)))
        items = list((await self.db.scalars(stmt)).all())
        if include_sensitive:
            await self._audit(
                "memory.list.sensitive",
                target_id=str(self.user.id),
                level=1,
                outcome="allowed",
                meta={"count": len(items), "category": category},
            )
        return items

    async def versions(
        self, memory_id: uuid.UUID, *, include_sensitive: bool = False
    ) -> list[MemoryVersion]:
        item = await self._owned(memory_id)
        if item.sensitivity == "sensitive":
            if not include_sensitive:
                await self._audit(
                    "memory.versions.sensitive",
                    target_id=str(item.id),
                    level=1,
                    outcome="denied",
                    meta={"reason": "explicit_authorization_required"},
                )
                raise PermissionDenied(
                    "Sensitive memory requires explicit authorization (include_sensitive=true)",
                    code="SENSITIVE_ACCESS_REQUIRED",
                )
            await self._audit(
                "memory.versions.sensitive",
                target_id=str(item.id),
                level=1,
                outcome="allowed",
                meta={"category": item.category},
            )
        rows = await self.db.scalars(
            select(MemoryVersion)
            .where(MemoryVersion.memory_id == memory_id)
            .order_by(MemoryVersion.version.desc())
        )
        return list(rows.all())

    # ---- update ----------------------------------------------------------
    async def update(
        self,
        memory_id: uuid.UUID,
        *,
        content: str | None = None,
        category: str | None = None,
        kind: str | None = None,
        sensitivity: str | None = None,
        confidence: Decimal | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> MemoryItem:
        item = await self._owned(memory_id, lock=True)
        changed: list[str] = []

        if content is not None:
            content = content.strip()
            if not content:
                raise ValidationFailed("content must not be blank")
            if content != item.content:
                item.content = content
                item.content_redacted = redact(content)
                if item.sensitivity in categories.ENCRYPTED_SENSITIVITIES:
                    item.content_enc = _crypto(self.settings).encrypt_text(content)
                item.embedding, item.search = await self._embed(item.content_redacted)
                item.embedding_model = self.provider.model
                item.embedding_dim = EMBEDDING_DIMENSION
                changed.append("content")
        if category is not None:
            category = _validate_category(category)
            if category != item.category:
                item.category = category
                changed.append("category")
        if kind is not None:
            item.kind = _require_in(kind, categories.MEMORY_KINDS, "kind")
            changed.append("kind")
        if sensitivity is not None:
            sensitivity = _require_in(sensitivity, categories.SENSITIVITY_LEVELS, "sensitivity")
            if sensitivity != item.sensitivity:
                item.sensitivity = sensitivity
                if sensitivity in categories.ENCRYPTED_SENSITIVITIES:
                    item.content_enc = _crypto(self.settings).encrypt_text(item.content)
                else:
                    item.content_enc = None
                changed.append("sensitivity")
        if confidence is not None:
            if confidence < 0 or confidence > 1:
                raise ValidationFailed("confidence must be between 0 and 1")
            item.confidence = confidence
            changed.append("confidence")
        if metadata is not None:
            item.metadata_ = metadata
            changed.append("metadata")

        if not changed:
            return item

        # Version bumps before the snapshot so each snapshot is keyed by the
        # version of the state it records (unique on (memory_id, version)).
        item.version += 1
        await self._snapshot(item, reason="update")
        # Updating content or metadata never establishes or resets trust:
        # verification_status is only changed by explicit verification actions
        # (confirm / dispute / reject) or by conflict resolution, under the
        # established source-type policy. Confirmed memories keep their legitimate
        # verified state; AI / import / document / integration memories remain
        # unverified unless explicitly verified.
        await self.db.flush()
        await self._audit(
            "memory.updated",
            target_id=str(item.id),
            level=1 if item.sensitivity == "sensitive" else 0,
            meta={"changed": changed, "version": item.version},
        )
        return item

    # ---- verification ----------------------------------------------------
    async def set_verification(
        self, memory_id: uuid.UUID, status: str, *, reason: str
    ) -> MemoryItem:
        item = await self._owned(memory_id, lock=True)
        status = _require_in(status, categories.VERIFICATION_STATUSES, "status")
        if item.verification_status == status:
            return item
        item.version += 1
        item.verification_status = status
        await self._snapshot(item, reason=reason)
        await self.db.flush()
        await self._audit(
            f"memory.{reason}",
            target_id=str(item.id),
            level=1,
            meta={"verification": status, "version": item.version},
        )
        return item

    async def confirm(self, memory_id: uuid.UUID) -> MemoryItem:
        item = await self._owned(memory_id, lock=True)
        if item.source_type != "user":
            # Never silently promote an AI/import/document claim to verified.
            raise Conflict(
                "Only user-authored statements can be confirmed",
                code="MEMORY_CONFIRM_REQUIRED",
            )
        return await self.set_verification(memory_id, "confirmed", reason="confirm")

    async def dispute(self, memory_id: uuid.UUID) -> MemoryItem:
        return await self.set_verification(memory_id, "disputed", reason="dispute")

    async def reject(self, memory_id: uuid.UUID) -> MemoryItem:
        return await self.set_verification(memory_id, "rejected", reason="reject")

    # ---- lifecycle -------------------------------------------------------
    async def archive(self, memory_id: uuid.UUID) -> MemoryItem:
        item = await self._owned(memory_id, lock=True)
        if item.status == "archived":
            return item
        item.version += 1
        item.status = "archived"
        item.archived_at = utcnow()
        await self._snapshot(item, reason="archive")
        await self.db.flush()
        await self._audit("memory.archived", target_id=str(item.id))
        return item

    async def restore(self, memory_id: uuid.UUID) -> MemoryItem:
        item = await self._owned(memory_id, lock=True)
        if item.status == "active":
            return item
        item.version += 1
        item.status = "active"
        item.archived_at = None
        item.deleted_at = None
        await self._snapshot(item, reason="restore")
        await self.db.flush()
        await self._audit("memory.restored", target_id=str(item.id))
        return item

    async def delete(self, memory_id: uuid.UUID, *, force: bool = False) -> None:
        item = await self._owned(memory_id, lock=True)
        if force:
            await self.db.delete(item)
            await self._audit("memory.purged", target_id=str(item.id), level=3)
            return
        if item.status == "deleted":
            return
        item.version += 1
        item.status = "deleted"
        item.deleted_at = utcnow()
        await self._snapshot(item, reason="delete")
        await self.db.flush()
        await self._audit("memory.deleted", target_id=str(item.id), level=2)

    # ---- links & conflicts ----------------------------------------------
    async def link(self, memory_id: uuid.UUID, target_id: uuid.UUID, relation: str) -> MemoryLink:
        relation = _require_in(relation, categories.RELATION_TYPES, "relation")
        source = await self._owned(memory_id)
        await self._owned(target_id)
        existing = await self.db.scalar(
            select(MemoryLink).where(
                MemoryLink.memory_id == source.id,
                MemoryLink.target_memory_id == target_id,
                MemoryLink.relation == relation,
            )
        )
        if existing is not None:
            return existing
        link = MemoryLink(
            memory_id=source.id,
            target_memory_id=target_id,
            relation=relation,
            user_id=self.user.id,
        )
        self.db.add(link)
        await self.db.flush()
        return link

    async def links(self, memory_id: uuid.UUID) -> list[MemoryLink]:
        await self._owned(memory_id)
        rows = await self.db.scalars(select(MemoryLink).where(MemoryLink.memory_id == memory_id))
        return list(rows.all())

    async def conflicts(self, *, status: str | None = None) -> list[MemoryConflict]:
        stmt = select(MemoryConflict).where(MemoryConflict.user_id == self.user.id)
        if status:
            stmt = stmt.where(MemoryConflict.status == status)
        stmt = stmt.order_by(MemoryConflict.created_at.desc())
        return list((await self.db.scalars(stmt)).all())

    async def conflicts_for(self, memory_id: uuid.UUID) -> list[MemoryConflict]:
        await self._owned(memory_id)
        stmt = (
            select(MemoryConflict)
            .where(
                MemoryConflict.user_id == self.user.id,
                or_(
                    MemoryConflict.memory_a_id == memory_id,
                    MemoryConflict.memory_b_id == memory_id,
                ),
            )
            .order_by(MemoryConflict.created_at.desc())
        )
        return list((await self.db.scalars(stmt)).all())

    async def resolve_conflict(
        self,
        conflict_id: uuid.UUID,
        resolution: str,
        *,
        note: str | None = None,
        merged_content: str | None = None,
    ) -> MemoryConflict:
        conflict = await self.db.scalar(
            select(MemoryConflict).where(
                MemoryConflict.id == conflict_id, MemoryConflict.user_id == self.user.id
            )
        )
        if conflict is None:
            raise NotFound("Conflict not found")
        resolution = _require_in(resolution, categories.RESOLUTIONS, "resolution")
        a = await self._owned(conflict.memory_a_id, lock=True)
        b = await self._owned(conflict.memory_b_id, lock=True)

        if resolution == "kept_a":
            await self._promote(a, b)
        elif resolution == "kept_b":
            await self._promote(b, a)
        elif resolution == "merged":
            cleaned_merge = (merged_content or "").strip()
            if not cleaned_merge:
                raise ValidationFailed(
                    "Merged content must be explicitly provided and approved by the user"
                )
            a.content = cleaned_merge
            a.content_redacted = redact(cleaned_merge)
            if a.sensitivity in categories.ENCRYPTED_SENSITIVITIES:
                a.content_enc = _crypto(self.settings).encrypt_text(cleaned_merge)
            a.embedding, a.search = await self._embed(a.content_redacted)
            a.embedding_model = self.provider.model
            a.embedding_dim = EMBEDDING_DIMENSION
            await self._promote(a, b, reason="merge")
        # dismissed: both stay, no promotion

        conflict.status = "resolved"
        conflict.resolution = resolution
        conflict.resolved_by = self.user.id
        conflict.resolved_at = utcnow()
        conflict.note = note
        await self.db.flush()
        await self._audit(
            "memory.conflict.resolved",
            target_id=str(conflict.id),
            level=1,
            meta={
                "resolution": resolution,
                "a": str(a.id),
                "b": str(b.id),
                "merged": resolution == "merged",
            },
        )
        return conflict

    async def _promote(
        self, keep: MemoryItem, drop: MemoryItem, *, reason: str = "resolve"
    ) -> None:
        keep.verification_status = "confirmed"
        keep.version += 1
        await self._snapshot(keep, reason=reason)
        drop.verification_status = "rejected"
        drop.superseded_by = keep.id
        drop.status = "archived"
        drop.archived_at = utcnow()
        drop.version += 1
        await self._snapshot(drop, reason="resolve")
        await self.db.flush()


async def purge_expired(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    limit: int = 500,
    now: datetime | None = None,
) -> int:
    """Hard-delete owner memories whose ``expires_at`` has passed.

    Expired rows are already invisible to list/search/export. Purge is the
    explicit cleanup step (owner-triggered or a scheduled operator job); it is
    batched so a large backlog never blocks the API for long. The audit row
    records only a count, never the content of deleted memories.
    """
    cutoff = now or utcnow()
    ids = list(
        (
            await db.scalars(
                select(MemoryItem.id)
                .where(
                    MemoryItem.user_id == user_id,
                    MemoryItem.status != "deleted",
                    MemoryItem.expires_at.is_not(None),
                    MemoryItem.expires_at <= cutoff,
                )
                .limit(max(1, min(limit, 1000)))
            )
        ).all()
    )
    if not ids:
        return 0
    await db.execute(delete(MemoryItem).where(MemoryItem.id.in_(ids)))
    await audit.record(
        db,
        actor_type="user",
        actor_id=str(user_id),
        action="memory.expired.purged",
        outcome="allowed",
        target_type="memory_item",
        target_id="expired",
        level=1,
        meta={"deleted": len(ids)},
    )
    return len(ids)
