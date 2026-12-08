"""Integration tests: settings persistence, validation, and audit level."""

from __future__ import annotations

import pytest
from app.modules.audit.models import AuditLog
from httpx import AsyncClient
from sqlalchemy import select

pytestmark = pytest.mark.integration


async def test_default_settings(client: AsyncClient, owner: dict) -> None:
    response = await client.get("/api/v1/settings")
    assert response.status_code == 200
    body = response.json()
    assert body["operating_mode"] == "manual"
    assert body["timezone"] == "UTC"
    assert body["autonomy_paused"] is False
    assert body["theme"] == "system"


async def test_settings_update_persists(client: AsyncClient, owner: dict) -> None:
    response = await client.patch(
        "/api/v1/settings",
        headers=owner["headers"],
        json={"timezone": "Asia/Dhaka", "theme": "dark", "operating_mode": "assisted"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["timezone"] == "Asia/Dhaka"

    reread = await client.get("/api/v1/settings")
    assert reread.json()["timezone"] == "Asia/Dhaka"
    assert reread.json()["theme"] == "dark"
    assert reread.json()["operating_mode"] == "assisted"


async def test_invalid_timezone_is_rejected(client: AsyncClient, owner: dict) -> None:
    response = await client.patch(
        "/api/v1/settings",
        headers=owner["headers"],
        json={"timezone": "Mars/Olympus_Mons"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


async def test_unknown_field_is_rejected(client: AsyncClient, owner: dict) -> None:
    response = await client.patch(
        "/api/v1/settings",
        headers=owner["headers"],
        json={"timezone": "UTC", "is_admin": True},
    )
    assert response.status_code == 400


async def test_mode_change_is_audited_at_elevated_level(
    client: AsyncClient, owner: dict, db
) -> None:
    response = await client.patch(
        "/api/v1/settings",
        headers=owner["headers"],
        json={"operating_mode": "autonomous"},
    )
    assert response.status_code == 200

    row = await db.scalar(
        select(AuditLog).where(AuditLog.action == "settings.updated").order_by(AuditLog.id.desc())
    )
    assert row is not None
    assert row.level == 2
    assert "operating_mode" in row.meta["changed_fields"]


async def test_emergency_pause_and_resume_cycle(client: AsyncClient, owner: dict) -> None:
    pause = await client.post("/api/v1/settings/autonomy/pause", headers=owner["headers"])
    assert pause.status_code == 200
    assert pause.json()["autonomy_paused"] is True

    reauth = await client.post(
        "/api/v1/auth/reauth",
        headers=owner["headers"],
        json={"password": "correct-horse-battery-staple"},
    )
    token = reauth.json()["reauth_token"]
    resume = await client.post(
        "/api/v1/settings/autonomy/resume",
        headers={**owner["headers"], "X-Reauth-Token": token},
    )
    assert resume.status_code == 200
    assert resume.json()["autonomy_paused"] is False
