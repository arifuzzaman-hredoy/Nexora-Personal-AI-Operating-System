"""Integration tests for the Phase 3 memory core: service, search, documents."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from app.ai.embeddings import get_embedding_provider
from app.core.config import get_settings
from app.core.errors import Conflict, NotFound
from app.core.logging import redact
from app.modules.audit.models import AuditLog
from app.modules.memory.documents import UnsupportedFormat, ingest
from app.modules.memory.models import MemoryItem
from app.modules.memory.search import render_context, search_memory
from app.modules.memory.service import MemoryService
from app.modules.users.models import User
from app.modules.users.service import get_by_email
from httpx import AsyncClient
from sqlalchemy import select

pytestmark = pytest.mark.integration


async def _user_id(owner: dict) -> uuid.UUID:
    return uuid.UUID(str(owner["user"]["id"]))


async def _owner_user(db, owner: dict) -> User:
    user = await get_by_email(db, "owner@nexora.app")
    assert user is not None
    return user


async def _service(db, user: User) -> MemoryService:
    return MemoryService(db, user=user, settings=get_settings())


# ---------------------------------------------------------------------------
# Structured memory: create / duplicate / provenance / confidence
# ---------------------------------------------------------------------------


async def test_memory_create_stores_user_statement_with_provenance(
    db, owner: dict
) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)

    item = await service.create(
        category="preferences",
        content="The user prefers a dark theme for the editor",
        kind="preference",
        source_type="user",
    )

    assert item.id is not None
    assert item.content.strip() == "The user prefers a dark theme for the editor"
    assert item.content_redacted == redact("The user prefers a dark theme for the editor")
    assert item.source_type == "user"
    assert item.confidence == Decimal("1.00")
    assert item.verification_status == "confirmed"
    assert item.version == 1
    assert item.status == "active"
    assert item.embedding is not None
    assert item.embedding_model is not None
    assert item.embedding_dim is not None
    assert item.search is not None


async def test_memory_create_rejects_identical_duplicate(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    kwargs = {
        "category": "preferences",
        "content": "The user prefers a dark theme for the editor",
        "kind": "preference",
        "source_type": "user",
    }
    await service.create(**kwargs)
    with pytest.raises(Conflict) as excinfo:
        await service.create(**kwargs)
    assert excinfo.value.code == "DUPLICATE_MEMORY"


async def test_memory_create_ai_source_is_unverified_and_capped(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)

    item = await service.create(
        category="decisions",
        content="The AI suggested migrating the scheduler to Postgres",
        kind="decision",
        source_type="ai",
        confidence=Decimal("0.9"),  # capped at 0.75
    )

    assert item.verification_status == "unverified"
    assert item.confidence == Decimal("0.75")


async def test_memory_create_rejects_unconfirmed_ai_source(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)

    with pytest.raises(Conflict) as excinfo:
        await service.create(
            category="decisions",
            content="The AI suggested migrating the scheduler to Postgres",
            kind="decision",
            source_type="ai",
            verification_status="confirmed",
        )
    assert excinfo.value.code == "MEMORY_CONFIRM_REQUIRED"


async def test_memory_create_writes_audit_row(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    await service.create(
        category="personal", content="User was born in Dhaka", kind="fact", source_type="user"
    )
    rows = (await db.execute(select(AuditLog))).scalars().all()
    actions = {row.action for row in rows}
    assert "memory.created" in actions


# ---------------------------------------------------------------------------
# Memory update, versions, verification
# ---------------------------------------------------------------------------


async def test_memory_update_snapshots_version_and_preserves_verification(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    item = await service.create(
        category="personal", content="User likes coffee", kind="preference", source_type="user"
    )
    item_id = item.id
    assert item.verification_status == "confirmed"  # user-authored memories may be confirmed

    updated = await service.update(item_id, content="User likes espresso")

    assert updated.version == 2
    assert updated.verification_status == "confirmed"  # preserved, not reset or upgraded
    versions = await service.versions(item_id)
    assert len(versions) == 2
    assert versions[0].version == 2
    assert versions[1].version == 1


# ---------------------------------------------------------------------------
# Regression: PATCH/update must never automatically establish trust.
# Per-source verification policy (Phase 3 finalization).
# ---------------------------------------------------------------------------

_SOURCE_TYPES = ("user", "ai", "import", "integration", "document")


async def _unverified_item(service: MemoryService, *, source_type: str, marker: str):
    """Create a memory of ``source_type`` that starts out unverified.

    ``source_type='user'`` memories default to ``confirmed``; this helper first
    creates them unverified so every source type can be checked in the same
    "update must not change verification" scenario.
    """
    kwargs: dict = {
        "category": f"regression-{source_type}",
        "content": f"Regression check content for {source_type} source {marker}",
        "kind": "fact",
        "source_type": source_type,
        "verification_status": "unverified",
    }
    return await service.create(**kwargs)


@pytest.mark.parametrize("source_type", _SOURCE_TYPES)
async def test_memory_update_does_not_change_verification_status_any_source(
    db, owner: dict, source_type: str
) -> None:
    """Updating content on an unverified memory of any source keeps it unverified."""
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    item = await _unverified_item(service, source_type=source_type, marker="a")
    assert item.verification_status == "unverified"

    updated = await service.update(item.id, content=f"Revised content for {source_type} source a")

    assert updated.verification_status == "unverified"


@pytest.mark.parametrize("source_type", _SOURCE_TYPES)
async def test_memory_update_preserves_existing_verification_state_any_source(
    db, owner: dict, source_type: str
) -> None:
    """An already-confirmed memory keeps its legitimate verified state on edit."""
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    kwargs: dict = {
        "category": f"regression-{source_type}",
        "content": f"Confirmed check content for {source_type} source b",
        "kind": "fact",
        "source_type": source_type,
        "verification_status": "unverified",
    }
    item = await service.create(**kwargs)
    # Explicitly verified state: only `user` sources can reach `confirmed`
    # through policy; here we set it directly at creation time where permitted,
    # otherwise exercise explicit verification transitions.
    if source_type == "user":
        confirmed = await service.set_verification(item.id, "confirmed", reason="confirm")
    else:
        # Non-user sources cannot reach confirmed through confirm(); verify the
        # explicit-policy rejection instead and check preservation of whatever
        # legitimate state the memory holds (unverified/disputed/rejected).
        with pytest.raises(Conflict):
            await service.confirm(item.id)
        confirmed = item
    original_status = confirmed.verification_status

    updated = await service.update(item.id, content=f"Revised content for {source_type} source b")

    assert updated.verification_status == original_status


@pytest.mark.parametrize("source_type", _SOURCE_TYPES)
async def test_memory_update_does_not_reset_disputed_or_rejected_any_source(
    db, owner: dict, source_type: str
) -> None:
    """An update neither resets a disputed/rejected claim nor promotes it."""
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    item = await _unverified_item(service, source_type=source_type, marker="c")

    disputed = await service.dispute(item.id)
    assert disputed.verification_status == "disputed"
    updated = await service.update(item.id, content=f"Revised content for {source_type} source c")
    assert updated.verification_status == "disputed"

    rejected = await service.reject(item.id)
    updated_again = await service.update(
        item.id, content=f"Revised again content for {source_type} source c"
    )
    assert updated_again.verification_status == "rejected"
    assert rejected.verification_status == "rejected"


@pytest.mark.parametrize("source_type", _SOURCE_TYPES)
async def test_memory_create_rejects_confirmed_for_non_user_sources(
    db, owner: dict, source_type: str
) -> None:
    """``confirmed`` at creation is only allowed for user-authored statements."""
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    kwargs: dict = {
        "category": f"regression-{source_type}",
        "content": f"Confirmed-at-create check for {source_type} source d",
        "kind": "fact",
        "source_type": source_type,
        "verification_status": "confirmed",
    }
    if source_type == "user":
        item = await service.create(**kwargs)
        assert item.verification_status == "confirmed"
    else:
        with pytest.raises(Conflict) as excinfo:
            await service.create(**kwargs)
        assert excinfo.value.code == "MEMORY_CONFIRM_REQUIRED"


@pytest.mark.parametrize("source_type", _SOURCE_TYPES)
async def test_memory_confirm_only_user_originated_memories(
    db, owner: dict, source_type: str
) -> None:
    """``POST /confirm`` rejects every non-user source type."""
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    item = await _unverified_item(service, source_type=source_type, marker="e")

    if source_type == "user":
        confirmed = await service.confirm(item.id)
        assert confirmed.verification_status == "confirmed"
    else:
        with pytest.raises(Conflict) as excinfo:
            await service.confirm(item.id)
        assert excinfo.value.code == "MEMORY_CONFIRM_REQUIRED"
        # And an update must not have created a back door: still unverified.
        refreshed = await service.get(item.id)
        assert refreshed.verification_status == "unverified"


@pytest.mark.parametrize("source_type", _SOURCE_TYPES)
async def test_memory_update_rejects_verification_field_injection(
    client: AsyncClient, owner: dict, source_type: str
) -> None:
    """PATCH schemas forbid smuggling verification transitions in an update."""
    create_resp = await client.post(
        "/api/v1/memory",
        headers=owner["headers"],
        json={
            "category": f"regression-{source_type}",
            "content": f"Verification injection check for {source_type} source f",
            "kind": "fact",
            "source_type": source_type,
            "verification_status": "unverified",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    memory_id = create_resp.json()["id"]

    patch = await client.patch(
        f"/api/v1/memory/{memory_id}",
        headers=owner["headers"],
        json={"content": "Attempted verification reset", "verification_status": "confirmed"},
    )
    assert patch.status_code == 400
    assert patch.json()["error"]["code"] == "VALIDATION_ERROR"

    read_back = await client.get(f"/api/v1/memory/{memory_id}", headers=owner["headers"])
    assert read_back.json()["verification_status"] == "unverified"


@pytest.mark.parametrize("source_type", _SOURCE_TYPES)
async def test_memory_update_content_only_does_not_reset_trust_via_api(
    client: AsyncClient, owner: dict, source_type: str
) -> None:
    """End-to-end PATCH content update preserves verification_status per source."""
    create_resp = await client.post(
        "/api/v1/memory",
        headers=owner["headers"],
        json={
            "category": f"regression-{source_type}",
            "content": f"PATCH trust check for {source_type} source g",
            "kind": "fact",
            "source_type": source_type,
            "verification_status": "unverified",
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    created = create_resp.json()
    original_status = created["verification_status"]

    patch = await client.patch(
        f"/api/v1/memory/{created['id']}",
        headers=owner["headers"],
        json={"content": f"PATCH revised content for {source_type} source g"},
    )
    assert patch.status_code == 200, patch.text
    assert patch.json()["verification_status"] == original_status == "unverified"


async def test_memory_update_does_not_promote_unverified_user_memory_to_confirmed(
    db, owner: dict
) -> None:
    """A user-originated but unverified memory stays unverified after edit."""
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    item = await service.create(
        category="personal",
        content="User-originated unverified claim",
        kind="fact",
        source_type="user",
        verification_status="unverified",
    )
    assert item.verification_status == "unverified"

    updated = await service.update(item.id, content="User-originated revised claim")

    assert updated.verification_status == "unverified"


async def test_memory_update_preserves_confirmed_user_memory_across_all_field_changes(
    db, owner: dict
) -> None:
    """Every updatable field on a confirmed user memory keeps it confirmed."""
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    item = await service.create(
        category="personal",
        content="Confirmed user fact to revise",
        kind="fact",
        source_type="user",
    )
    assert item.verification_status == "confirmed"

    updated = await service.update(
        item.id,
        content="Confirmed user fact revised",
        category="personal-notes",
        kind="note",
        sensitivity="private",
        confidence=Decimal("0.9"),
        metadata={"revised": True},
    )

    assert updated.verification_status == "confirmed"


async def test_memory_confirm_requires_user_source(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    item = await service.create(
        category="decisions",
        content="The AI suggested scheduling a dentist visit",
        kind="decision",
        source_type="ai",
        allow_confirmed=True,
        confidence=Decimal("0.6"),
    )
    with pytest.raises(Conflict) as excinfo:
        await service.confirm(item.id)
    assert excinfo.value.code == "MEMORY_CONFIRM_REQUIRED"

    disputed = await service.dispute(item.id)
    assert disputed.verification_status == "disputed"

    rejected = await service.reject(item.id)
    assert rejected.verification_status == "rejected"


async def test_memory_rejects_unknown_memory(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    with pytest.raises(NotFound):
        await service.get(uuid.uuid4())


# ---------------------------------------------------------------------------
# Memory lifecycle
# ---------------------------------------------------------------------------


async def test_memory_archive_restore_and_delete_lifecycle(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    item = await service.create(
        category="personal", content="User has a cat named Mittens", kind="fact", source_type="user"
    )
    item_id = item.id

    archived = await service.archive(item_id)
    assert archived.status == "archived"

    restored = await service.restore(item_id)
    assert restored.status == "active"

    await service.delete(item_id)
    deleted = await service.get(item_id)
    assert deleted.status == "deleted"


async def test_memory_delete_is_idempotent_for_deleted_item(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    item = await service.create(
        category="personal", content="User has a dog named Rex", kind="fact", source_type="user"
    )
    item_id = item.id
    await service.delete(item_id)
    await service.delete(item_id)  # second delete is a no-op


# ---------------------------------------------------------------------------
# Sensitivity: encrypted content, redacted projection
# ---------------------------------------------------------------------------


async def test_memory_sensitive_content_is_encrypted(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    item = await service.create(
        category="health",
        content="User disclosed medication: metformin",
        kind="fact",
        source_type="user",
        sensitivity="sensitive",
    )
    assert item.content_enc is not None
    assert item.content_redacted == redact("User disclosed medication: metformin")
    from app.core.crypto import SecretBox

    decrypted = SecretBox.from_base64(get_settings().master_key.get_secret_value(), "memory")
    assert (
        decrypted.decrypt_text(item.content_enc) == "User disclosed medication: metformin"
    )


# ---------------------------------------------------------------------------
# Listing
# ---------------------------------------------------------------------------


async def test_memory_list_filters_by_category(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    await service.create(category="personal", content="A", kind="fact", source_type="user")
    await service.create(category="decisions", content="B", kind="decision", source_type="user")

    personal = await service.list_items(category="personal")
    decisions = await service.list_items(category="decisions")
    assert len(personal) == 1
    assert len(decisions) == 1
    assert personal[0].category == "personal"


# ---------------------------------------------------------------------------
# Search: hybrid vector + keyword, filters, budget, rendering
# ---------------------------------------------------------------------------


async def test_memory_search_hybrid_returns_relevant_item(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    provider = get_embedding_provider(get_settings())
    await service.create(
        category="personal",
        content="The user prefers a dark theme for the editor",
        kind="preference",
        source_type="user",
    )

    results = await search_memory(
        db,
        user_id=user.id,
        query="dark theme editor",
        provider=provider,
        settings=get_settings(),
    )
    assert len(results) >= 1
    assert "dark" in results[0].item.content_redacted.lower()
    assert results[0].matched_by in {"semantic", "keyword", "both"}


async def test_memory_search_excludes_sensitive_by_default(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    provider = get_embedding_provider(get_settings())
    await service.create(
        category="personal",
        content="User enjoys a herbal tea blend in the evening",
        kind="fact",
        source_type="user",
    )
    await service.create(
        category="health",
        content="User disclosed private therapy notes",
        kind="fact",
        source_type="user",
        sensitivity="sensitive",
    )

    results = await search_memory(
        db,
        user_id=user.id,
        query="tea",
        provider=provider,
        settings=get_settings(),
    )
    assert all(result.item.sensitivity != "sensitive" for result in results)


async def test_memory_search_respects_top_k_and_token_budget(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    provider = get_embedding_provider(get_settings())
    settings = get_settings()
    for index in range(5):
        await service.create(
            category="personal",
            content=f"User personal fact number {index} about their routine",
            kind="fact",
            source_type="user",
        )

    results = await search_memory(
        db,
        user_id=user.id,
        query="routine",
        provider=provider,
        settings=settings,
        top_k=3,
    )
    assert len(results) <= 3


def test_memory_context_render_includes_provenance() -> None:
    from app.modules.memory.search import MemorySearchResult

    item = MemoryItem(
        user_id=None,
        category="personal",
        kind="fact",
        content="User lives in Dhaka",
        content_redacted="User lives in Dhaka",
        source_type="user",
        verification_status="confirmed",
        confidence=Decimal("1.00"),
    )
    result = MemorySearchResult(
        item=item, score=0.9, matched_by="semantic", vector_sim=0.9, keyword_rank=0.5
    )
    rendered = render_context([result])
    assert "User lives in Dhaka" in rendered
    assert "confirmed" in rendered
    assert "conf=1.00" in rendered


# ---------------------------------------------------------------------------
# Memory <-> links
# ---------------------------------------------------------------------------


async def test_memory_link_creates_relationship(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    service = await _service(db, user)
    first = await service.create(
        category="personal", content="User adopted a cat", kind="event", source_type="user"
    )
    second = await service.create(
        category="personal", content="User adopted a dog", kind="event", source_type="user"
    )
    link = await service.link(first.id, second.id, "related")
    assert link.relation == "related"
    assert len(await service.links(first.id)) > 0


# ---------------------------------------------------------------------------
# Document ingestion
# ---------------------------------------------------------------------------


async def test_document_ingest_rejects_unsupported_format(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    settings = get_settings()
    provider = get_embedding_provider(settings)
    with pytest.raises(UnsupportedFormat):
        await ingest(
            db,
            user=user,
            settings=settings,
            filename="notes.exe",
            media_type="application/x-msdownload",
            data=b"MZ\x90\x00",
            provider=provider,
        )


async def test_document_ingest_rejects_oversized_file(db, owner: dict) -> None:
    from app.core.errors import ValidationFailed

    user = await _owner_user(db, owner)
    settings = get_settings()
    provider = get_embedding_provider(settings)
    with pytest.raises(ValidationFailed):
        await ingest(
            db,
            user=user,
            settings=settings,
            filename="big.bin",
            media_type="application/octet-stream",
            data=b"x" * (20 * 1024 * 1024 + 1),
            provider=provider,
        )


async def test_document_ingest_dedupes_by_sha256(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    settings = get_settings()
    provider = get_embedding_provider(settings)
    kwargs = {
        "db": db,
        "user": user,
        "settings": settings,
        "filename": "notes.txt",
        "media_type": "text/plain",
        "data": b"hello memory world",
        "provider": provider,
    }
    await ingest(**kwargs)
    await db.commit()
    with pytest.raises(Conflict):
        await ingest(**kwargs)


async def test_document_ingest_ingests_text_and_chunks(db, owner: dict) -> None:
    user = await _owner_user(db, owner)
    settings = get_settings()
    provider = get_embedding_provider(settings)
    document = await ingest(
        db,
        user=user,
        settings=settings,
        filename="notes.txt",
        media_type="text/plain",
        data=b"hello memory world",
        provider=provider,
    )
    await db.refresh(document)
    assert document.status == "ready"
    assert document.chunk_count == 1
