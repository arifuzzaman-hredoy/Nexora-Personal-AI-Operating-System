"""Memory retrieval: hybrid (vector + full-text) search with reranking.

The published scoring formula from `docs/MEMORY_ARCHITECTURE.md`:

    final = w_v * vector_sim + (1 - w_v) * keyword_rank
          + 0.10 * recency_boost
          + 0.05 * confirmed_boost
          - 0.20 * disputed_penalty

Weights come from settings. Retrieval is always scoped to one owner, filters by
embedding model identity (so a future model cannot silently mix vectors), and
excludes ``sensitive`` rows unless explicitly requested (which is audited).
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingProvider
from app.core.config import Settings
from app.core.errors import PermissionDenied
from app.core.logging import get_logger
from app.modules.audit import service as audit
from app.modules.memory.models import EMBEDDING_DIMENSION, MemoryItem

logger = get_logger("nexora.memory.search")


@dataclass(frozen=True, slots=True)
class MemorySearchResult:
    item: MemoryItem
    score: float
    matched_by: str  # "semantic" | "keyword" | "both"
    vector_sim: float
    keyword_rank: float


def _days_since(value: datetime, now: datetime) -> float:
    delta = now - value.astimezone(UTC)
    return max(0.0, delta.total_seconds() / 86400.0)


async def _semantic_candidates(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    provider: EmbeddingProvider,
    query_vector: list[float],
    filters: list[Any],
    limit: int,
) -> dict[uuid.UUID, float]:
    sim = (1 - MemoryItem.embedding.cosine_distance(query_vector)).label("sim")
    stmt = (
        select(MemoryItem.id, sim)
        .where(
            MemoryItem.user_id == user_id,
            MemoryItem.status == "active",
            MemoryItem.embedding_model == provider.model,
            MemoryItem.embedding_dim == EMBEDDING_DIMENSION,
            *filters,
        )
        .order_by(MemoryItem.embedding.cosine_distance(query_vector))
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    return {row[0]: float(row[1]) for row in rows}


async def _keyword_candidates(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    query: str,
    filters: list[Any],
    limit: int,
) -> dict[uuid.UUID, float]:
    tsq = func.plainto_tsquery("english", query)
    rank = func.ts_rank(MemoryItem.search, tsq).label("rank")
    stmt = (
        select(MemoryItem.id, rank)
        .where(
            MemoryItem.user_id == user_id,
            MemoryItem.status == "active",
            MemoryItem.search.op("@@")(tsq),
            *filters,
        )
        .order_by(rank.desc())
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    return {row[0]: float(row[1]) for row in rows}


async def search_memory(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    query: str,
    provider: EmbeddingProvider,
    settings: Settings,
    category: str | None = None,
    kind: str | None = None,
    source_type: str | None = None,
    verification_status: str | None = None,
    sensitivity: str | None = None,
    include_sensitive: bool = False,
    allowed_categories: set[str] | None = None,
    top_k: int | None = None,
) -> list[MemorySearchResult]:
    query = query.strip()
    if not query:
        return []

    if sensitivity == "sensitive" and not include_sensitive:
        await audit.record(
            db,
            actor_type="system",
            actor_id=str(user_id),
            action="memory.search.sensitive",
            outcome="denied",
            target_type="memory_query",
            target_id=query[:40],
            level=1,
            meta={"reason": "explicit_authorization_required"},
        )
        raise PermissionDenied(
            "Searching sensitive memories requires explicit authorization (include_sensitive=true)",
            code="SENSITIVE_ACCESS_REQUIRED",
        )

    if (
        allowed_categories is not None
        and category is not None
        and category not in allowed_categories
    ):
        await audit.record(
            db,
            actor_type="system",
            actor_id=str(user_id),
            action="memory.search.domain_denied",
            outcome="denied",
            target_type="memory_query",
            target_id=query[:40],
            level=2,
            meta={"requested_category": category},
        )
        raise PermissionDenied(
            "Cross-domain memory access denied",
            code="DOMAIN_ACCESS_DENIED",
        )

    filters: list[Any] = []
    if category:
        filters.append(MemoryItem.category == category)
    elif allowed_categories is not None:
        filters.append(MemoryItem.category.in_(sorted(allowed_categories)))
    if kind:
        filters.append(MemoryItem.kind == kind)
    if source_type:
        filters.append(MemoryItem.source_type == source_type)
    if verification_status:
        filters.append(MemoryItem.verification_status == verification_status)
    if sensitivity:
        filters.append(MemoryItem.sensitivity == sensitivity)
    if not include_sensitive:
        filters.append(MemoryItem.sensitivity != "sensitive")
    # Expired memories must not leak into prompts or search results.
    filters.append(
        MemoryItem.expires_at.is_(None) | (MemoryItem.expires_at > datetime.now(UTC))
    )

    k = top_k or settings.memory_top_k
    candidate_limit = max(k * 4, 16)

    query_vector = await provider.embed_one(query)
    semantic = await _semantic_candidates(
        db,
        user_id=user_id,
        provider=provider,
        query_vector=query_vector,
        filters=filters,
        limit=candidate_limit,
    )
    keyword = await _keyword_candidates(
        db,
        user_id=user_id,
        query=query,
        filters=filters,
        limit=candidate_limit,
    )

    ids = set(semantic) | set(keyword)
    if not ids:
        return []

    items = {
        item.id: item
        for item in (await db.scalars(select(MemoryItem).where(MemoryItem.id.in_(ids)))).all()
    }

    # Normalize keyword ranks to [0,1].
    max_rank = max(keyword.values(), default=0.0) or 1.0
    now = datetime.now(UTC)
    w_v = settings.memory_hybrid_vector_weight

    scored: list[MemorySearchResult] = []
    for memory_id in ids:
        item = items.get(memory_id)
        if item is None:
            continue
        vector_sim = max(0.0, min(1.0, semantic.get(memory_id, 0.0)))
        keyword_rank = keyword.get(memory_id, 0.0) / max_rank
        hybrid = w_v * vector_sim + (1 - w_v) * keyword_rank
        recency = 0.10 * math.exp(-_days_since(item.created_at, now) / 180.0)
        confirmed = 0.05 if item.verification_status == "confirmed" else 0.0
        disputed = 0.20 if item.verification_status == "disputed" else 0.0
        final = hybrid + recency + confirmed - disputed

        matched_by = (
            "both"
            if memory_id in semantic and memory_id in keyword
            else ("semantic" if memory_id in semantic else "keyword")
        )
        scored.append(
            MemorySearchResult(
                item=item,
                score=final,
                matched_by=matched_by,
                vector_sim=vector_sim,
                keyword_rank=keyword_rank,
            )
        )

    scored.sort(key=lambda result: result.score, reverse=True)
    scored = _dedupe(scored, threshold=0.95)

    # Apply the context token budget (4 chars ~ 1 token).
    budget_chars = settings.memory_token_budget * 4
    kept: list[MemorySearchResult] = []
    used = 0
    for result in scored:
        length = len(result.item.content_redacted)
        if used + length > budget_chars and kept:
            break
        kept.append(result)
        used += length
        if len(kept) >= k:
            break

    if include_sensitive:
        await audit.record(
            db,
            actor_type="system",
            actor_id=str(user_id),
            action="memory.search.sensitive",
            outcome="allowed",
            target_type="memory_query",
            target_id=query[:40],
            level=1,
            meta={"results": len(kept)},
        )
    return kept


def _dedupe(results: list[MemorySearchResult], *, threshold: float) -> list[MemorySearchResult]:
    """Drop near-identical results (cosine > threshold), keeping the best score."""
    kept: list[MemorySearchResult] = []
    for result in results:
        candidate = result.item.embedding
        if candidate is None:
            kept.append(result)
            continue
        duplicate = False
        for existing in kept:
            other = existing.item.embedding
            if other is None:
                continue
            dot = sum(a * b for a, b in zip(candidate, other, strict=True))
            if dot >= threshold:
                duplicate = True
                break
        if not duplicate:
            kept.append(result)
    return kept


def render_context(results: list[MemorySearchResult]) -> str:
    """Render retrieval results as a compact, provenance-tagged context block."""
    lines: list[str] = []
    for result in results:
        item = result.item
        status = item.verification_status
        confidence = f" conf={float(item.confidence):.2f}" if item.confidence is not None else ""
        source = f" src={item.source_type}"
        if item.source_ref:
            source += f" ref={item.source_ref}"
        lines.append(
            f"- [{item.category}/{item.kind}] ({status}{confidence}{source}) "
            f"{item.content_redacted}"
        )
    return "\n".join(lines)
