"""Deterministic PC fast-path detection (pre-LLM, Bangla/Banglish/English)."""

from __future__ import annotations

import pytest
from app.ai.fastpath import detect_fast_path, has_pc_action_intent


@pytest.mark.parametrize(
    ("message", "tool", "args"),
    [
        ("open WhatsApp", "computer.open_app", {"name": "whatsapp", "target": "desktop"}),
        ("WhatsApp open koro", "computer.open_app", {"name": "whatsapp", "target": "desktop"}),
        ("open chrome", "computer.open_app", {"name": "chrome", "target": "desktop"}),
        ("calculator kholo", "computer.open_app", {"name": "calculator", "target": "desktop"}),
        # Desktop-first: bare app names launch the installed app; the web
        # version is only the agent-side fallback when none is installed.
        ("Facebook open koro", "computer.open_app", {"name": "facebook", "target": "desktop"}),
        ("ok now open my Facebook", "computer.open_app", {"name": "facebook", "target": "desktop"}),
        ("open facebook", "computer.open_app", {"name": "facebook", "target": "desktop"}),
        ("youtube open koro", "computer.open_app", {"name": "youtube", "target": "desktop"}),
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
        ("open my what's app", "computer.open_app", {"name": "whatsapp", "target": "desktop"}),
        ("what's app open koro", "computer.open_app", {"name": "whatsapp", "target": "desktop"}),
        ("whats app open koro", "computer.open_app", {"name": "whatsapp", "target": "desktop"}),
        ("whats app", "computer.open_app", {"name": "whatsapp", "target": "desktop"}),
        ("you tube", "computer.open_app", {"name": "youtube", "target": "desktop"}),
        ("open you tube", "computer.open_app", {"name": "youtube", "target": "desktop"}),
        ("face book", "computer.open_app", {"name": "facebook", "target": "desktop"}),
        ("open face book", "computer.open_app", {"name": "facebook", "target": "desktop"}),
        ("হোয়াটসঅ্যাপ", "computer.open_app", {"name": "whatsapp", "target": "desktop"}),
        ("হোয়াটসঅ্যাপ খোলো", "computer.open_app", {"name": "whatsapp", "target": "desktop"}),
        ("ইউটিউব", "computer.open_app", {"name": "youtube", "target": "desktop"}),
        ("ফেসবুক", "computer.open_app", {"name": "facebook", "target": "desktop"}),
        ("ওপেন করো ফেসবুক", "computer.open_app", {"name": "facebook", "target": "desktop"}),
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
        # Natural/freeform Bangla+Banglish PC requests (planner lane, never
        # the tool-less fast lane) — no rigid phrasing required.
        "আমার ফাইলগুলো দেখার অ্যাপটা চালু করো",
        "একটু টেলিগ্রাম ডেস্কটপ খুলে দাও",
        "file manager oprn koro",
    ],
)
def test_has_pc_action_intent_detects_pc_actions(message: str) -> None:
    assert has_pc_action_intent(message) is True, message


@pytest.mark.parametrize(
    ("message", "tool", "args"),
    [
        # Explicit web/browser intent skips the desktop app entirely.
        ("WhatsApp web open koro", "computer.open_url", {"url": "https://web.whatsapp.com"}),
        (
            "Facebook web-e open koro",
            "computer.open_url",
            {"url": "https://facebook.com"},
        ),
        (
            "open youtube in chrome",
            "computer.open_url",
            {"url": "https://www.youtube.com"},
        ),
        (
            "ইউটিউব ব্রাউজারে খোলো",
            "computer.open_url",
            {"url": "https://www.youtube.com"},
        ),
        # Common typos and flexible word order still dispatch (desktop-first).
        ("file manager oprn", "computer.open_app", {"name": "explorer", "target": "desktop"}),
        ("oprn telegram", "computer.open_app", {"name": "telegram", "target": "desktop"}),
        ("this pc khulo", "computer.open_app", {"name": "explorer", "target": "desktop"}),
        # Natural Bangla desktop requests.
        (
            "টেলিগ্রাম ডেস্কটপ খুলে দাও",
            "computer.open_app",
            {"name": "telegram", "target": "desktop"},
        ),
        (
            "একটু ডিসকর্ড খুলে দাও",
            "computer.open_app",
            {"name": "discord", "target": "desktop"},
        ),
        (
            "ফাইল ম্যানেজার চালু করো",
            "computer.open_app",
            {"name": "explorer", "target": "desktop"},
        ),
    ],
)
def test_fastpath_web_override_typos_and_natural_bangla(
    message: str, tool: str, args: dict
) -> None:
    action = detect_fast_path(message)
    assert action is not None, message
    assert action.tool == tool
    assert action.args == args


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


@pytest.mark.parametrize(
    ("message", "tool", "args"),
    [
        # Arbitrary installed software: no hardcoded alias needed.
        (
            "Open Docker Desktop",
            "computer.open_app",
            {"name": "docker desktop", "target": "desktop"},
        ),
        ("Cursor kholo", "computer.open_app", {"name": "cursor", "target": "desktop"}),
        ("VLC chalu koro", "computer.open_app", {"name": "vlc", "target": "desktop"}),
        (
            "open figma in chrome",
            "computer.open_url",
            {"url": "https://www.figma.com"},
        ),
    ],
)
def test_fastpath_dynamic_any_app(message: str, tool: str, args: dict) -> None:
    action = detect_fast_path(message)
    assert action is not None, message
    assert action.tool == tool
    assert action.args == args


def test_fastpath_generic_extraction_rejects_prose() -> None:
    # Questions/negations are already guarded upstream; pure prose with an
    # "open" verb still must not dispatch as an app launch.
    assert detect_fast_path("what is Docker Desktop") is None
    assert detect_fast_path("open the pod bay doors") is None
    assert detect_fast_path("open something and read it") is None


@pytest.mark.parametrize(
    ("message", "contact", "text"),
    [
        # The reported compound command + STT variants (masses/msg/sms).
        ("Open my WhatsApp and give hi message mahi Bhaiya", "mahi Bhaiya", "hi"),
        ("open whatsapp and send hello msg mahi bhaiya", "mahi bhaiya", "hello"),
        ("whatsapp dao salam sms rahim", "rahim", "salam"),
        ("give hello masses to mahi on whatsapp", "mahi", "hello"),
    ],
)
def test_fastpath_compound_whatsapp_message_beats_open(
    message: str, contact: str, text: str
) -> None:
    action = detect_fast_path(message)
    assert action is not None, message
    assert action.tool == "computer.whatsapp_message"
    assert action.kind == "proposal"
    assert action.args["contact"].lower() == contact.lower()
    assert action.args["message"] == text


@pytest.mark.parametrize(
    ("message", "contact", "mode"),
    [
        ("call mahi Bhaiya on whatsapp", "mahi Bhaiya", "voice"),
        ("whatsapp call mahi", "mahi", "voice"),
        ("whatsapp e mahi ke call koro", "mahi", "voice"),
        ("whatsapp video call mahi bhaiya", "mahi bhaiya", "video"),
        ("video call rahim on whatsapp", "rahim", "video"),
    ],
)
def test_fastpath_whatsapp_call_beats_open(message: str, contact: str, mode: str) -> None:
    action = detect_fast_path(message)
    assert action is not None, message
    assert action.tool == "computer.whatsapp_call"
    assert action.kind == "proposal"
    assert action.args["contact"].lower() == contact.lower()
    assert action.args["mode"] == mode


@pytest.mark.parametrize(
    ("message", "tool", "args", "kind"),
    [
        ("pause", "computer.media_control", {"action": "play_pause"}, "tool"),
        ("pause the video", "computer.media_control", {"action": "play_pause"}, "tool"),
        ("next song", "computer.media_control", {"action": "next"}, "tool"),
        ("previous song", "computer.media_control", {"action": "previous"}, "tool"),
        ("volume up", "computer.media_control", {"action": "volume_up"}, "tool"),
        ("volume down", "computer.media_control", {"action": "volume_down"}, "tool"),
        ("mute", "computer.media_control", {"action": "mute"}, "tool"),
        ("scroll down", "computer.scroll", {"dy": -600}, "tool"),
        ("scroll up", "computer.scroll", {"dy": 600}, "tool"),
        ("close this tab", "computer.press_keys", {"keys": "^w"}, "tool"),
        ("new tab", "computer.press_keys", {"keys": "^t"}, "tool"),
        ("click Send button", "computer.ui_click", {"label": "send"}, "tool"),
        ("click the settings tab", "computer.ui_click", {"label": "settings tab"}, "tool"),
        (
            "type hello there in this app",
            "computer.type_foreground",
            {"text": "hello there"},
            "proposal",
        ),
    ],
)
def test_fastpath_in_app_foreground_commands(
    message: str, tool: str, args: dict, kind: str
) -> None:
    action = detect_fast_path(message)
    assert action is not None, message
    assert action.tool == tool
    assert action.args == args
    assert action.kind == kind
    assert has_pc_action_intent(message) is True
