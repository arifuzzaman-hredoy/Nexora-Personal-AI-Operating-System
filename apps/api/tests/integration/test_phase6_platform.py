"""Phase 6 platform tests: free-only policy, routing, devices, notifications,
Telegram linking/authz, voice fake path, readiness/metrics.

Live-provider claims are never made here: hosted free-tier models stay
``NOT VERIFIED`` until an operator key + verify succeed on a real deployment.
"""

from __future__ import annotations

import asyncio
import base64
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

MASTER_KEY = base64.b64encode(b"x" * 32).decode()
DB_URL = "postgresql+psycopg://nexora:secret@127.0.0.1:5432/nexora_test"


def _settings(**overrides):
    from app.core.config import Settings

    kwargs: dict = {
        "master_key": MASTER_KEY,
        "database_url": DB_URL,
        "_env_file": None,
    }
    kwargs.update(overrides)
    return Settings(**kwargs)


def _model(provider: str, model_id: str, *, billing="unknown", verified=False, **kw):
    from app.modules.ai.models import AIModel

    return AIModel(
        provider_name=provider,
        model_id=model_id,
        display_name=model_id,
        context_window=kw.pop("context_window", 128_000),
        max_output=kw.pop("max_output", 8_192),
        tier=kw.pop("tier", "standard"),
        billing=billing,
        hosting=kw.pop("hosting", "hosted"),
        last_verified_at=datetime.now(UTC) if verified else None,
        **kw,
    )


# ---------------------------------------------------------------------------
# Free-only config policy (unit)
# ---------------------------------------------------------------------------


def test_free_only_defaults_lock_paid_spend() -> None:
    settings = _settings()
    assert settings.ai_free_only is True
    assert settings.ai_paid_providers_enabled is False
    assert settings.ai_paid_fallback_enabled is False
    assert settings.ai_max_paid_spend_usd == 0
    assert settings.paid_spend_allowed is False


def test_free_only_rejects_paid_enablement() -> None:
    with pytest.raises(ValidationError):
        _settings(ai_paid_providers_enabled=True)
    with pytest.raises(ValidationError):
        _settings(ai_paid_fallback_enabled=True)
    with pytest.raises(ValidationError):
        _settings(ai_max_paid_spend_usd=5.0)


def test_paid_fallback_requires_paid_providers() -> None:
    with pytest.raises(ValidationError):
        _settings(ai_free_only=False, ai_paid_fallback_enabled=True)


def test_paid_spend_requires_explicit_opt_in() -> None:
    settings = _settings(
        ai_free_only=False, ai_paid_providers_enabled=True, ai_max_paid_spend_usd=10.0
    )
    assert settings.paid_spend_allowed is True


# ---------------------------------------------------------------------------
# Registry routing (unit, fake provider only — no network)
# ---------------------------------------------------------------------------


def test_registry_free_only_filters_paid_and_unverified() -> None:
    from app.ai.providers.fake import FakeProvider
    from app.ai.providers.registry import ProviderRegistry, Route

    fake = _model("fake", "nexora-fake-1", billing="free_local", hosting="local")
    paid = _model("openai", "gpt-5.1", billing="paid")
    unverified = _model("groq", "llama-3.3-70b-versatile", billing="free_tier")
    verified = _model("groq", "llama-3.1-8b-instant", billing="free_tier", verified=True)
    unknown = _model("openrouter", "x:free", billing="unknown")
    registry = ProviderRegistry(
        [
            Route(provider=FakeProvider(), model=paid),
            Route(provider=FakeProvider(), model=unverified),
            Route(provider=FakeProvider(), model=verified),
            Route(provider=FakeProvider(), model=unknown),
            Route(provider=FakeProvider(), model=fake),
        ],
        free_only=True,
    )
    names = [r.model.qualified_name for r in registry.route()]
    assert "fake:nexora-fake-1" in names
    assert "groq:llama-3.1-8b-instant" in names
    assert "openai:gpt-5.1" not in names
    assert "groq:llama-3.3-70b-versatile" not in names
    assert "openrouter:x:free" not in names


def test_registry_preferred_chain_and_capability_filter() -> None:
    from app.ai.providers.fake import FakeProvider
    from app.ai.providers.registry import ProviderRegistry, Route

    a = _model("groq", "a-model", billing="free_tier", verified=True, supports_tools=False)
    b = _model("groq", "b-model", billing="free_tier", verified=True, supports_tools=True)
    c = _model("ollama", "llama3.2:3b", billing="free_local", hosting="local", supports_tools=True)
    registry = ProviderRegistry(
        [Route(provider=FakeProvider(), model=m) for m in (a, b, c)], free_only=True
    )
    ordered = registry.route(preferred=["ollama:llama3.2:3b"], needs_tools=True)
    names = [r.model.qualified_name for r in ordered]
    assert names[0] == "ollama:llama3.2:3b"
    assert "groq:a-model" not in names  # capability filter narrows when a fit exists


def test_registry_prioritizes_strong_free_models() -> None:
    """Intelligence upgrade: strong free chat models rank before weak ones."""
    from app.ai.providers.fake import FakeProvider
    from app.ai.providers.registry import ProviderRegistry, Route

    models = [
        _model("groq", "openai/gpt-oss-20b", billing="free_tier", verified=True),
        _model("google_ai_studio", "gemini-2.5-flash-lite", billing="free_tier", verified=True),
        _model("google_ai_studio", "gemini-2.5-flash", billing="free_tier", verified=True),
        _model("groq", "llama-3.3-70b-versatile", billing="free_tier", verified=True),
        _model("groq", "some-tiny-unknown-model", billing="free_tier", verified=True),
    ]
    registry = ProviderRegistry(
        [Route(provider=FakeProvider(), model=m) for m in models], free_only=True
    )
    names = [r.model.qualified_name for r in registry.route()]
    assert names.index("groq:llama-3.3-70b-versatile") < names.index(
        "google_ai_studio:gemini-2.5-flash"
    )
    assert names.index("google_ai_studio:gemini-2.5-flash") < names.index(
        "google_ai_studio:gemini-2.5-flash-lite"
    )
    assert names.index("google_ai_studio:gemini-2.5-flash-lite") < names.index(
        "groq:openai/gpt-oss-20b"
    )
    assert names.index("groq:openai/gpt-oss-20b") < names.index("groq:some-tiny-unknown-model")

    # An explicit role-assignment chain still outranks the priority list.
    chained = [
        r.model.qualified_name
        for r in registry.route(preferred=["groq:openai/gpt-oss-20b"])
    ]
    assert chained[0] == "groq:openai/gpt-oss-20b"


def test_registry_excludes_removed_muse_from_all_routes() -> None:
    """Muse Ember hallucinated confirmations and broke planner JSON live:
    it is removed outright — never routed for tools OR plain chat, even when
    a stale enabled row exists. Gemini free tier outranks weaker fallbacks
    so rate limits fail over to Google AI Studio, not to removed slugs."""
    from app.ai.providers.fake import FakeProvider
    from app.ai.providers.registry import ProviderRegistry, Route

    muse = _model(
        "openrouter", "meta/muse-ember-1.1:free", billing="free_tier", verified=True,
        supports_tools=True, supports_json=True,
    )
    groq = _model(
        "groq", "llama-3.3-70b-versatile", billing="free_tier", verified=True,
        supports_tools=True, supports_json=True,
    )
    gemini = _model(
        "google_ai_studio", "gemini-2.5-flash", billing="free_tier", verified=True,
        supports_tools=True, supports_json=True,
    )
    scout = _model(
        "groq", "meta-llama/llama-4-scout-17b-16e-instruct", billing="free_tier",
        verified=True, supports_tools=True, supports_json=True,
    )
    registry = ProviderRegistry(
        [
            Route(provider=FakeProvider(), model=muse),
            Route(provider=FakeProvider(), model=scout),
            Route(provider=FakeProvider(), model=gemini),
            Route(provider=FakeProvider(), model=groq),
        ],
        free_only=True,
    )
    tool_names = [r.model.qualified_name for r in registry.route(needs_tools=True, needs_json=True)]
    assert "openrouter:meta/muse-ember-1.1:free" not in tool_names
    assert tool_names[0] == "groq:llama-3.3-70b-versatile"
    chat_names = [r.model.qualified_name for r in registry.route()]
    assert "openrouter:meta/muse-ember-1.1:free" not in chat_names
    # Gemini is the first failover after the strongest Groq model.
    assert chat_names.index("google_ai_studio:gemini-2.5-flash") < chat_names.index(
        "groq:meta-llama/llama-4-scout-17b-16e-instruct"
    )


def test_registry_load_excludes_fake_provider_in_production() -> None:
    """The seeded fake provider must never serve answers in production."""
    import asyncio
    from types import SimpleNamespace

    from app.ai.providers.registry import ProviderRegistry
    from app.modules.ai.models import AIProvider

    class _Result:
        def __init__(self, rows):
            self._rows = rows

        def all(self):
            return list(self._rows)

    class _Db:
        def __init__(self, providers, models):
            self._seq = [providers, models]

        async def scalars(self, _stmt):
            return _Result(self._seq.pop(0))

    providers = [
        AIProvider(name="fake", is_enabled=True),
        AIProvider(name="groq", is_enabled=True, api_key_enc=None),
    ]
    models = [
        _model("fake", "nexora-fake-1", billing="free_local", hosting="local"),
        _model("groq", "llama-3.3-70b-versatile", billing="free_tier", verified=True),
    ]
    settings = SimpleNamespace(
        is_production=True,
        ai_free_only=True,
        ai_provider_mode="auto",
        ai_request_timeout_seconds=30,
        provider_env_key=lambda _name: None,
    )
    registry = asyncio.run(ProviderRegistry.load(_Db(providers, models), settings))  # type: ignore[arg-type]
    names = [r.model.qualified_name for r in registry.routes]
    assert "fake:nexora-fake-1" not in names

    dev_settings = SimpleNamespace(
        is_production=False,
        ai_free_only=True,
        ai_provider_mode="auto",
        ai_request_timeout_seconds=30,
        provider_env_key=lambda _name: None,
    )
    dev_registry = asyncio.run(
        ProviderRegistry.load(_Db(providers, models), dev_settings)  # type: ignore[arg-type]
    )
    dev_names = [r.model.qualified_name for r in dev_registry.routes]
    assert "fake:nexora-fake-1" in dev_names  # dev/test convenience preserved


@pytest.mark.asyncio
async def test_registry_complete_never_invokes_paid_route() -> None:
    from app.ai.providers.base import ChatMessage, CompletionRequest, ProviderNotConfiguredError
    from app.ai.providers.fake import FakeProvider
    from app.ai.providers.registry import ProviderRegistry, Route

    called = {"n": 0}

    class ExplodingProvider(FakeProvider):
        async def complete(self, request):  # type: ignore[override]
            called["n"] += 1
            raise AssertionError("paid provider must never be invoked")

    paid = _model("openai", "gpt-5.1", billing="paid")
    registry = ProviderRegistry(
        [Route(provider=ExplodingProvider(), model=paid)], free_only=True
    )
    with pytest.raises(ProviderNotConfiguredError):
        await registry.complete(
            registry._routes,
            lambda model: CompletionRequest(
                model=model.model_id,
                messages=(ChatMessage(role="user", content="hi"),),
            ),
            max_retries=0,
        )
    assert called["n"] == 0


@pytest.mark.asyncio
async def test_orchestrator_guard_blocks_paid_under_free_only() -> None:
    from types import SimpleNamespace

    from app.ai.orchestrator import Orchestrator, PaidProviderBlocked

    paid = _model("openai", "gpt-5.1", billing="paid")
    orchestrator = Orchestrator(
        db=SimpleNamespace(),  # type: ignore[arg-type]
        user=SimpleNamespace(id=None),  # type: ignore[arg-type]
        app_settings=_settings(),
        user_settings=SimpleNamespace(),  # type: ignore[arg-type]
    )
    route = SimpleNamespace(model=paid, provider_name="openai")
    request = SimpleNamespace(token_estimate=lambda: 10)
    with pytest.raises(PaidProviderBlocked):
        await orchestrator._guard_budget(
            SimpleNamespace(cost_usd=None), route, request  # type: ignore[arg-type]
        )


# ---------------------------------------------------------------------------
# Integration: free policy + model registry + agent assignments
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_free_policy_endpoint(client: AsyncClient, owner: dict) -> None:
    resp = await client.get("/api/v1/ai/free-policy", headers=owner["headers"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["free_only"] is True
    assert body["paid_spend_allowed"] is False
    assert "fake:nexora-fake-1" in body["routable_models"]


@pytest.mark.asyncio
async def test_create_unverified_free_tier_model_stays_blocked(
    client: AsyncClient, owner: dict
) -> None:
    resp = await client.post(
        "/api/v1/ai/models",
        headers=owner["headers"],
        json={
            "provider_name": "groq",
            "model_id": "test-free-tier-model",
            "display_name": "Test Free Tier",
            "billing": "free_tier",
            "hosting": "hosted",
            "is_enabled": True,
        },
    )
    # Catalogue rows intentionally survive test truncation: a re-run may hit
    # MODEL_EXISTS, in which case reuse the previously registered row.
    if resp.status_code == 409:
        models = (await client.get("/api/v1/ai/models", headers=owner["headers"])).json()
        match = [
            m
            for m in models
            if m["provider_name"] == "groq" and m["model_id"] == "test-free-tier-model"
        ]
        assert match, "conflict reported but model missing from registry"
        created = match[0]
    else:
        assert resp.status_code == 201, resp.text
        created = resp.json()
    assert created["is_verified_free"] is False
    policy = (await client.get("/api/v1/ai/free-policy", headers=owner["headers"])).json()
    assert "groq:test-free-tier-model" in policy["blocked_models"]
    assert "groq:test-free-tier-model" not in policy["routable_models"]


@pytest.mark.asyncio
async def test_agent_assignment_roundtrip(client: AsyncClient, owner: dict) -> None:
    resp = await client.put(
        "/api/v1/ai/agent-models/orchestrator",
        headers=owner["headers"],
        json={
            "provider_name": "fake",
            "model_id": "nexora-fake-1",
            "fallback_chain": ["fake:nexora-fake-1"],
            "is_enabled": True,
        },
    )
    assert resp.status_code == 200, resp.text
    listed = await client.get("/api/v1/ai/agent-models", headers=owner["headers"])
    assert listed.status_code == 200
    roles = {row["role"]: row for row in listed.json()}
    assert roles["orchestrator"]["model_id"] == "nexora-fake-1"
    assert "coding" in roles  # every logical role is listed, assigned or not


@pytest.mark.asyncio
async def test_ai_config_requires_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/ai/free-policy")).status_code == 401
    assert (await client.get("/api/v1/ai/agent-models")).status_code == 401
    assert (await client.get("/api/v1/system/metrics")).status_code == 401
    assert (await client.get("/api/v1/voice/status")).status_code == 401


# ---------------------------------------------------------------------------
# Devices + sync status
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_device_lifecycle(client: AsyncClient, owner: dict) -> None:
    created = await client.post(
        "/api/v1/devices",
        headers=owner["headers"],
        json={"name": "Test phone", "kind": "mobile", "platform": "PWA"},
    )
    assert created.status_code == 201, created.text
    device_id = created.json()["id"]
    beat = await client.post(
        f"/api/v1/devices/{device_id}/heartbeat", headers=owner["headers"]
    )
    assert beat.status_code == 200 and beat.json()["last_seen_at"]
    revoked = await client.post(
        f"/api/v1/devices/{device_id}/revoke", headers=owner["headers"]
    )
    assert revoked.status_code == 200 and revoked.json()["revoked"] is True
    again = await client.post(
        f"/api/v1/devices/{device_id}/heartbeat", headers=owner["headers"]
    )
    assert again.status_code == 403  # revoked devices cannot heartbeat
    status_resp = await client.get("/api/v1/devices/sync-status", headers=owner["headers"])
    assert status_resp.status_code == 200, status_resp.text
    body = status_resp.json()
    assert body["architecture"] == "central backend (single source of truth)"
    assert body["revoked_devices"] >= 1


@pytest.mark.asyncio
async def test_devices_require_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/devices")).status_code == 401


# ---------------------------------------------------------------------------
# Notifications: preferences, quiet hours, deliveries
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_notification_quiet_hours_and_delivery_blocking(
    client: AsyncClient, owner: dict
) -> None:
    # Enable telegram channel + always-on quiet window (00:00-23:59 UTC).
    prefs = await client.put(
        "/api/v1/notifications/preferences",
        headers=owner["headers"],
        json={
            "channels": {"in_app": True, "telegram": True},
            "quiet_start": "00:00",
            "quiet_end": "23:59",
        },
    )
    assert prefs.status_code == 200, prefs.text
    created = await client.post(
        "/api/v1/notifications",
        headers=owner["headers"],
        json={
            "kind": "deadline",
            "title": "Phase 6 quiet test",
            "body": "should stay in-app during quiet hours",
            "domain": "productivity",
            "source_ref": "phase6-quiet-test",
        },
    )
    assert created.status_code == 201, created.text
    deliveries = (
        await client.get("/api/v1/notifications/deliveries", headers=owner["headers"])
    ).json()
    by_channel = {d["channel"]: d for d in deliveries}
    assert by_channel["in_app"]["status"] == "sent"
    assert by_channel["telegram"]["status"] == "skipped_quiet"

    # Clear quiet hours; worker must honestly block telegram (no token/link).
    await client.put(
        "/api/v1/notifications/preferences",
        headers=owner["headers"],
        json={"quiet_start": "", "quiet_end": ""},
    )
    # A fresh notification outside quiet hours queues telegram, then blocks.
    created2 = await client.post(
        "/api/v1/notifications",
        headers=owner["headers"],
        json={
            "kind": "deadline",
            "title": "Phase 6 delivery test",
            "body": "telegram blocked without token",
            "domain": "productivity",
            "source_ref": "phase6-delivery-test",
        },
    )
    assert created2.status_code == 201, created2.text
    run = await client.post(
        "/api/v1/notifications/deliveries/run", headers=owner["headers"]
    )
    assert run.status_code == 200, run.text
    assert run.json()["blocked"] >= 1
    deliveries = (
        await client.get("/api/v1/notifications/deliveries", headers=owner["headers"])
    ).json()
    telegram_rows = [d for d in deliveries if d["channel"] == "telegram"]
    assert telegram_rows and all(d["status"] in {"blocked", "skipped_quiet"} for d in telegram_rows)


# ---------------------------------------------------------------------------
# Telegram linking + webhook fail-closed (service level + endpoint)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_telegram_link_flow_and_unlinked_refusal(db, owner: dict) -> None:
    import uuid as _uuid

    from app.core.config import get_settings
    from app.modules.integrations import telegram_service

    user_id = _uuid.UUID(owner["user"]["id"])
    code, _expires = await telegram_service.mint_link_code(db, user_id=user_id)
    link = await telegram_service.redeem_link_code(
        db, code=code, telegram_user_id=424242, chat_id=424242, username="tester"
    )
    assert link.user_id == user_id and link.revoked_at is None
    # Codes are single-use.
    from app.core.errors import ValidationFailed

    with pytest.raises(ValidationFailed):
        await telegram_service.redeem_link_code(
            db, code=code, telegram_user_id=999999, chat_id=999999, username="x"
        )
    await db.rollback()

    code2, _ = await telegram_service.mint_link_code(db, user_id=user_id)
    await telegram_service.redeem_link_code(
        db, code=code2, telegram_user_id=424242, chat_id=424242, username="tester"
    )
    await db.commit()
    settings = get_settings()
    # Linked /status works (send blocked honestly without a bot token).
    result = await telegram_service.handle_update(
        db,
        settings=settings,
        update={
            "message": {
                "text": "/status",
                "from": {"id": 424242, "username": "tester"},
                "chat": {"id": 424242},
            }
        },
    )
    assert result["linked"] is True
    # Unlinked stranger gets nothing.
    stranger = await telegram_service.handle_update(
        db,
        settings=settings,
        update={
            "message": {
                "text": "/tasks",
                "from": {"id": 777777},
                "chat": {"id": 777777},
            }
        },
    )
    assert stranger["linked"] is False

    await telegram_service.revoke_link(db, user_id=user_id)
    await db.commit()
    after = await telegram_service.handle_update(
        db,
        settings=settings,
        update={
            "message": {
                "text": "/status",
                "from": {"id": 424242},
                "chat": {"id": 424242},
            }
        },
    )
    assert after["linked"] is False


@pytest.mark.asyncio
async def test_telegram_normal_text_routes_to_ai_not_unknown_command(db, owner: dict) -> None:
    import uuid as _uuid

    from app.core.config import get_settings
    from app.modules.integrations import telegram_service

    user_id = _uuid.UUID(owner["user"]["id"])
    code, _expires = await telegram_service.mint_link_code(db, user_id=user_id)
    await telegram_service.redeem_link_code(
        db, code=code, telegram_user_id=555001, chat_id=555001, username="owner-tg"
    )
    await db.commit()

    result = await telegram_service.handle_update(
        db,
        settings=get_settings(),
        update={
            "message": {
                "text": "Hello NEXORA, what can you do for me?",
                "from": {"id": 555001, "username": "owner-tg"},
                "chat": {"id": 555001},
            }
        },
    )
    # Normal text must route through the AI conversation path, not the
    # "Unknown command" branch.
    assert result.get("ok") is True
    assert result.get("linked") is True
    assert "Unknown command" not in str(result)

    await telegram_service.revoke_link(db, user_id=user_id)
    await db.commit()


@pytest.mark.asyncio
async def test_telegram_duplicate_update_is_idempotent(db, owner: dict) -> None:
    import uuid as _uuid

    from app.core.config import get_settings
    from app.modules.integrations import telegram_service

    user_id = _uuid.UUID(owner["user"]["id"])
    code, _expires = await telegram_service.mint_link_code(db, user_id=user_id)
    await telegram_service.redeem_link_code(
        db, code=code, telegram_user_id=555002, chat_id=555002, username="idem-tg"
    )
    await db.commit()

    update = {
        "update_id": 987654321,
        "message": {
            "text": "Hello NEXORA, what can you do for me?",
            "from": {"id": 555002, "username": "idem-tg"},
            "chat": {"id": 555002},
        },
    }
    first = await telegram_service.handle_update(db, settings=get_settings(), update=update)
    second = await telegram_service.handle_update(db, settings=get_settings(), update=update)
    assert first.get("ignored") is None
    assert second.get("ignored") is True

    await telegram_service.revoke_link(db, user_id=user_id)
    await db.commit()


@pytest.mark.asyncio
async def test_telegram_duplicate_after_restart_is_ignored(db, owner: dict) -> None:
    """Durable ledger: a durably-processed update must be ignored by a new session."""
    import uuid as _uuid

    from app.core.config import get_settings
    from app.db.session import get_session_factory
    from app.modules.integrations import telegram_service

    user_id = _uuid.UUID(owner["user"]["id"])
    code, _expires = await telegram_service.mint_link_code(db, user_id=user_id)
    await telegram_service.redeem_link_code(
        db, code=code, telegram_user_id=556001, chat_id=556001, username="restart-tg"
    )
    await db.commit()

    update = {
        "update_id": 987654322,
        "message": {
            "text": "Hello NEXORA, what can you do for me?",
            "from": {"id": 556001, "username": "restart-tg"},
            "chat": {"id": 556001},
        },
    }
    first = await telegram_service.handle_update(db, settings=get_settings(), update=update)
    assert first.get("ignored") is None
    await db.commit()

    factory = get_session_factory()
    async with factory() as session:
        second = await telegram_service.handle_update(
            session, settings=get_settings(), update=update
        )
        assert second.get("ignored") is True

    await telegram_service.revoke_link(db, user_id=user_id)
    await db.commit()


@pytest.mark.asyncio
async def test_telegram_concurrent_duplicate_updates_handle_once(db, owner: dict) -> None:
    """Concurrent duplicates: the DB unique constraint lets exactly one process."""
    import uuid as _uuid

    from app.core.config import get_settings
    from app.db.session import get_session_factory
    from app.modules.integrations import telegram_service

    user_id = _uuid.UUID(owner["user"]["id"])
    code, _expires = await telegram_service.mint_link_code(db, user_id=user_id)
    await telegram_service.redeem_link_code(
        db, code=code, telegram_user_id=556002, chat_id=556002, username="conc-tg"
    )
    await db.commit()

    update = {
        "update_id": 987654323,
        "message": {
            "text": "Hello NEXORA, what can you do for me?",
            "from": {"id": 556002, "username": "conc-tg"},
            "chat": {"id": 556002},
        },
    }

    async def run_once(session) -> dict:
        return await telegram_service.handle_update(session, settings=get_settings(), update=update)

    factory = get_session_factory()
    async with factory() as session_a, factory() as session_b:
        results = await asyncio.gather(run_once(session_a), run_once(session_b))
    ignored_flags = [bool(result.get("ignored")) for result in results]
    assert sorted(ignored_flags) == [False, True]

    await telegram_service.revoke_link(db, user_id=user_id)
    await db.commit()


@pytest.mark.asyncio
async def test_telegram_duplicate_callback_update_is_idempotent(db, owner: dict) -> None:
    """Duplicate approval callbacks must not create duplicate intents."""
    import uuid as _uuid

    from app.core.config import get_settings
    from app.modules.integrations import telegram_service

    user_id = _uuid.UUID(owner["user"]["id"])
    code, _expires = await telegram_service.mint_link_code(db, user_id=user_id)
    await telegram_service.redeem_link_code(
        db, code=code, telegram_user_id=556003, chat_id=556003, username="cb-tg"
    )
    await db.commit()

    update = {
        "update_id": 987654324,
        "callback_query": {
            "id": "cbq-1",
            "from": {"id": 556003, "username": "cb-tg"},
            "chat_instance": "test",
            "data": "approve:abc123",
            "message": {"chat": {"id": 556003, "type": "private"}},
        },
    }
    first = await telegram_service.handle_update(db, settings=get_settings(), update=update)
    assert first.get("ignored") is None
    second = await telegram_service.handle_update(db, settings=get_settings(), update=update)
    assert second.get("ignored") is True

    await telegram_service.revoke_link(db, user_id=user_id)
    await db.commit()


@pytest.mark.asyncio
async def test_telegram_ledger_retention_prunes_only_expired(db, owner: dict) -> None:
    """Retention (Mission 3 debt): old ledger rows pruned, fresh rows kept."""
    from datetime import UTC, datetime, timedelta

    from app.modules.integrations import telegram_service
    from app.modules.integrations.models import TelegramProcessedUpdate

    now = datetime.now(UTC)
    old_id, fresh_id = 888000111, 888000222
    db.add_all(
        [
            TelegramProcessedUpdate(update_id=old_id, processed_at=now - timedelta(days=200)),
            TelegramProcessedUpdate(update_id=fresh_id, processed_at=now - timedelta(days=1)),
        ]
    )
    await db.commit()

    deleted = await telegram_service.prune_processed_updates(db, retention_days=90, now=now)
    assert deleted == 1
    await db.commit()

    from sqlalchemy import select

    remaining = set(
        (
            await db.scalars(
                select(TelegramProcessedUpdate.update_id).where(
                    TelegramProcessedUpdate.update_id.in_([old_id, fresh_id])
                )
            )
        ).all()
    )
    assert remaining == {fresh_id}

    # Idempotent: a second prune deletes nothing; disabled retention is a no-op.
    assert await telegram_service.prune_processed_updates(db, retention_days=90, now=now) == 0
    assert await telegram_service.prune_processed_updates(db, retention_days=0, now=now) == 0
    await db.commit()


@pytest.mark.asyncio
async def test_ai_latency_aggregates_from_ledger(db, owner: dict) -> None:
    """Provider-latency aggregates (Mission 3 debt): ledger → metrics helper."""
    from app.api.v1.system import _ai_latency_aggregates
    from app.modules.ai.models import LLMCall

    for latency in (100, 200, 900):
        db.add(
            LLMCall(
                provider="fake",
                model_id="nexora-fake-1",
                purpose="synthesize",
                latency_ms=latency,
                status="ok",
            )
        )
    await db.flush()
    stats = await _ai_latency_aggregates(db)
    assert stats["calls"] >= 3
    assert 300 <= stats["avg_ms"] <= 500
    assert stats["p95_ms"] >= 200
    await db.rollback()


@pytest.mark.asyncio
async def test_telegram_webhook_fails_closed_without_secret(
    client: AsyncClient, owner: dict
) -> None:
    resp = await client.post(
        "/api/v1/integrations/telegram/webhook",
        json={"message": {"text": "/status", "from": {"id": 1}, "chat": {"id": 1}}},
    )
    # Test env has no TELEGRAM_WEBHOOK_SECRET → 503 fail-closed, never 200-processed.
    assert resp.status_code in {401, 503}


# ---------------------------------------------------------------------------
# Voice (fake path honestly labelled) + system readiness/metrics
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_voice_fake_path_is_labelled(client: AsyncClient, owner: dict) -> None:
    status_resp = await client.get("/api/v1/voice/status", headers=owner["headers"])
    assert status_resp.status_code == 200, status_resp.text
    body = status_resp.json()
    assert body["browser_web_speech"] is True
    assert body["live_verified"] is False

    synth = await client.post(
        "/api/v1/voice/synthesize",
        headers=owner["headers"],
        json={"text": "hello from phase six test"},
    )
    assert synth.status_code == 200, synth.text
    assert synth.headers["x-voice-provider"] == "fake"
    assert synth.content[:4] == b"RIFF"  # silent WAV placeholder, labelled fake

    trans = await client.post(
        "/api/v1/voice/transcribe",
        headers=owner["headers"],
        files={"audio": ("clip.webm", b"\x00" * 128, "audio/webm")},
    )
    assert trans.status_code == 200, trans.text
    assert trans.json()["provider"] == "fake"
    assert trans.json()["live_verified"] is False


@pytest.mark.asyncio
async def test_readiness_and_metrics_gating(client: AsyncClient, owner: dict) -> None:
    ready = await client.get("/api/v1/system/readiness")
    assert ready.status_code == 200, ready.text
    body = ready.json()
    assert body["ready"] is True
    assert body["free_only"] is True
    assert body["dependencies"]["migrations"]["status"] == "ok"

    # The shared test client carries the owner session cookie after bootstrap,
    # so this exercises the authenticated+disabled path honestly (501).
    metrics = await client.get("/api/v1/system/metrics", headers=owner["headers"])
    # ENABLE_METRICS is off in test env → honest 501, not fabricated numbers.
    assert metrics.status_code == 501
    assert "disabled" in metrics.text


@pytest.mark.asyncio
async def test_benchmark_without_key_is_not_verified(
    client: AsyncClient, owner: dict
) -> None:
    models = (await client.get("/api/v1/ai/models", headers=owner["headers"])).json()
    groq_models = [m for m in models if m["provider_name"] == "groq"]
    if groq_models:
        target = groq_models[0]
    else:
        created = await client.post(
            "/api/v1/ai/models",
            headers=owner["headers"],
            json={
                "provider_name": "groq",
                "model_id": "bench-target-model",
                "display_name": "Benchmark Target",
                "billing": "free_tier",
                "is_enabled": True,
            },
        )
        assert created.status_code == 201, created.text
        target = created.json()
    resp = await client.post(
        f"/api/v1/ai/models/{target['id']}/benchmark", headers=owner["headers"]
    )
    assert resp.status_code == 409, resp.text
    assert resp.json()["error"]["code"] == "NOT_VERIFIED"


def _unused() -> None:
    _ = timedelta(days=1)  # keep import referenced for future cases


# ---------------------------------------------------------------------------
# Mission 16.2: Telegram conversation memory (persistent, per chat)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_telegram_conversation_history_persists_and_is_per_chat(
    db, owner: dict, monkeypatch
) -> None:
    """One persistent conversation per Telegram chat; history reaches the AI.

    Reproduces the reported bug ("My name is Hredoy" forgotten) at the
    mechanism level: the second orchestrator call must receive the first
    exchange as history, and a second Telegram user must not share it.
    """
    import uuid as _uuid

    from app.ai.orchestrator import Orchestrator
    from app.core.config import get_settings
    from app.modules.ai import conversations as conversation_service
    from app.modules.ai.models import Conversation, Message
    from app.modules.integrations import telegram_service
    from sqlalchemy import func, select

    user_id = _uuid.UUID(owner["user"]["id"])
    for telegram_id in (550001, 550002):
        code, _ = await telegram_service.mint_link_code(db, user_id=user_id)
        await telegram_service.redeem_link_code(
            db,
            code=code,
            telegram_user_id=telegram_id,
            chat_id=telegram_id,
            username=f"tg{telegram_id}",
        )
    await db.commit()

    captured: dict[int, list[list[dict]]] = {550001: [], 550002: []}
    current = {"chat": 550001}

    async def fake_stream(self, *, run, conversation, user_message, history, cancel=None):
        captured[current["chat"]].append(list(history))
        await conversation_service.append_message(
            self.db,
            conversation_id=conversation.id,
            role="assistant",
            content=f"ack:{user_message[:30]}",
        )
        yield {"event": "token", "data": {"text": "ack"}}

    monkeypatch.setattr(Orchestrator, "stream", fake_stream)

    def update(text: str) -> dict:
        chat = current["chat"]
        return {
            "message": {
                "text": text,
                "from": {"id": chat, "username": f"tg{chat}"},
                "chat": {"id": chat},
            }
        }

    settings = get_settings()
    await telegram_service.handle_update(db, settings=settings, update=update("My name is Hredoy."))
    await db.commit()
    await telegram_service.handle_update(db, settings=settings, update=update("What is my name?"))
    await db.commit()

    assert captured[550001][0] == []
    second_history = " ".join(m["content"] for m in captured[550001][1])
    assert "My name is Hredoy." in second_history
    assert any(m["role"] == "assistant" for m in captured[550001][1])

    # Exactly one conversation per Telegram chat, holding both exchanges.
    conversations = list(
        (
            await db.scalars(
                select(Conversation).where(
                    Conversation.user_id == user_id,
                    Conversation.title == "Telegram chat 550001",
                )
            )
        ).all()
    )
    assert len(conversations) == 1
    message_count = await db.scalar(
        select(func.count())
        .select_from(Message)
        .where(Message.conversation_id == conversations[0].id)
    )
    assert message_count == 4  # user+assistant x 2

    # A different Telegram chat does not share history.
    current["chat"] = 550002
    await telegram_service.handle_update(
        db, settings=settings, update=update("Hello from the other chat")
    )
    await db.commit()
    assert captured[550002][0] == []
    other = await db.scalar(
        select(Conversation).where(
            Conversation.user_id == user_id, Conversation.title == "Telegram chat 550002"
        )
    )
    assert other is not None and other.id != conversations[0].id
