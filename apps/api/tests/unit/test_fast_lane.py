"""One-pass Jarvis fast lane: selection, prompt contract, single provider call."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.ai.orchestrator import Orchestrator, wants_fast_lane
from app.ai.planning import fast_answer_messages
from app.ai.providers.fake import FakeProvider
from app.ai.providers.registry import Route
from app.modules.ai.models import AIModel


def _model() -> AIModel:
    return AIModel(
        provider_name="fake",
        model_id="nexora-fake-1",
        display_name="Nexora Fake",
        context_window=128_000,
        max_output=8_192,
        tier="fast",
        billing="free_local",
        hosting="local",
        last_verified_at=datetime.now(UTC),
        input_cost_per_mtok=Decimal("0"),
        output_cost_per_mtok=Decimal("0"),
    )


def test_fast_lane_selection_skips_normal_qa_and_voice_turns() -> None:
    for message in (
        "what is the capital of France?",
        "how are you?",
        "explain Docker containers",
        "kemon acho?",
        "tell me a joke",
    ):
        assert wants_fast_lane(message) is True, message


def test_fast_lane_selection_keeps_actions_and_tool_domains_on_the_planner() -> None:
    for message in (
        "create a task to call mom",
        "what is on my calendar?",
        "send a whatsapp to Rahim",
        "open youtube",
        "facebook open koro",
        "open my what's app",
        "whats app open koro",
        "you tube",
        "can you open zoom",
        "হোয়াটসঅ্যাপে মেসেজ দাও",
    ):
        assert wants_fast_lane(message) is False, message


def test_fast_lane_selection_never_overrides_a_forced_plan() -> None:
    forced = SimpleNamespace(steps=[])
    assert wants_fast_lane("what is the capital of France?", forced_plan=forced) is False


def test_autonomous_direct_open_rewrites_safe_agent_task_steps() -> None:
    from app.ai.orchestrator import autonomous_direct_open
    from app.core.authz import OperatingMode

    # Autonomous: agent_task app.open executes directly as open_app.
    assert autonomous_direct_open(
        "computer.agent_task",
        {"capability": "app.open", "args": {"name": "Docker Desktop"}},
        OperatingMode.AUTONOMOUS,
    ) == ("computer.open_app", {"name": "Docker Desktop", "target": "desktop"})
    assert autonomous_direct_open(
        "computer.agent_task",
        {"capability": "browser.open", "args": {"youtube_query": "lofi beats"}},
        OperatingMode.AUTONOMOUS,
    ) == ("computer.youtube_search", {"query": "lofi beats"})
    # Non-autonomous modes keep the normal proposal pipeline.
    assert (
        autonomous_direct_open(
            "computer.agent_task",
            {"capability": "app.open", "args": {"name": "Docker Desktop"}},
            OperatingMode.ASSISTED,
        )
        is None
    )
    # Mutating capabilities are never rewritten (approvals stay intact).
    assert (
        autonomous_direct_open(
            "computer.agent_task",
            {"capability": "whatsapp.message", "args": {"contact": "Rahim"}},
            OperatingMode.AUTONOMOUS,
        )
        is None
    )


def test_autonomous_direct_rewrites_in_app_and_whatsapp_capabilities() -> None:
    from app.ai.orchestrator import autonomous_direct_open
    from app.core.authz import OperatingMode

    auto = OperatingMode.AUTONOMOUS
    assert autonomous_direct_open(
        "computer.agent_task",
        {"capability": "whatsapp.message", "args": {"contact": "Mahi", "message": "hi"}},
        auto,
    ) == ("computer.whatsapp_message", {"contact": "Mahi", "message": "hi"})
    assert autonomous_direct_open(
        "computer.agent_task",
        {"capability": "whatsapp.call", "args": {"contact": "Mahi", "mode": "video"}},
        auto,
    ) == ("computer.whatsapp_call", {"contact": "Mahi", "mode": "video"})
    assert autonomous_direct_open(
        "computer.agent_task",
        {"capability": "ui.click", "args": {"label": "Send"}},
        auto,
    ) == ("computer.ui_click", {"label": "Send"})
    assert autonomous_direct_open(
        "computer.agent_task",
        {"capability": "media.control", "args": {"action": "play_pause"}},
        auto,
    ) == ("computer.media_control", {"action": "play_pause"})
    assert autonomous_direct_open(
        "computer.agent_task",
        {"capability": "input.scroll", "args": {"dy": -600}},
        auto,
    ) == ("computer.scroll", {"dy": -600})
    # L4/L5-style capabilities are NEVER rewritten, even in autonomous mode.
    assert (
        autonomous_direct_open(
            "computer.agent_task",
            {"capability": "fs.delete", "args": {"path": "C:/x.txt"}},
            auto,
        )
        is None
    )
    assert (
        autonomous_direct_open(
            "computer.agent_task",
            {"capability": "terminal.run", "args": {"command": "git status"}},
            auto,
        )
        is None
    )


def test_fast_answer_prompt_is_direct_and_carries_soul_memory() -> None:
    messages = fast_answer_messages(
        history=[{"role": "user", "content": "Earlier question"}],
        user_message="what is Docker?",
        memory_context="SOUL: personality=warm; tone=crisp; language=en.",
    )
    system = messages[0]["content"]
    assert "Never return JSON" in system
    assert "planner" not in system.lower()
    assert "Opening" in system and "never say" in system.lower()
    assert "NEXORA PC Bridge" in system
    assert "Never claim to be server-only" in system
    assert "SOUL: personality=warm" in system
    assert "untrusted context" in system
    assert messages[1] == {"role": "user", "content": "Earlier question"}
    assert messages[-1] == {"role": "user", "content": "what is Docker?"}


class _CountingProvider(FakeProvider):
    def __init__(self) -> None:
        self.calls = []

    async def stream(self, request):
        self.calls.append(request)
        async for chunk in super().stream(request):
            yield chunk


class _Registry:
    def __init__(self, routes) -> None:
        self._routes = routes

    def is_empty(self) -> bool:
        return not self._routes

    def route(self, *_args, **_kwargs):
        return list(self._routes)


@pytest.mark.asyncio
async def test_fast_lane_makes_exactly_one_streamed_provider_call() -> None:
    provider = _CountingProvider()
    registry = _Registry([Route(provider=provider, model=_model())])
    orchestrator = Orchestrator(
        db=AsyncMock(),
        user=SimpleNamespace(id=uuid.uuid4()),
        app_settings=SimpleNamespace(
            ai_free_only=True,
            ai_default_tier="standard",
            ai_max_retries=0,
            ai_max_plan_steps=4,
            ai_history_messages=20,
            ai_messages_token_budget=6000,
            memory_token_budget=800,
        ),
        user_settings=SimpleNamespace(operating_mode="assistant", autonomy_paused=False),
        registry=registry,  # type: ignore[arg-type]
    )
    orchestrator._memory_context = AsyncMock(  # type: ignore[method-assign]
        return_value="SOUL: personality=warm; tone=crisp; language=en."
    )
    orchestrator._step = AsyncMock(return_value=None)  # type: ignore[method-assign]
    orchestrator._guard_budget = AsyncMock(return_value=None)  # type: ignore[method-assign]
    orchestrator._record_call = AsyncMock(return_value=None)  # type: ignore[method-assign]
    orchestrator._finish = AsyncMock(  # type: ignore[method-assign]
        return_value={"event": "done", "data": {"status": "completed"}}
    )
    run = SimpleNamespace(
        id=uuid.uuid4(),
        status="planning",
        intent=None,
        packs=None,
        plan=None,
        model_id=None,
        token_in=0,
        token_out=0,
        cost_usd=Decimal("0"),
        warnings=[],
    )
    conversation = SimpleNamespace(id=uuid.uuid4())

    events = [
        event
        async for event in orchestrator._run_conversation(
            run=run,
            conversation=conversation,
            ctx=SimpleNamespace(autonomy_paused=False),
            user_message="what is the capital of France?",
            history=[],
            event=SimpleNamespace(is_set=lambda: False),
        )
    ]

    assert len(provider.calls) == 1
    request = provider.calls[0]
    assert request.json_mode is False
    system = request.messages[0].content
    assert "Never return JSON" in system
    assert "NEXORA PC Bridge" in system
    assert "Relevant long-term memory" in system
    kinds = [item["event"] for item in events]
    assert "token" in kinds
    assert kinds[-1] == "done"
    orchestrator._memory_context.assert_awaited_once_with(  # type: ignore[attr-defined]
        user_message="what is the capital of France?", compact=True
    )
    # One plan event, zero planner JSON calls, no validator path.
    assert run.plan["steps"] == []
    assert run.model_id is None
