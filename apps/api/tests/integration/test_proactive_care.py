"""Step 5: opt-in Proactive Care Telegram delivery + delivery preferences.

Suggestions stay proposals (never executed). Telegram delivery requires the
deployment flag, the per-user opt-in, a linked chat, and quiet-hours respect;
tests patch ``send_telegram_message`` so no network or bot token is involved.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.integration


async def _make_overdue_task(db: AsyncSession, user_id: uuid.UUID, title: str) -> None:
    from app.modules.life.models import Task

    db.add(
        Task(
            user_id=user_id,
            title=title,
            deadline=datetime.now(UTC) - timedelta(days=4),
            status="todo",
        )
    )
    await db.flush()


async def _scan(db: AsyncSession, user, *, delivery_enabled: bool = True) -> dict:
    from app.modules.proactive.service import scan

    result = await scan(
        db,
        user=user,
        settings=SimpleNamespace(proactive_telegram_delivery_enabled=delivery_enabled),
    )
    await db.commit()
    return result


async def _delivery_for_title(db: AsyncSession, user_id: uuid.UUID, title: str, result: dict):
    from app.modules.proactive.service import list_suggestions

    rows = await list_suggestions(db, user_id=user_id, status="open", limit=50)
    match = next((row for row in rows if row.title == title), None)
    assert match is not None, f"suggestion not found: {title}"
    entry = next(
        (item for item in result["telegram_deliveries"] if item["suggestion_id"] == str(match.id)),
        None,
    )
    return match, entry


async def test_telegram_delivery_opt_in_quiet_hours_and_dedupe(
    client: AsyncClient, owner: dict, db, monkeypatch
) -> None:
    from app.modules.integrations import telegram_service as telegram_module
    from app.modules.integrations.models import TelegramLink
    from app.modules.users.models import User

    user_id = uuid.UUID(str(owner["user"]["id"]))  # type: ignore[arg-type]
    user = await db.get(User, user_id)
    assert user is not None

    sent: list[str] = []

    async def fake_send(db_, *, settings, user_id, text):  # test double
        sent.append(text)
        return True, "telegram:test"

    monkeypatch.setattr(telegram_module, "send_telegram_message", fake_send)

    # Linked Telegram chat (direct row; token-free because send is patched).
    db.add(
        TelegramLink(
            user_id=user_id,
            telegram_user_id=555_001,
            chat_id=555_001,
            verified_at=datetime.now(UTC),
        )
    )
    await db.commit()

    # 1) Per-user opt-in OFF (default): suggestion created, nothing sent.
    await _make_overdue_task(db, user_id, "Care delivery first task")
    result = await _scan(db, user)
    _, entry = await _delivery_for_title(db, user_id, "Overdue: Care delivery first task", result)
    assert entry is not None
    assert entry["sent"] is False
    assert entry["detail"] == "disabled_by_user_preference"
    assert sent == []

    # 2) Opt in: the next new high suggestion is delivered exactly once.
    put = await client.put(
        "/api/v1/proactive/delivery-preferences",
        headers=owner["headers"],
        json={"enabled": True, "quiet_start": None, "quiet_end": None},
    )
    assert put.status_code == 200, put.text
    await _make_overdue_task(db, user_id, "Care delivery second task")
    result = await _scan(db, user)
    _, entry = await _delivery_for_title(db, user_id, "Overdue: Care delivery second task", result)
    assert entry is not None and entry["sent"] is True and entry["attempted"] is True
    assert len(sent) == 1
    assert "Care delivery second task" in sent[0]
    assert "Approval is required in NEXORA" in sent[0]

    # Re-scan: dedupe — the same open suggestion is never re-sent.
    result = await _scan(db, user)
    assert len(sent) == 1
    assert result["telegram_sent"] == 0

    # 3) Opt back out: new high suggestions stay in-app only.
    put = await client.put(
        "/api/v1/proactive/delivery-preferences",
        headers=owner["headers"],
        json={"enabled": False, "quiet_start": None, "quiet_end": None},
    )
    assert put.status_code == 200, put.text
    await _make_overdue_task(db, user_id, "Care delivery third task")
    result = await _scan(db, user)
    _, entry = await _delivery_for_title(db, user_id, "Overdue: Care delivery third task", result)
    assert entry is not None and entry["detail"] == "disabled_by_user_preference"
    assert len(sent) == 1

    # 4) Quiet hours covering now (user timezone defaults to UTC in tests):
    # enabled again, but delivery is suppressed until the window ends.
    now = datetime.now(UTC)
    quiet_start = (now - timedelta(hours=1)).strftime("%H:%M")
    quiet_end = (now + timedelta(hours=1)).strftime("%H:%M")
    put = await client.put(
        "/api/v1/proactive/delivery-preferences",
        headers=owner["headers"],
        json={"enabled": True, "quiet_start": quiet_start, "quiet_end": quiet_end},
    )
    assert put.status_code == 200, put.text
    await _make_overdue_task(db, user_id, "Care delivery fourth task")
    result = await _scan(db, user)
    _, entry = await _delivery_for_title(db, user_id, "Overdue: Care delivery fourth task", result)
    assert entry is not None and entry["sent"] is False
    assert entry["detail"] == "quiet_hours"
    assert len(sent) == 1


async def test_delivery_requires_deployment_flag(monkeypatch) -> None:
    """The deployment kill-switch wins even for opted-in, linked owners."""
    from app.modules.proactive.service import deliver_suggestion_telegram

    called = False

    async def fake_send(*_args, **_kwargs):
        nonlocal called
        called = True
        return True, "telegram:test"

    from app.modules.integrations import telegram_service as telegram_module

    monkeypatch.setattr(telegram_module, "send_telegram_message", fake_send)
    fake_user = SimpleNamespace(id=uuid.uuid4())
    fake_suggestion = SimpleNamespace(id=uuid.uuid4(), title="X", priority="urgent")
    outcome = await deliver_suggestion_telegram(
        _FakeDb(),
        settings=SimpleNamespace(proactive_telegram_delivery_enabled=False),
        user=fake_user,
        suggestion=fake_suggestion,
    )
    assert outcome == {"attempted": False, "sent": False, "detail": "disabled_by_config"}
    assert called is False


class _FakeDb:
    async def get(self, *_args, **_kwargs):  # pragma: no cover - config gate returns first
        return None


async def test_delivery_preferences_endpoints_and_alias(
    client: AsyncClient, owner: dict
) -> None:
    default = await client.get(
        "/api/v1/proactive/delivery-preferences", headers=owner["headers"]
    )
    assert default.status_code == 200, default.text
    body = default.json()
    assert body["enabled"] is False
    assert isinstance(body["telegram_delivery_config_enabled"], bool)

    invalid = await client.put(
        "/api/v1/proactive/delivery-preferences",
        headers=owner["headers"],
        json={"enabled": True, "quiet_start": "25:00", "quiet_end": "07:00"},
    )
    assert invalid.status_code == 400

    saved = await client.put(
        "/api/v1/proactive/delivery-preferences",
        headers=owner["headers"],
        json={"enabled": True, "quiet_start": "22:00", "quiet_end": "07:00"},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["enabled"] is True
    assert saved.json()["quiet_start"] == "22:00"

    reread = await client.get(
        "/api/v1/proactive/delivery-preferences", headers=owner["headers"]
    )
    assert reread.json()["quiet_end"] == "07:00"

    # Spec-shaped alias route exists alongside the canonical workflows path.
    alias = await client.get(
        "/api/v1/proactive/suggestions",
        headers=owner["headers"],
        params={"status": "open"},
    )
    assert alias.status_code == 200, alias.text
    assert isinstance(alias.json(), list)


async def test_proactive_alias_requires_authentication(client: AsyncClient) -> None:
    response = await client.get("/api/v1/proactive/suggestions")
    assert response.status_code == 401
