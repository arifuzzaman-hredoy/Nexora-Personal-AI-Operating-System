"""Deterministic PC fast-path detection (pre-LLM, Bangla/Banglish/English)."""

from __future__ import annotations

import pytest
from app.ai.fastpath import detect_fast_path, has_pc_action_intent


@pytest.mark.parametrize(
    ("message", "tool", "args"),
    [
        ("open WhatsApp", "computer.open_app", {"name": "whatsapp"}),
        ("WhatsApp open koro", "computer.open_app", {"name": "whatsapp"}),
        ("open chrome", "computer.open_app", {"name": "chrome"}),
        ("calculator kholo", "computer.open_app", {"name": "calculator"}),
        ("Facebook open koro", "computer.open_url", {"url": "https://facebook.com"}),
        ("ok now open my Facebook", "computer.open_url", {"url": "https://facebook.com"}),
        ("open facebook", "computer.open_url", {"url": "https://facebook.com"}),
        ("youtube open koro", "computer.open_url", {"url": "https://www.youtube.com"}),
        (
            "YouTube open kore Arijit Singh er gan search koro",
            "computer.youtube_search",
            {"query": "Arijit Singh er gan"},
        ),
        (
            "youtube e lofi beats chalao",
            "computer.youtube_search",
            {"query": "lofi beats"},
        ),
        (
            "open github.com",
            "computer.open_url",
            {"url": "https://github.com"},
        ),
    ],
)
def test_fastpath_direct_tools(message: str, tool: str, args: dict) -> None:
    action = detect_fast_path(message)
    assert action is not None, message
    assert action.kind == "tool"
    assert action.tool == tool
    assert action.args == args


@pytest.mark.parametrize(
    "message",
    [
        "WhatsApp open kore Rahul ke hello dao",
        "whatsapp e Ammu ke ami bhalo achi likhe dao",
        "send Happy birthday to Priya on WhatsApp",
    ],
)
def test_fastpath_whatsapp_message_is_proposal(message: str) -> None:
    action = detect_fast_path(message)
    assert action is not None, message
    assert action.kind == "proposal"
    assert action.tool == "computer.whatsapp_message"
    assert action.args["contact"]
    assert action.args["message"]


def test_fastpath_ignores_general_chat() -> None:
    assert detect_fast_path("What is the capital of Bangladesh?") is None
    assert detect_fast_path("Explain quantum computing simply") is None
    assert detect_fast_path("Write a poem about the moon") is None
    assert detect_fast_path("") is None
    # Informational mentions of apps/sites are NOT commands.
    assert detect_fast_path("tell me something about YouTube") is None
    assert detect_fast_path("what is WhatsApp") is None
    assert detect_fast_path("Tell me about Facebook please") is None
    assert detect_fast_path("what's app development") is None
    assert detect_fast_path("how to open chrome") is None
    assert detect_fast_path("কিভাবে ইউটিউব খোলো") is None
    # Negated commands must never dispatch.
    assert detect_fast_path("not open my YouTube") is None
    assert detect_fast_path("don't open Chrome") is None
    assert detect_fast_path("please do not open WhatsApp") is None
    assert detect_fast_path("ফেসবুক খোলো না") is None
    assert detect_fast_path("whatsapp kholona") is None


@pytest.mark.parametrize(
    ("message", "tool", "args"),
    [
        ("open my what's app", "computer.open_app", {"name": "whatsapp"}),
        ("what's app open koro", "computer.open_app", {"name": "whatsapp"}),
        ("whats app open koro", "computer.open_app", {"name": "whatsapp"}),
        ("whats app", "computer.open_app", {"name": "whatsapp"}),
        ("you tube", "computer.open_url", {"url": "https://www.youtube.com"}),
        ("open you tube", "computer.open_url", {"url": "https://www.youtube.com"}),
        ("face book", "computer.open_url", {"url": "https://facebook.com"}),
        ("open face book", "computer.open_url", {"url": "https://facebook.com"}),
        ("হোয়াটসঅ্যাপ", "computer.open_app", {"name": "whatsapp"}),
        ("হোয়াটসঅ্যাপ খোলো", "computer.open_app", {"name": "whatsapp"}),
        ("ইউটিউব", "computer.open_url", {"url": "https://www.youtube.com"}),
        ("ফেসবুক", "computer.open_url", {"url": "https://facebook.com"}),
        ("ওপেন করো ফেসবুক", "computer.open_url", {"url": "https://facebook.com"}),
    ],
)
def test_fastpath_alias_variants_dispatch(message: str, tool: str, args: dict) -> None:
    action = detect_fast_path(message)
    assert action is not None, message
    assert action.kind == "tool"
    assert action.tool == tool
    assert action.args == args


def test_fastpath_bangla_whatsapp_message() -> None:
    action = detect_fast_path("হোয়াটসঅ্যাপে রহিমকে হ্যালো পাঠাও")
    assert action is not None
    assert action.kind == "proposal"
    assert action.tool == "computer.whatsapp_message"
    assert action.args["message"] == "হ্যালো"


@pytest.mark.parametrize(
    "message",
    [
        "open zoom",
        "can you open my spotify",
        "youtube e gan chalao",
        "হোয়াটসঅ্যাপে মেসেজ দাও",
        "https://example.com/dashboard",
    ],
)
def test_has_pc_action_intent_detects_pc_actions(message: str) -> None:
    assert has_pc_action_intent(message) is True, message


@pytest.mark.parametrize(
    "message",
    [
        "what is the capital of France?",
        "tell me about WhatsApp",
        "explain how YouTube recommendations work",
        "what's app development",
        "how to open chrome",
        "kemon acho?",
    ],
)
def test_has_pc_action_intent_ignores_questions(message: str) -> None:
    assert has_pc_action_intent(message) is False, message
