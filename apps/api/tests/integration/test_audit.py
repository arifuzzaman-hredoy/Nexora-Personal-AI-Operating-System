"""Integration tests: audit persistence, hash chain, tamper detection, redaction."""

from __future__ import annotations

import pytest
from app.modules.audit import service as audit_service
from app.modules.audit.models import AuditLog
from httpx import AsyncClient
from sqlalchemy import func, select, update

pytestmark = pytest.mark.integration


async def test_login_and_settings_write_audit_rows(
    client: AsyncClient, owner: dict, db
) -> None:
    await client.get("/api/v1/settings")  # read: no audit row expected
    response = await client.patch(
        "/api/v1/settings", headers=owner["headers"], json={"theme": "light"}
    )
    assert response.status_code == 200

    ok, checked, bad = await audit_service.verify_chain(db)
    assert ok is True
    assert bad is None
    assert checked >= 2  # bootstrap + settings update


async def test_chain_is_valid_after_multiple_actions(
    client: AsyncClient, owner: dict, db
) -> None:
    await client.patch("/api/v1/settings", headers=owner["headers"], json={"theme": "dark"})
    await client.post("/api/v1/auth/totp/setup", headers=owner["headers"])

    ok, checked, bad = await audit_service.verify_chain(db)
    assert ok, f"chain broken at row {bad}"
    assert checked >= 3
    assert bad is None


async def test_tampering_is_detected(client: AsyncClient, owner: dict, db) -> None:
    await client.patch("/api/v1/settings", headers=owner["headers"], json={"theme": "dark"})

    ok_before, _, _ = await audit_service.verify_chain(db)
    assert ok_before

    # Simulate an attacker editing a row directly in the database.
    await db.execute(
        update(AuditLog)
        .where(AuditLog.action == "settings.updated")
        .values(action="nothing.to.see")
    )
    await db.commit()

    ok_after, _, bad_id = await audit_service.verify_chain(db)
    assert ok_after is False
    assert bad_id is not None


async def test_audit_metadata_redacts_secrets(
    client: AsyncClient, owner: dict, db
) -> None:
    await audit_service.record(
        db,
        actor_type="system",
        actor_id="test",
        action="test.redaction",
        outcome="allowed",
        meta={"password": "super-secret", "note": "safe", "nested": {"api_key": "abc"}},
    )
    await db.commit()

    row = await db.scalar(select(AuditLog).where(AuditLog.action == "test.redaction"))
    assert row is not None
    assert row.meta["password"] == "[REDACTED]"
    assert row.meta["nested"]["api_key"] == "[REDACTED]"
    assert row.meta["note"] == "safe"


async def test_failed_login_is_audited(client: AsyncClient, owner: dict, db) -> None:
    client.cookies.clear()
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "owner@nexora.app", "password": "wrong-password-here"},
    )
    assert response.status_code == 401

    denied = await db.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(AuditLog.action == "auth.login", AuditLog.outcome == "denied")
    )
    assert denied and denied >= 1

    # The attempted password must never be stored.
    stored = await db.scalar(
        select(AuditLog.meta)
        .where(AuditLog.outcome == "denied")
        .order_by(AuditLog.id.desc())
        .limit(1)
    )
    assert "wrong-password-here" not in str(stored)
