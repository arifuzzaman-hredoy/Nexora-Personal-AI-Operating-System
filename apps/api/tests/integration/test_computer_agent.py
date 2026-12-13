"""Mission 15: Local Agent task queue, pairing, approval lifecycle, idempotency.

The cloud only records/dispatches tasks; these tests exercise the API contract
the Windows Local Agent depends on (pairing, bearer auth, atomic claim, result
submission) plus the owner approval lifecycle and cross-owner isolation.
"""

from __future__ import annotations

import asyncio
import hashlib
import uuid

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.integration


async def _pair(client: AsyncClient, owner: dict, name: str = "Windows Agent") -> dict:
    response = await client.post(
        "/api/v1/computer/agent/pair", headers=owner["headers"], json={"name": name}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _auth(pairing: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {pairing['agent_token']}"}


async def _create_task(client: AsyncClient, owner: dict, capability: str, args: dict, **kw) -> dict:
    response = await client.post(
        "/api/v1/computer/agent/tasks",
        headers=owner["headers"],
        json={"capability": capability, "args": args, **kw},
    )
    return {"status": response.status_code, "body": response.json() if response.content else {}}


# ---------------------------------------------------------------------------
# Pairing and agent authentication
# ---------------------------------------------------------------------------


async def test_pairing_returns_token_once_and_stores_only_hash(
    client: AsyncClient, owner: dict, db
) -> None:
    from app.modules.devices.models import Device
    from sqlalchemy import select

    pairing = await _pair(client, owner)
    token = pairing["agent_token"]
    assert token.startswith("nxra_")
    assert pairing["device"]["paired"] is True
    assert pairing["device"]["revoked"] is False

    device = await db.scalar(select(Device).where(Device.id == uuid.UUID(pairing["device"]["id"])))
    assert device.agent_token_hash == hashlib.sha256(token.encode()).hexdigest()
    # The plaintext token is never stored.
    assert token not in (device.agent_token_hash or "")

    # Listing devices never re-exposes the token.
    listed = await client.get("/api/v1/computer/agent/devices", headers=owner["headers"])
    assert listed.status_code == 200
    assert all("agent_token" not in row for row in listed.json())


async def test_agent_auth_required_and_revocation_enforced(
    client: AsyncClient, owner: dict
) -> None:
    no_auth = await client.post("/api/v1/computer/agent/heartbeat", json={})
    assert no_auth.status_code == 401
    wrong = await client.post(
        "/api/v1/computer/agent/heartbeat",
        json={},
        headers={"Authorization": "Bearer nxra_wrong-token-value-123456"},
    )
    assert wrong.status_code == 401

    pairing = await _pair(client, owner)
    ok = await client.post(
        "/api/v1/computer/agent/heartbeat",
        json={"agent_version": "1.0.0"},
        headers=_auth(pairing),
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["paused"] is False

    revoke = await client.post(
        f"/api/v1/devices/{pairing['device']['id']}/revoke", headers=owner["headers"]
    )
    assert revoke.status_code == 200, revoke.text
    after = await client.post(
        "/api/v1/computer/agent/heartbeat", json={}, headers=_auth(pairing)
    )
    assert after.status_code == 401


async def test_owner_endpoints_require_authentication(client: AsyncClient, owner: dict) -> None:
    client.cookies.clear()  # drop the owner session established by the fixture
    for method, path in [
        ("get", "/api/v1/computer/agent/devices"),
        ("get", "/api/v1/computer/agent/tasks"),
    ]:
        response = await getattr(client, method)(path)
        assert response.status_code == 401, path
    response = await client.post(
        "/api/v1/computer/agent/tasks", json={"capability": "system.info"}
    )
    assert response.status_code == 401


# ---------------------------------------------------------------------------
# Level 1: direct execution queue
# ---------------------------------------------------------------------------


async def test_level1_task_runs_through_agent_once(client: AsyncClient, owner: dict) -> None:
    pairing = await _pair(client, owner)
    created = await _create_task(client, owner, "system.info", {})
    assert created["status"] == 201
    task = created["body"]
    assert task["status"] == "queued"
    assert task["level"] == 1
    task_id = task["id"]

    poll = await client.post("/api/v1/computer/agent/poll", headers=_auth(pairing))
    assert poll.status_code == 200, poll.text
    claimed = poll.json()["task"]
    assert claimed["id"] == task_id
    assert claimed["capability"] == "system.info"

    # Second poll finds nothing (the task is claimed exactly once).
    empty = await client.post("/api/v1/computer/agent/poll", headers=_auth(pairing))
    assert empty.json()["task"] is None

    result = await client.post(
        f"/api/v1/computer/agent/tasks/{task_id}/result",
        json={"status": "completed", "result": {"ram_total_gb": 14.86}, "duration_ms": 42},
        headers=_auth(pairing),
    )
    assert result.status_code == 200
    assert result.json() == {"ok": True, "recorded": True, "status": "completed"}

    # Replay of the same result is acknowledged but never re-recorded.
    replay = await client.post(
        f"/api/v1/computer/agent/tasks/{task_id}/result",
        json={"status": "completed", "result": {"ram_total_gb": 999}},
        headers=_auth(pairing),
    )
    assert replay.json() == {"ok": True, "recorded": False, "status": "completed"}

    final = await client.get(f"/api/v1/computer/agent/tasks/{task_id}", headers=owner["headers"])
    body = final.json()
    assert body["status"] == "completed"
    assert body["result"] == {"ram_total_gb": 14.86}
    assert body["finished_at"] is not None


async def test_concurrent_polls_claim_once(client: AsyncClient, owner: dict) -> None:
    from app.db.session import get_session_factory

    pairing = await _pair(client, owner)
    created = await _create_task(client, owner, "system.info", {})
    task_id = created["body"]["id"]

    from app.api.v1.computer_agent import poll_task

    factory = get_session_factory()
    async with factory() as sa, factory() as sb:
        claims = await asyncio.gather(
            poll_task(db=sa, authorization=_auth(pairing)["Authorization"]),
            poll_task(db=sb, authorization=_auth(pairing)["Authorization"]),
        )
    claimed_ids = [c["task"]["id"] for c in claims if c.get("task")]
    assert claimed_ids == [task_id]


async def test_idempotency_key_returns_same_task(client: AsyncClient, owner: dict) -> None:
    await _pair(client, owner)
    first = await _create_task(client, owner, "system.info", {}, idempotency_key="open-youtube-1")
    second = await _create_task(client, owner, "system.info", {}, idempotency_key="open-youtube-1")
    assert first["body"]["id"] == second["body"]["id"]


# ---------------------------------------------------------------------------
# Level 2/3: approval lifecycle
# ---------------------------------------------------------------------------


async def test_level2_requires_approval_before_dispatch(client: AsyncClient, owner: dict) -> None:
    pairing = await _pair(client, owner)
    created = await _create_task(
        client, owner, "fs.delete", {"path": "C:\\Users\\USER\\Documents\\tmp.txt"}
    )
    assert created["status"] == 201
    task = created["body"]
    assert task["status"] == "pending_approval"
    assert task["level"] == 3  # deletion is high-impact

    # Not dispatchable before approval.
    poll = await client.post("/api/v1/computer/agent/poll", headers=_auth(pairing))
    assert poll.json()["task"] is None

    # Level 3 cannot be approved without a fresh re-authentication grant.
    denied = await client.post(
        f"/api/v1/computer/agent/tasks/{task['id']}/approve", headers=owner["headers"]
    )
    assert denied.status_code == 401
    assert denied.json()["error"]["code"] == "REAUTH_REQUIRED"

    rejected = await client.post(
        f"/api/v1/computer/agent/tasks/{task['id']}/reject", headers=owner["headers"]
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"


async def test_level3_approval_requires_and_consumes_reauth(
    client: AsyncClient, owner: dict
) -> None:
    pairing = await _pair(client, owner)
    created = await _create_task(
        client, owner, "fs.delete", {"path": "C:\\Users\\USER\\Documents\\tmp.txt"}
    )
    task = created["body"]
    assert task["level"] == 3

    grant = await client.post(
        "/api/v1/auth/reauth",
        headers=owner["headers"],
        json={"password": "correct-horse-battery-staple"},
    )
    assert grant.status_code == 200, grant.text
    reauth_token = grant.json()["reauth_token"]

    approved = await client.post(
        f"/api/v1/computer/agent/tasks/{task['id']}/approve",
        headers={**owner["headers"], "X-Reauth-Token": reauth_token},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "queued"

    # The grant was single-use: a second Level-3 task cannot reuse it.
    second = await _create_task(
        client, owner, "fs.delete", {"path": "C:\\Users\\USER\\Documents\\tmp2.txt"}
    )
    replay = await client.post(
        f"/api/v1/computer/agent/tasks/{second['body']['id']}/approve",
        headers={**owner["headers"], "X-Reauth-Token": reauth_token},
    )
    assert replay.status_code == 401

    # The queued Level-3 task is dispatched to the agent exactly once.
    poll = await client.post("/api/v1/computer/agent/poll", headers=_auth(pairing))
    assert poll.json()["task"]["id"] == task["id"]


async def test_level2_approve_then_execute(client: AsyncClient, owner: dict) -> None:
    pairing = await _pair(client, owner)
    created = await _create_task(
        client, owner, "fs.write", {"path": "C:\\Users\\USER\\Documents\\note.txt", "content": "hi"}
    )
    task = created["body"]
    assert task["status"] == "pending_approval"
    assert task["level"] == 2

    approved = await client.post(
        f"/api/v1/computer/agent/tasks/{task['id']}/approve", headers=owner["headers"]
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "queued"

    poll = await client.post("/api/v1/computer/agent/poll", headers=_auth(pairing))
    claimed = poll.json()["task"]
    assert claimed["id"] == task["id"]

    result = await client.post(
        f"/api/v1/computer/agent/tasks/{task['id']}/result",
        json={
            "status": "failed",
            "error_code": "PERMISSION_DENIED",
            "error_message": "outside roots",
        },
        headers=_auth(pairing),
    )
    assert result.json()["status"] == "failed"
    final = await client.get(f"/api/v1/computer/agent/tasks/{task['id']}", headers=owner["headers"])
    assert final.json()["status"] == "failed"
    assert final.json()["error_code"] == "PERMISSION_DENIED"


async def test_cancel_queued_task_prevents_execution(client: AsyncClient, owner: dict) -> None:
    pairing = await _pair(client, owner)
    created = await _create_task(client, owner, "system.info", {})
    task_id = created["body"]["id"]
    cancelled = await client.post(
        f"/api/v1/computer/agent/tasks/{task_id}/cancel", headers=owner["headers"]
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    poll = await client.post("/api/v1/computer/agent/poll", headers=_auth(pairing))
    assert poll.json()["task"] is None


async def test_expired_task_is_not_dispatched(client: AsyncClient, owner: dict, db) -> None:
    from datetime import UTC, datetime, timedelta

    from app.modules.computer.models import AgentTask

    pairing = await _pair(client, owner)
    created = await _create_task(client, owner, "system.info", {})
    task = await db.get(AgentTask, uuid.UUID(created["body"]["id"]))
    task.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db.commit()

    poll = await client.post("/api/v1/computer/agent/poll", headers=_auth(pairing))
    assert poll.json()["task"] is None
    final = await client.get(
        f"/api/v1/computer/agent/tasks/{created['body']['id']}", headers=owner["headers"]
    )
    assert final.json()["status"] == "expired"


async def test_paused_agent_receives_no_tasks(client: AsyncClient, owner: dict) -> None:
    pairing = await _pair(client, owner)
    await _create_task(client, owner, "system.info", {})
    pause = await client.post(
        f"/api/v1/computer/agent/devices/{pairing['device']['id']}/pause",
        headers=owner["headers"],
        json={"paused": True},
    )
    assert pause.status_code == 200
    assert pause.json()["paused"] is True
    poll = await client.post("/api/v1/computer/agent/poll", headers=_auth(pairing))
    assert poll.json()["task"] is None
    assert poll.json()["paused"] is True

    resume = await client.post(
        f"/api/v1/computer/agent/devices/{pairing['device']['id']}/pause",
        headers=owner["headers"],
        json={"paused": False},
    )
    assert resume.json()["paused"] is False
    poll2 = await client.post("/api/v1/computer/agent/poll", headers=_auth(pairing))
    assert poll2.json()["task"] is not None


# ---------------------------------------------------------------------------
# Validation and isolation
# ---------------------------------------------------------------------------


async def test_unknown_capability_rejected(client: AsyncClient, owner: dict) -> None:
    created = await _create_task(client, owner, "terminal.unrestricted", {})
    assert created["status"] == 400


async def test_cross_owner_task_access_is_not_found(client: AsyncClient, owner: dict, db) -> None:
    from app.modules.computer.models import AgentTask
    from app.modules.users.models import User

    created = await _create_task(client, owner, "system.info", {})
    task_id = uuid.UUID(created["body"]["id"])

    stranger = User(
        email="stranger@example.com",
        password_hash="x",
        display_name="stranger",
        role="viewer",
    )
    db.add(stranger)
    await db.commit()

    # The owner-scoped lookup used by every owner endpoint must not find it.
    from app.api.v1.computer_agent import _owned_task
    from app.core.errors import NotFound

    with pytest.raises(NotFound):
        await _owned_task(db, stranger, task_id)
    row = await db.get(AgentTask, task_id)
    assert row is not None and row.user_id != stranger.id


# ---------------------------------------------------------------------------
# Telegram approval execution (Mission 15 §6)
# ---------------------------------------------------------------------------


async def _link_telegram(db, owner: dict, telegram_user_id: int) -> None:
    import uuid as _uuid

    from app.modules.integrations import telegram_service

    user_id = _uuid.UUID(owner["user"]["id"])
    code, _expires = await telegram_service.mint_link_code(db, user_id=user_id)
    await telegram_service.redeem_link_code(
        db,
        code=code,
        telegram_user_id=telegram_user_id,
        chat_id=telegram_user_id,
        username="tg-owner",
    )
    await db.commit()


async def _tg_message(db, telegram_user_id: int, text: str) -> dict:
    from app.core.config import get_settings
    from app.modules.integrations import telegram_service

    return await telegram_service.handle_update(
        db,
        settings=get_settings(),
        update={
            "message": {
                "text": text,
                "from": {"id": telegram_user_id, "username": "tg-owner"},
                "chat": {"id": telegram_user_id},
            }
        },
    )


async def test_telegram_approve_executes_single_pending_task(
    client: AsyncClient, owner: dict, db
) -> None:
    await _pair(client, owner)
    await _link_telegram(db, owner, 660001)
    created = await _create_task(
        client, owner, "fs.write", {"path": "C:\\Users\\USER\\Documents\\note.txt", "content": "hi"}
    )
    task_id = created["body"]["id"]
    assert created["body"]["status"] == "pending_approval"

    reply = await _tg_message(db, 660001, "approve")
    await db.commit()
    assert reply.get("sent") is not None
    row = await client.get(f"/api/v1/computer/agent/tasks/{task_id}", headers=owner["headers"])
    assert row.json()["status"] == "queued"

    # A second "approve" must not re-approve or double-execute anything.
    again = await _tg_message(db, 660001, "approve")
    await db.commit()
    assert again.get("ok") is True
    assert (
        await client.get(f"/api/v1/computer/agent/tasks/{task_id}", headers=owner["headers"])
    ).json()["status"] == "queued"


async def test_telegram_approve_ambiguous_requires_id(client: AsyncClient, owner: dict, db) -> None:
    await _pair(client, owner)
    await _link_telegram(db, owner, 660002)
    first = await _create_task(
        client, owner, "fs.write", {"path": "C:\\Users\\USER\\Documents\\a.txt", "content": "a"}
    )
    second = await _create_task(
        client, owner, "fs.write", {"path": "C:\\Users\\USER\\Documents\\b.txt", "content": "b"}
    )
    reply = await _tg_message(db, 660002, "approve")
    await db.commit()
    assert reply.get("ok") is True
    for task in (first, second):
        row = await client.get(
            f"/api/v1/computer/agent/tasks/{task['body']['id']}", headers=owner["headers"]
        )
        assert row.json()["status"] == "pending_approval"

    # Explicit ID resolves the ambiguity for exactly that task. The full ID is
    # used because UUIDv7 prefixes are timestamp-based (same-ms tasks collide).
    short_id = first["body"]["id"]
    await _tg_message(db, 660002, f"approve {short_id}")
    await db.commit()
    assert (
        await client.get(
            f"/api/v1/computer/agent/tasks/{first['body']['id']}", headers=owner["headers"]
        )
    ).json()["status"] == "queued"
    assert (
        await client.get(
            f"/api/v1/computer/agent/tasks/{second['body']['id']}", headers=owner["headers"]
        )
    ).json()["status"] == "pending_approval"


async def test_telegram_cannot_approve_level3(client: AsyncClient, owner: dict, db) -> None:
    await _pair(client, owner)
    await _link_telegram(db, owner, 660003)
    created = await _create_task(
        client, owner, "fs.delete", {"path": "C:\\Users\\USER\\Documents\\tmp.txt"}
    )
    assert created["body"]["level"] == 3
    reply = await _tg_message(db, 660003, "approve")
    await db.commit()
    assert reply.get("ok") is True
    row = await client.get(
        f"/api/v1/computer/agent/tasks/{created['body']['id']}", headers=owner["headers"]
    )
    assert row.json()["status"] == "pending_approval"


# ---------------------------------------------------------------------------
# Orchestrator tools (agent dispatch)
# ---------------------------------------------------------------------------


async def _tool_ctx(db, owner: dict):
    from app.ai.tools.base import ToolContext
    from app.core.authz import OperatingMode
    from app.core.config import get_settings
    from app.modules.users.service import get_by_email

    user = await get_by_email(db, owner["user"]["email"])
    return ToolContext(
        db=db,
        user=user,
        app_settings=get_settings(),
        mode=OperatingMode.MANUAL,
        autonomy_paused=False,
    )


async def test_agent_tool_status_and_offline_errors(client: AsyncClient, owner: dict, db) -> None:
    from app.ai.tools.agent_tools import AgentStatusArgs, SystemInfoArgs, agent_status, system_info
    from app.ai.tools.base import ToolError

    ctx = await _tool_ctx(db, owner)
    status = await agent_status(ctx, AgentStatusArgs())
    assert status["agents"] == []

    # No paired agent → explicit, honest error (never a fake execution).
    with pytest.raises(ToolError) as exc:
        await system_info(ctx, SystemInfoArgs())
    assert exc.value.code == "AGENT_NOT_PAIRED"

    pairing = await _pair(client, owner)
    assert pairing["device"]["paired"] is True
    # Paired but never heartbeated → offline error.
    with pytest.raises(ToolError) as exc2:
        await system_info(ctx, SystemInfoArgs())
    assert exc2.value.code == "AGENT_OFFLINE"


async def test_agent_task_tool_queues_after_approval(client: AsyncClient, owner: dict, db) -> None:
    from app.ai.tools.agent_tools import AgentTaskArgs, agent_task

    pairing = await _pair(client, owner)
    # Simulate a live agent heartbeat so the device counts as online.
    beat = await client.post(
        "/api/v1/computer/agent/heartbeat",
        json={"agent_version": "1.0.0"},
        headers=_auth(pairing),
    )
    assert beat.status_code == 200
    ctx = await _tool_ctx(db, owner)
    out = await agent_task(ctx, AgentTaskArgs(capability="docker.ps", args={}))
    assert out["status"] == "queued"
    await db.commit()
    row = await client.get(
        f"/api/v1/computer/agent/tasks/{out['task_id']}", headers=owner["headers"]
    )
    assert row.json()["status"] == "queued"
    assert row.json()["requested_by"] == "ai"


# ---------------------------------------------------------------------------
# Mission 16.2: natural-language approval (typos, Bangla, Banglish)
# ---------------------------------------------------------------------------


def test_approval_text_recognizes_typos_and_bangla() -> None:
    from app.modules.integrations.telegram_service import _is_approval_text

    for text in [
        "approve",
        "approved",
        "aproved",  # reported typo
        "aprove",
        "yes approve",
        "yes, execute",
        "অনুমোদন দিলাম",
        "অনুমতি দিলাম",
        "ঠিক আছে, করো",
        "হ্যাঁ, করো",
        "theek ache koro",
        "approve korlam",
        "eta approve korlam",
    ]:
        assert _is_approval_text(text) is True, text
    for text in [
        "youtube open koro",  # a command, not an approval
        "notepad open koro",
        "cancel the task",
        "ok",
        "",
        "what is my name?",
    ]:
        assert _is_approval_text(text) is False, text


@pytest.mark.asyncio
async def test_telegram_typo_approval_transitions_task(
    client: AsyncClient, owner: dict, db
) -> None:
    await _pair(client, owner)
    await _link_telegram(db, owner, 660010)
    created = await _create_task(
        client, owner, "fs.write", {"path": "C:\\Users\\USER\\Documents\\typo.txt", "content": "x"}
    )
    task_id = created["body"]["id"]
    await _tg_message(db, 660010, "aproved")
    await db.commit()
    row = await client.get(f"/api/v1/computer/agent/tasks/{task_id}", headers=owner["headers"])
    assert row.json()["status"] == "queued"

    second = await _create_task(
        client,
        owner,
        "fs.write",
        {"path": "C:\\Users\\USER\\Documents\\bangla.txt", "content": "y"},
    )
    await _tg_message(db, 660010, "হ্যাঁ, করো")
    await db.commit()
    row2 = await client.get(
        f"/api/v1/computer/agent/tasks/{second['body']['id']}", headers=owner["headers"]
    )
    assert row2.json()["status"] == "queued"


@pytest.mark.asyncio
async def test_telegram_approve_with_web_only_proposal_gives_guidance(
    client: AsyncClient, owner: dict, db
) -> None:
    """When only an ActionProposal is pending, approval explains the web-only path."""
    from datetime import UTC, datetime, timedelta

    from app.modules.ai.models import ActionProposal

    await _link_telegram(db, owner, 660011)
    proposal = ActionProposal(
        user_id=uuid.UUID(owner["user"]["id"]),
        tool="settings.update_preferences",
        args={},
        args_hash="0" * 64,
        level=3,
        risk="medium",
        preview_md="test proposal",
        status="pending",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    db.add(proposal)
    await db.commit()
    reply = await _tg_message(db, 660011, "approve")
    await db.commit()
    assert reply.get("ok") is True
    row = await db.get(ActionProposal, proposal.id)
    assert row.status == "pending"  # never executed from Telegram


# ---------------------------------------------------------------------------
# Mission 17: browser capabilities follow the risk levels
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_browser_capabilities_follow_risk_levels(
    client: AsyncClient, owner: dict
) -> None:
    """Read-only browser ops queue directly; typing/upload need approval."""
    await _pair(client, owner)

    direct = await _create_task(client, owner, "browser.get_page_info", {})
    assert direct["body"]["status"] == "queued"
    assert direct["body"]["level"] == 0

    visible = await _create_task(client, owner, "browser.get_visible_text", {})
    assert visible["body"]["status"] == "queued"

    click = await _create_task(client, owner, "browser.click", {"selector": "a"})
    assert click["body"]["status"] == "queued"
    assert click["body"]["level"] == 1

    for capability, args in [
        ("browser.type_text", {"selector": "input", "text": "hello"}),
        ("browser.select_option", {"selector": "select", "value": "x"}),
        (
            "browser.upload_file",
            {"selector": "input[type=file]", "path": "C:\\Users\\USER\\Documents\\cv.pdf"},
        ),
    ]:
        task = await _create_task(client, owner, capability, args)
        assert task["body"]["status"] == "pending_approval", capability
        assert task["body"]["level"] == 2, capability

    unknown = await _create_task(client, owner, "browser.execute_js", {"code": "alert(1)"})
    assert unknown["status"] == 400


async def test_idempotency_unique_constraint_blocks_duplicate_rows(
    client: AsyncClient, owner: dict, db
) -> None:
    """The DB constraint (not just the SELECT check) prevents duplicate rows."""
    from app.modules.computer.models import AgentTask
    from sqlalchemy.exc import IntegrityError

    await _pair(client, owner)
    created = await _create_task(
        client, owner, "system.info", {}, idempotency_key="constraint-key-1"
    )
    assert created["status"] == 201

    duplicate = AgentTask(
        user_id=uuid.UUID(owner["user"]["id"]),
        capability="system.info",
        args={},
        level=1,
        status="queued",
        idempotency_key="constraint-key-1",
    )
    db.add(duplicate)
    with pytest.raises(IntegrityError):
        await db.flush()
    await db.rollback()
