"""Integration tests for the Phase 3 pipeline through the real API and database."""

from __future__ import annotations

import json
from typing import Any

import pytest
from app.ai.tools.base import ToolContext
from app.ai.tools.registry import tool_registry
from app.core.authz import OperatingMode
from app.core.config import get_settings
from app.modules.ai.models import ActionProposal, LLMCall
from app.modules.users.models import User
from httpx import AsyncClient
from sqlalchemy import select, text

pytestmark = pytest.mark.integration

OWNER_PASSWORD = "correct-horse-battery-staple"


@pytest.fixture(autouse=True)
async def reset_ai_config(db) -> None:
    """Keep AI configuration deterministic regardless of test order.

    The provider/model rows are migration-seeded and deliberately survive the
    normal truncation, so tests that change them must restore the baseline.
    """
    await db.execute(
        text(
            "UPDATE ai.providers SET api_key_enc = NULL, base_url = NULL, "
            "is_enabled = (name = 'fake'), health_status = 'unknown' WHERE name <> 'fake'"
        )
    )
    await db.execute(
        text("UPDATE ai.providers SET is_enabled = true, health_status = 'ok' WHERE name = 'fake'")
    )
    await db.execute(text("DELETE FROM ai.models WHERE provider_name <> 'fake'"))
    await db.execute(
        text(
            "UPDATE ai.models SET is_enabled = true, is_default = true, tier = 'fast', "
            "input_cost_per_mtok = 1.0, output_cost_per_mtok = 2.0 "
            "WHERE provider_name = 'fake'"
        )
    )
    await db.commit()


def parse_sse(raw: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw.replace("\r\n", "\n").split("\n\n"):
        if not block.strip():
            continue
        event: str | None = None
        data: dict[str, Any] | None = None
        for line in block.splitlines():
            if line.startswith("event: "):
                event = line[len("event: ") :]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: ") :])
        if event is not None and data is not None:
            events.append((event, data))
    return events


async def chat(
    client: AsyncClient,
    owner: dict,
    message: str,
    *,
    conversation_id: str | None = None,
) -> tuple[int, list[tuple[str, dict[str, Any]]]]:
    payload: dict[str, Any] = {"message": message}
    if conversation_id is not None:
        payload["conversation_id"] = conversation_id
    response = await client.post("/api/v1/chat/stream", headers=owner["headers"], json=payload)
    if response.status_code != 200:
        return response.status_code, []
    return response.status_code, parse_sse(response.text)


def event_names(events: list[tuple[str, dict[str, Any]]]) -> list[str]:
    return [name for name, _ in events]


def first(events: list[tuple[str, dict[str, Any]]], name: str) -> dict[str, Any]:
    for event_name, data in events:
        if event_name == name:
            return data
    raise AssertionError(f"event {name} not found in {event_names(events)}")


async def make_proposal(client: AsyncClient, owner: dict, message: str) -> dict[str, Any]:
    status, events = await chat(client, owner, message)
    assert status == 200
    return first(events, "proposal")


async def reauth(client: AsyncClient, owner: dict) -> str:
    response = await client.post(
        "/api/v1/auth/reauth",
        headers=owner["headers"],
        json={"password": OWNER_PASSWORD},
    )
    assert response.status_code == 200, response.text
    return response.json()["reauth_token"]


# ---------------------------------------------------------------------------
# Chat pipeline
# ---------------------------------------------------------------------------


async def test_direct_health_command_bypasses_the_model(client: AsyncClient, owner: dict) -> None:
    status, events = await chat(client, owner, "/health")
    assert status == 200
    assert event_names(events)[0] == "run_started"
    assert "token" in event_names(events)
    done = first(events, "done")
    assert done["status"] == "completed"
    assert done["usage"]["total_tokens"] == 0
    assert done["citations"][0]["tool"] == "system.health"


async def test_plain_chat_streams_and_persists(client: AsyncClient, owner: dict) -> None:
    status, events = await chat(client, owner, "what should I focus on today?")
    assert status == 200
    names = event_names(events)
    assert names[0] == "run_started"
    assert "synthesis_started" in names
    assert "token" in names
    done = first(events, "done")
    assert done["status"] == "completed"
    assert done["model"] == "fake:nexora-fake-1"
    assert done["usage"]["prompt_tokens"] > 0
    assert "fake_provider" in done["warnings"]

    conversation_id = done["conversation_id"]
    messages = await client.get(f"/api/v1/conversations/{conversation_id}/messages")
    assert messages.status_code == 200
    body = messages.json()
    assert [row["role"] for row in body] == ["user", "assistant"]
    assert body[1]["content"].strip()


async def test_read_tool_plan_executes_and_is_cited(client: AsyncClient, owner: dict) -> None:
    status, events = await chat(client, owner, "show me my preferences")
    assert status == 200
    done = first(events, "done")
    assert done["status"] == "completed"
    cited = {citation["tool"] for citation in done["citations"]}
    assert "settings.get" in cited


async def test_run_trace_is_recorded(client: AsyncClient, owner: dict) -> None:
    _status, events = await chat(client, owner, "show me my preferences")
    done = first(events, "done")
    run = await client.get(f"/api/v1/runs/{done['run_id']}")
    assert run.status_code == 200
    body = run.json()
    assert body["status"] == "completed"
    kinds = [step["kind"] for step in body["steps"]]
    assert "plan" in kinds
    assert "tool" in kinds
    assert "verify" in kinds
    assert body["token_in"] > 0


# ---------------------------------------------------------------------------
# Approvals: proposal, approve, reject, tamper, replay, expiry, pause
# ---------------------------------------------------------------------------


async def test_mutating_request_creates_proposal_not_execution(
    client: AsyncClient, owner: dict
) -> None:
    _status, events = await chat(client, owner, "change my theme to dark")
    assert "proposal" in event_names(events)
    done = first(events, "done")
    assert done["status"] == "awaiting_approval"

    settings = await client.get("/api/v1/settings")
    assert settings.json()["theme"] == "system"


async def test_approval_requires_reauthentication(client: AsyncClient, owner: dict) -> None:
    proposal = await make_proposal(client, owner, "change my theme to dark")
    response = await client.post(
        f"/api/v1/approvals/{proposal['id']}/approve",
        headers=owner["headers"],
        json={},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "REAUTH_REQUIRED"


async def test_approved_proposal_executes_once(client: AsyncClient, owner: dict) -> None:
    proposal = await make_proposal(client, owner, "change my theme to dark")
    token = await reauth(client, owner)
    response = await client.post(
        f"/api/v1/approvals/{proposal['id']}/approve",
        headers={**owner["headers"], "X-Reauth-Token": token},
        json={"note": "approved in test"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "executed"
    settings = await client.get("/api/v1/settings")
    assert settings.json()["theme"] == "dark"


async def test_rejected_proposal_does_not_execute(client: AsyncClient, owner: dict) -> None:
    proposal = await make_proposal(client, owner, "change my theme to dark")
    response = await client.post(
        f"/api/v1/approvals/{proposal['id']}/reject",
        headers=owner["headers"],
        json={"reason": "not now"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    settings = await client.get("/api/v1/settings")
    assert settings.json()["theme"] == "system"


async def test_tampered_proposal_is_rejected(client: AsyncClient, owner: dict, db) -> None:
    proposal = await make_proposal(client, owner, "change my theme to dark")
    row = await db.get(ActionProposal, proposal["id"])
    assert row is not None
    row.args = {"theme": "light"}
    await db.commit()

    token = await reauth(client, owner)
    response = await client.post(
        f"/api/v1/approvals/{proposal['id']}/approve",
        headers={**owner["headers"], "X-Reauth-Token": token},
        json={},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROPOSAL_STALE"


async def test_approval_cannot_be_replayed(client: AsyncClient, owner: dict) -> None:
    proposal = await make_proposal(client, owner, "change my theme to dark")
    token = await reauth(client, owner)
    headers = {**owner["headers"], "X-Reauth-Token": token}
    first_attempt = await client.post(
        f"/api/v1/approvals/{proposal['id']}/approve", headers=headers, json={}
    )
    assert first_attempt.status_code == 200

    token2 = await reauth(client, owner)
    second_attempt = await client.post(
        f"/api/v1/approvals/{proposal['id']}/approve",
        headers={**owner["headers"], "X-Reauth-Token": token2},
        json={},
    )
    assert second_attempt.status_code == 409
    assert second_attempt.json()["error"]["code"] == "PROPOSAL_NOT_PENDING"


async def test_expired_proposal_cannot_be_approved(client: AsyncClient, owner: dict, db) -> None:
    proposal = await make_proposal(client, owner, "change my theme to dark")
    row = await db.get(ActionProposal, proposal["id"])
    assert row is not None
    row.expires_at = row.created_at
    await db.commit()

    token = await reauth(client, owner)
    response = await client.post(
        f"/api/v1/approvals/{proposal['id']}/approve",
        headers={**owner["headers"], "X-Reauth-Token": token},
        json={},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROPOSAL_EXPIRED"


async def test_paused_autonomy_blocks_proposals(client: AsyncClient, owner: dict) -> None:
    pause = await client.post("/api/v1/settings/autonomy/pause", headers=owner["headers"])
    assert pause.status_code == 200
    _status, events = await chat(client, owner, "change my theme to dark")
    assert "proposal" not in event_names(events)
    done = first(events, "done")
    assert "autonomy_paused" in done["warnings"]


# ---------------------------------------------------------------------------
# Central tool enforcement
# ---------------------------------------------------------------------------


async def test_tool_registry_denies_unknown_invalid_and_unapproved(owner: dict, db) -> None:
    user = await db.scalar(select(User).where(User.email == "owner@nexora.app"))
    assert user is not None
    ctx = ToolContext(
        db=db,
        user=user,
        app_settings=get_settings(),
        mode=OperatingMode.MANUAL,
        autonomy_paused=False,
    )

    unknown = await tool_registry.invoke(ctx, "filesystem.delete_everything", {})
    assert unknown.status == "denied"
    assert unknown.error_code == "TOOL_NOT_FOUND"

    invalid = await tool_registry.invoke(ctx, "settings.update_preferences", {"theme": "neon"})
    assert invalid.status == "denied"
    assert invalid.error_code == "TOOL_ARGUMENT_INVALID"

    unapproved = await tool_registry.invoke(ctx, "settings.update_preferences", {"theme": "dark"})
    assert unapproved.status == "denied"
    assert unapproved.error_code == "APPROVAL_REQUIRED"

    allowed = await tool_registry.invoke(ctx, "settings.get", {})
    assert allowed.status == "ok"
    assert allowed.result is not None
    await db.rollback()


# ---------------------------------------------------------------------------
# Conversations, providers, models, tools, usage
# ---------------------------------------------------------------------------


async def test_conversation_crud(client: AsyncClient, owner: dict) -> None:
    created = await client.post(
        "/api/v1/conversations", headers=owner["headers"], json={"title": "Planning"}
    )
    assert created.status_code == 201
    conversation_id = created.json()["id"]

    listed = await client.get("/api/v1/conversations")
    assert listed.status_code == 200
    assert any(row["id"] == conversation_id for row in listed.json())

    fetched = await client.get(f"/api/v1/conversations/{conversation_id}")
    assert fetched.status_code == 200

    archived = await client.delete(
        f"/api/v1/conversations/{conversation_id}", headers=owner["headers"]
    )
    assert archived.status_code == 204
    gone = await client.get(f"/api/v1/conversations/{conversation_id}")
    assert gone.status_code == 404


async def test_provider_key_is_never_echoed(client: AsyncClient, owner: dict) -> None:
    listed = await client.get("/api/v1/ai/providers")
    assert listed.status_code == 200
    by_name = {row["name"]: row for row in listed.json()}
    assert by_name["fake"]["configured"] is True
    assert by_name["openai"]["configured"] is False
    assert by_name["openai"]["key_hint"] is None
    assert "api_key" not in json.dumps(listed.json())

    secret = "sk-test-abcd1234"
    updated = await client.put(
        "/api/v1/ai/providers/openai",
        headers=owner["headers"],
        json={"api_key": secret, "is_enabled": True},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["configured"] is True
    assert body["is_enabled"] is True
    assert body["key_hint"].endswith("1234")
    assert secret not in updated.text

    removed = await client.delete("/api/v1/ai/providers/openai", headers=owner["headers"])
    assert removed.status_code == 200
    assert removed.json()["configured"] is False


async def test_provider_without_key_cannot_be_enabled(client: AsyncClient, owner: dict) -> None:
    response = await client.put(
        "/api/v1/ai/providers/anthropic",
        headers=owner["headers"],
        json={"is_enabled": True},
    )
    assert response.status_code == 400


async def test_model_pricing_is_editable(client: AsyncClient, owner: dict) -> None:
    models = await client.get("/api/v1/ai/models")
    assert models.status_code == 200
    fake = next(row for row in models.json() if row["model_id"] == "nexora-fake-1")

    updated = await client.patch(
        f"/api/v1/ai/models/{fake['id']}",
        headers=owner["headers"],
        json={"input_cost_per_mtok": 0.5, "output_cost_per_mtok": 0.75, "tier": "standard"},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["input_cost_per_mtok"] == 0.5
    assert body["tier"] == "standard"


async def test_tool_catalogue_endpoint(client: AsyncClient, owner: dict) -> None:
    response = await client.get("/api/v1/ai/tools")
    assert response.status_code == 200
    by_name = {row["name"]: row for row in response.json()}
    original_core = {
        "system.health",
        "settings.get",
        "settings.update_preferences",
        "conversation.rename",
        "memory.search",
    }
    assert original_core <= set(by_name)  # original tools preserved
    # Phase 4 + Phase 5 extension tools registered through the same registry.
    phase45 = {
        "productivity.create_task",
        "academics.generate_study_plan",
        "knowledge.search",
        "life.prepare_week",
        "fs.read",
        "terminal.run",
        "workflow.run",
    }
    assert phase45 <= set(by_name)
    assert by_name["settings.update_preferences"]["mutating"] is True
    assert by_name["settings.update_preferences"]["level"] == 3
    assert by_name["system.health"]["level"] == 0
    # Mutating tools always require approval; read-only tools never do.
    for row in by_name.values():
        if row["mutating"]:
            assert row["requires_approval"] is True
        else:
            assert row["requires_approval"] is False


async def test_usage_accumulates_and_respects_budgets(client: AsyncClient, owner: dict) -> None:
    await chat(client, owner, "tell me something useful")
    response = await client.get("/api/v1/ai/usage")
    assert response.status_code == 200
    body = response.json()
    # General-knowledge source: no personal memory and no planner call, so a
    # conversational turn records the synthesis call only.
    assert body["today"]["calls"] >= 1
    # Free-only policy: the fake/free model is billed at exactly zero, and the
    # usage ledger must reflect that honestly instead of inventing a price.
    assert body["today"]["cost_usd"] == 0.0
    assert body["totals_30_days"]["calls"] >= 1
    assert body["daily_budget_usd"] > 0
    assert body["run_budget_usd"] > 0

    llm_calls = await client.get("/api/v1/ai/usage")  # second read is stable
    assert llm_calls.status_code == 200


async def test_llm_calls_are_recorded_in_database(client: AsyncClient, owner: dict, db) -> None:
    _status, events = await chat(client, owner, "tell me something useful")
    done = first(events, "done")
    rows = list(
        (
            await db.scalars(
                select(LLMCall).where(LLMCall.run_id == done["run_id"]).order_by(LLMCall.created_at)
            )
        ).all()
    )
    purposes = {row.purpose for row in rows}
    # General-knowledge source skips the planner; the recorded call is synthesis.
    assert purposes == {"synthesize"}
    assert all(row.provider == "fake" for row in rows)
    assert all(row.cost_usd >= 0 for row in rows)
