"""Unit tests for Phase 3 core logic: hashing, planning, intent, pricing, fake."""

from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest
from app.ai.hashing import canonical_json, tool_args_hash
from app.ai.intent import resolve
from app.ai.planning import Plan, PlanRejected, parse_plan, validate_plan
from app.ai.pricing import calculate_cost, zero_if_unknown
from app.ai.providers.base import ChatMessage, CompletionRequest, Usage
from app.ai.providers.fake import FakeProvider
from app.ai.tools.registry import ToolRegistry
from app.core.authz import OperatingMode
from app.modules.ai.models import AIModel

# ---------------------------------------------------------------------------
# Canonical hashing
# ---------------------------------------------------------------------------


def test_canonical_json_is_key_order_independent() -> None:
    assert canonical_json({"b": 1, "a": 2}) == canonical_json({"a": 2, "b": 1})


def test_args_hash_is_stable_and_order_independent() -> None:
    first = tool_args_hash("settings.update_preferences", {"theme": "dark", "units": "metric"})
    second = tool_args_hash("settings.update_preferences", {"units": "metric", "theme": "dark"})
    assert first == second
    assert len(first) == 64


def test_args_hash_changes_with_tool_or_value() -> None:
    base = tool_args_hash("conversation.rename", {"title": "One"})
    assert base != tool_args_hash("conversation.rename", {"title": "Two"})
    assert base != tool_args_hash("settings.get", {"title": "One"})


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------


def _registry() -> ToolRegistry:
    return ToolRegistry()


def test_parse_plan_extracts_json_from_fence() -> None:
    plan = parse_plan('```json\n{"intent": "chat", "steps": []}\n```')
    assert plan.intent == "chat"
    assert plan.steps == []


def test_parse_plan_extracts_json_from_prose_wrapped_fence() -> None:
    # Gemini/free-tier style: prose before a fenced JSON block.
    text = (
        "Here is the plan you asked for:\n"
        '```json\n{"intent": "open_docker", "steps": '
        '[{"id": "s1", "tool": "computer.open_app", '
        '"args": {"name": "Docker Desktop", "target": "desktop"}}]}\n'
        "```\nLet me know if you need anything else."
    )
    plan = parse_plan(text)
    assert plan.intent == "open_docker"
    assert plan.steps[0].tool == "computer.open_app"
    assert plan.steps[0].args["name"] == "Docker Desktop"


def test_parse_plan_strips_think_blocks_and_prose() -> None:
    # Reasoning-model output: <think> block + prose around the JSON object.
    text = (
        "<think>Let me plan: the user wants Docker open. "
        'Maybe {"fake": true} in thinking.</think>\n'
        "Here is the plan:\n"
        '{"intent": "open_docker", "steps": '
        '[{"id": "s1", "tool": "computer.open_app", '
        '"args": {"name": "Docker Desktop"}}]}'
    )
    plan = parse_plan(text)
    assert plan.intent == "open_docker"
    assert plan.steps[0].tool == "computer.open_app"


def test_parse_plan_strips_unclosed_think_and_thinking_tags() -> None:
    plan = parse_plan(
        '<thinking>still thinking about steps...</thinking>'
        '{"intent": "chat", "steps": []}'
    )
    assert plan.intent == "chat"
    # Unclosed think tail before the JSON: opening tag … JSON must survive
    # only when the JSON follows the (unclosed) block end — here the whole
    # tail is dropped, so an unclosed block with no JSON still rejects.
    with pytest.raises(PlanRejected):
        parse_plan("<think>never closed and no json at all")


def test_format_active_window_context_sanitizes() -> None:
    from app.ai.orchestrator import format_active_window_context

    block = format_active_window_context(
        {"title": "Mahi Bhaiya - WhatsApp", "process": "WhatsApp", "hwnd": 1234, "pid": 77}
    )
    assert block is not None
    assert "process=WhatsApp" in block
    assert "Mahi Bhaiya - WhatsApp" in block
    assert "hwnd=1234" in block
    # Malformed / empty payloads yield no context (never prompt injection).
    assert format_active_window_context(None) is None
    assert format_active_window_context("not a dict") is None
    assert format_active_window_context({}) is None
    assert format_active_window_context({"title": 0, "process": None}) is None


def test_parse_plan_rejects_non_json() -> None:
    with pytest.raises(PlanRejected) as excinfo:
        parse_plan("I will just answer directly")
    assert excinfo.value.code == "PLAN_INVALID"


def test_validate_plan_orders_dependencies() -> None:
    plan = Plan.model_validate(
        {
            "intent": "demo",
            "steps": [
                {"id": "b", "tool": "settings.get", "depends_on": ["a"]},
                {"id": "a", "tool": "system.health"},
            ],
        }
    )
    ordered = validate_plan(plan, _registry(), max_steps=8)
    assert [step.id for step in ordered.steps] == ["a", "b"]


def test_validate_plan_rejects_unknown_tool() -> None:
    plan = Plan.model_validate(
        {"intent": "x", "steps": [{"id": "s1", "tool": "filesystem.delete_everything"}]}
    )
    with pytest.raises(PlanRejected) as excinfo:
        validate_plan(plan, _registry(), max_steps=8)
    assert excinfo.value.code == "PLAN_UNKNOWN_TOOL"


def test_validate_plan_rejects_invalid_arguments() -> None:
    plan = Plan.model_validate(
        {
            "intent": "x",
            "steps": [
                {
                    "id": "s1",
                    "tool": "settings.update_preferences",
                    "args": {"theme": "neon"},
                }
            ],
        }
    )
    with pytest.raises(PlanRejected) as excinfo:
        validate_plan(plan, _registry(), max_steps=8)
    assert excinfo.value.code == "PLAN_ARGUMENTS_INVALID"


def test_validate_plan_rejects_cycles() -> None:
    plan = Plan.model_validate(
        {
            "intent": "x",
            "steps": [
                {"id": "a", "tool": "settings.get", "depends_on": ["b"]},
                {"id": "b", "tool": "settings.get", "depends_on": ["a"]},
            ],
        }
    )
    with pytest.raises(PlanRejected) as excinfo:
        validate_plan(plan, _registry(), max_steps=8)
    assert excinfo.value.code == "PLAN_CYCLE"


def test_validate_plan_enforces_step_limit() -> None:
    steps = [{"id": f"s{i}", "tool": "settings.get"} for i in range(4)]
    plan = Plan.model_validate({"intent": "x", "steps": steps})
    with pytest.raises(PlanRejected) as excinfo:
        validate_plan(plan, _registry(), max_steps=2)
    assert excinfo.value.code == "PLAN_TOO_LARGE"


# ---------------------------------------------------------------------------
# Intent
# ---------------------------------------------------------------------------


def test_intent_direct_health_command() -> None:
    decision = resolve("/health", mode=OperatingMode.MANUAL)
    assert decision.direct_tool == "system.health"
    assert decision.command == "/health"


def test_intent_plain_message_is_chat() -> None:
    decision = resolve("what should I focus on today?", mode=OperatingMode.ASSISTED)
    assert decision.direct_tool is None
    assert decision.intent == "chat"


# ---------------------------------------------------------------------------
# Pricing
# ---------------------------------------------------------------------------


def _model(prompt_price: Decimal | None, output_price: Decimal | None) -> AIModel:
    return AIModel(
        provider_name="fake",
        model_id="m",
        display_name="m",
        context_window=1000,
        max_output=100,
        input_cost_per_mtok=prompt_price,
        output_cost_per_mtok=output_price,
    )


def test_cost_is_computed_per_million_tokens() -> None:
    model = _model(Decimal("1.0"), Decimal("2.0"))
    cost = calculate_cost(model, Usage(prompt_tokens=1_000_000, completion_tokens=1_000_000))
    assert cost == Decimal("3.000000")


def test_unpriced_model_returns_none() -> None:
    model = _model(None, Decimal("2.0"))
    assert calculate_cost(model, Usage(prompt_tokens=10, completion_tokens=10)) is None
    assert zero_if_unknown(None) == Decimal("0")


# ---------------------------------------------------------------------------
# Fake provider
# ---------------------------------------------------------------------------


def _request(text: str, *, json_mode: bool) -> CompletionRequest:
    return CompletionRequest(
        model="nexora-fake-1",
        messages=(ChatMessage(role="user", content=text),),
        json_mode=json_mode,
    )


def test_fake_planner_maps_health_to_tool() -> None:
    provider = FakeProvider()
    result = asyncio.run(provider.complete(_request("check the system health", json_mode=True)))
    plan = parse_plan(result.text)
    assert plan.steps[0].tool == "system.health"
    assert result.usage.prompt_tokens > 0


def test_fake_planner_uses_explicit_directive() -> None:
    provider = FakeProvider()
    result = asyncio.run(
        provider.complete(_request('[[tool:settings.get {"ignored": true}]]', json_mode=True))
    )
    plan = parse_plan(result.text)
    assert plan.steps[0].tool == "settings.get"


def test_fake_streams_chunks_and_usage() -> None:
    provider = FakeProvider()

    async def collect() -> tuple[str, Usage | None]:
        parts: list[str] = []
        usage: Usage | None = None
        async for chunk in provider.stream(_request("hello there", json_mode=False)):
            parts.append(chunk.text)
            if chunk.usage is not None:
                usage = chunk.usage
        return "".join(parts), usage

    text, usage = asyncio.run(collect())
    assert "deterministic offline provider" in text
    assert usage is not None and usage.total_tokens > 0
