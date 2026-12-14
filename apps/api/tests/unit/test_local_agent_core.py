"""Local Agent core tests (no Windows required for the platform-neutral parts)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

AGENT = Path(__file__).resolve().parents[4] / "apps" / "local-agent" / "nexora_agent.py"


def _load():
    spec = importlib.util.spec_from_file_location("nexora_agent_unit", AGENT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_single_instance_lock_blocks_second_agent(tmp_path: Path) -> None:
    agent = _load()
    lock = tmp_path / "agent.lock"
    assert agent.acquire_single_instance(lock) is True
    assert agent.acquire_single_instance(lock) is False  # duplicate prevented
    agent.release_single_instance()
    assert agent.acquire_single_instance(lock) is True  # released cleanly
    agent.release_single_instance()


def test_console_window_suppression_flag_defined() -> None:
    agent = _load()
    assert isinstance(agent._NO_WINDOW, int)


@pytest.mark.parametrize("name", ["lsass", "svchost", "winlogon", "csrss.exe"])
def test_protected_processes_refused(name: str) -> None:
    agent = _load()
    with pytest.raises(PermissionError):
        agent._validated_process(name)


@pytest.mark.parametrize("name", ["notepad.exe", "code", "chrome", "docker desktop"])
def test_normal_processes_accepted(name: str) -> None:
    agent = _load()
    assert agent._validated_process(name)


def test_process_name_injection_refused() -> None:
    agent = _load()
    with pytest.raises(ValueError):
        agent._validated_process("notepad; rm -rf /")


def test_path_confinement(tmp_path: Path) -> None:
    agent = _load()
    root = tmp_path / "root"
    root.mkdir()
    inside = root / "notes" / "a.txt"
    inside.parent.mkdir()
    inside.write_text("x", encoding="utf-8")

    assert agent.resolve_confined(str(inside), [str(root)]) == inside.resolve()
    with pytest.raises(PermissionError):
        agent.resolve_confined(str(tmp_path / "outside.txt"), [str(root)])
    with pytest.raises(PermissionError):
        agent.resolve_confined(str(root / ".git" / "config"), [str(root)])
    with pytest.raises(PermissionError):
        agent.resolve_confined(r"C:\Windows\win.ini", [str(root)])
    with pytest.raises(PermissionError):
        agent.resolve_confined(str(inside), [])  # no roots configured


def test_application_allowlist_targets_are_safe() -> None:
    agent = _load()
    for alias, target in agent.APP_ALLOWLIST.items():
        assert alias.strip() == alias
        assert all(ch.isalnum() or ch in "- ." for ch in target), target


def test_terminal_allowlist_prefixes_are_read_only() -> None:
    agent = _load()
    for prefix in agent.TERMINAL_ALLOWLIST:
        assert not any(
            word in prefix for word in ("rm ", "del ", "format", "shutdown", ">", "|")
        ), prefix


# ---- Mission 17: browser engine validations (platform-neutral) ------------


def test_browser_refuses_non_http_urls(tmp_path: Path) -> None:
    agent = _load()
    session = agent.BrowserSession(browser="edge", profile_dir=tmp_path / "profile")
    for url in ("file:///C:/Windows/win.ini", "javascript:alert(1)", "data:text/html,x"):
        with pytest.raises(ValueError):
            session.navigate(url)


def test_browser_selector_validation(tmp_path: Path) -> None:
    agent = _load()
    session = agent.BrowserSession(browser="edge", profile_dir=tmp_path / "profile")
    with pytest.raises(ValueError):
        session._selector("")
    with pytest.raises(ValueError):
        session._selector("x" * 301)
    quoted = 'a[href="https://example.com"]'
    assert session._selector(quoted) == quoted


def test_browser_requires_started_session(tmp_path: Path) -> None:
    agent = _load()
    with pytest.raises(agent.BrowserUnavailable):
        agent.browser_require({"allowed_roots": [str(tmp_path)]})
    assert agent.browser_status({"allowed_roots": [str(tmp_path)]})["running"] is False


def test_browser_capabilities_are_catalogued() -> None:
    agent = _load()
    browser_caps = {name for name in agent.CAPABILITIES if name.startswith("browser.")}
    assert len(browser_caps) >= 20
    # No unrestricted JS execution capability is exposed.
    assert "browser.execute_js" not in agent.CAPABILITIES


def test_terminal_rejects_shell_chaining_and_extra_arguments(tmp_path: Path) -> None:
    agent = _load()
    root = tmp_path / "root"
    root.mkdir()
    for command in (
        "git status; calc.exe",
        "git status && whoami",
        "git status | more",
        "git status --short",  # extra args are not the approved exact argv
        "pytest -k anything",
    ):
        with pytest.raises(PermissionError):
            agent.terminal_run(command, None, [str(root)])


def test_upload_file_validation(tmp_path: Path) -> None:
    agent = _load()
    root = tmp_path / "root"
    root.mkdir()
    inside = root / "cv.pdf"
    inside.write_bytes(b"x" * 10)
    assert agent.validate_upload_file(str(inside), [str(root)]) == inside.resolve()
    with pytest.raises(PermissionError):
        agent.validate_upload_file(str(tmp_path / "outside.pdf"), [str(root)])
    with pytest.raises(ValueError):
        agent.validate_upload_file(str(root / "missing.pdf"), [str(root)])
    with pytest.raises(ValueError):
        agent.validate_upload_file(str(inside), [str(root)], max_bytes=5)


def test_download_metadata_flags_executables_and_never_reads_content(
    tmp_path: Path,
) -> None:
    agent = _load()
    safe = tmp_path / "report.pdf"
    safe.write_bytes(b"%PDF-1.4")
    risky = tmp_path / "setup.EXE"
    risky.write_bytes(b"MZ")

    safe_entry = agent.download_entry(safe)
    risky_entry = agent.download_entry(risky)
    assert safe_entry["executable"] is False
    assert risky_entry["executable"] is True
    assert risky_entry["size_bytes"] == 2
    assert "content" not in risky_entry


def test_unicode_input_sends_utf16_units(monkeypatch) -> None:
    agent = _load()
    captured: list[tuple[int, int, int]] = []
    monkeypatch.setattr(agent, "_focus_for_input", lambda name="", **_kw: 0)
    monkeypatch.setattr(agent, "_send_input", lambda events: captured.extend(events))
    text = "হ্যালো 😀"
    agent.input_type("notepad", text)
    expected: list[tuple[int, int, int]] = []
    for ch in text:
        units = ch.encode("utf-16-le")
        for offset in range(0, len(units), 2):
            unit = int.from_bytes(units[offset : offset + 2], "little")
            expected += [
                (unit, agent._KEYEVENTF_UNICODE, 1),
                (unit, agent._KEYEVENTF_UNICODE | agent._KEYEVENTF_KEYUP, 1),
            ]
    assert captured == expected
    # The emoji must arrive as a surrogate pair, not a truncated BMP code unit.
    emoji_scans = [event[0] for event in captured[-4::2]]
    assert emoji_scans == [0xD83D, 0xDE00]


def test_docker_prefers_native_cli_then_falls_back(monkeypatch) -> None:
    agent = _load()
    calls: list[list[str]] = []

    def fake_ok(cmd, **_kwargs):
        calls.append(cmd)

        class Result:
            returncode = 0
            stdout = "ok"

        return Result()

    monkeypatch.setattr(agent.subprocess, "run", fake_ok)
    info = agent.docker_ps()
    assert info["docker_available"] is True
    assert calls[0][:2] == ["docker", "ps"]
    assert calls[1][:2] == ["docker", "images"]

    calls.clear()

    def fake_fail(cmd, **_kwargs):
        calls.append(cmd)

        class Result:
            returncode = 1
            stdout = ""

        return Result()

    monkeypatch.setattr(agent.subprocess, "run", fake_fail)
    info = agent.docker_ps()
    assert info["docker_available"] is False
    assert any(cmd[:3] == ["wsl", "-e", "docker"] for cmd in calls)


# ---- Step 5: precision window targeting (fail-closed) ----------------------


def _fake_windows() -> list[dict]:
    return [
        {
            "hwnd": 1,
            "pid": 10,
            "process": "notepad",
            "title": "Notes - Personal",
            "is_foreground": True,
        },
        {
            "hwnd": 2,
            "pid": 11,
            "process": "notepad",
            "title": "Notes - Work",
            "is_foreground": False,
        },
        {
            "hwnd": 3,
            "pid": 20,
            "process": "code",
            "title": "nexora_agent.py",
            "is_foreground": False,
        },
        {
            "hwnd": 4,
            "pid": 11,
            "process": "notepad",
            "title": "Notes - Archive",
            "is_foreground": False,
        },
    ]


def test_resolve_window_by_exact_hwnd_never_falls_back() -> None:
    agent = _load()
    windows = _fake_windows()
    assert agent._resolve_window(windows, hwnd=2)["title"] == "Notes - Work"
    # Cross-checks that agree are accepted.
    assert (
        agent._resolve_window(
            windows, hwnd=2, pid=11, process="notepad.exe", title_contains="work"
        )["hwnd"]
        == 2
    )
    # Missing hwnd: fail closed even though the process exists elsewhere.
    with pytest.raises(agent.WindowTargetError) as caught:
        agent._resolve_window(windows, hwnd=999, process="notepad")
    assert "refusing to fall back" in str(caught.value)
    assert len(caught.value.candidates) == 4
    # Cross-check mismatches: fail closed, never a different window.
    for kwargs in (
        {"hwnd": 2, "process": "code"},
        {"hwnd": 2, "pid": 10},
        {"hwnd": 2, "title_contains": "personal"},
    ):
        with pytest.raises(agent.WindowTargetError):
            agent._resolve_window(windows, **kwargs)
    # Invalid handles are refused.
    for bad in (0, -3, True, "2"):
        with pytest.raises(agent.WindowTargetError):
            agent._resolve_window(windows, hwnd=bad)  # type: ignore[arg-type]


def test_resolve_window_by_title_contains_fails_closed() -> None:
    agent = _load()
    windows = _fake_windows()
    # Case-insensitive substring, unique match.
    assert agent._resolve_window(windows, title_contains="WORK")["hwnd"] == 2
    assert (
        agent._resolve_window(windows, process="notepad", title_contains="archive")["hwnd"]
        == 4
    )
    # Multiple matches: fail closed with candidates listed, never guess.
    with pytest.raises(agent.WindowTargetError) as caught:
        agent._resolve_window(windows, title_contains="notes")
    message = str(caught.value)
    assert "Multiple visible windows" in message
    assert "Notes - Work" in message and "hwnd=4" in message
    assert {win["hwnd"] for win in caught.value.candidates} == {1, 2, 3, 4}
    # Zero matches: fail closed.
    with pytest.raises(agent.WindowTargetError):
        agent._resolve_window(windows, title_contains="no such window")
    # pid alone with two windows in one process is ambiguous too.
    with pytest.raises(agent.WindowTargetError):
        agent._resolve_window(windows, pid=11)
    assert agent._resolve_window(windows, pid=11, title_contains="work")["hwnd"] == 2
    # No criteria at all: fail closed.
    with pytest.raises(agent.WindowTargetError):
        agent._resolve_window(windows)
    # Legacy process-only targeting keeps first-match behaviour.
    assert agent._resolve_window(windows, process="notepad")["hwnd"] == 1


def test_execute_dispatches_exact_window_targeting(monkeypatch) -> None:
    agent = _load()
    seen: dict[str, object] = {}

    def fake_window_action(process, action, **kwargs):
        seen.update({"process": process, "action": action, **kwargs})
        return {"outcome": "focused"}

    def fake_input_type(process, text, **kwargs):
        seen.update({"process": process, "text": text, **kwargs})
        return {"chars": len(text)}

    monkeypatch.setattr(agent, "window_action", fake_window_action)
    monkeypatch.setattr(agent, "input_type", fake_input_type)

    agent.execute(
        "window.focus",
        {"hwnd": 42, "pid": 7, "title_contains": "Notes", "process": "notepad"},
        {},
    )
    assert seen == {
        "process": "notepad",
        "action": "focus",
        "hwnd": 42,
        "pid": 7,
        "title_contains": "Notes",
    }

    seen.clear()
    agent.execute("input.type", {"hwnd": 9, "text": "hello"}, {})
    assert seen == {"process": "", "text": "hello", "hwnd": 9, "pid": None, "title_contains": None}


def test_window_target_requires_a_criterion(monkeypatch) -> None:
    agent = _load()
    with pytest.raises(ValueError, match="target is required"):
        agent.window_action("", "focus")
    with pytest.raises(ValueError, match="target is required"):
        agent.input_type("", "hello")
    with pytest.raises(ValueError, match="target is required"):
        agent.input_keys("", "{ENTER}")


def test_backend_window_target_policy_validation() -> None:
    from app.modules.computer.agent_policy import validate_window_target_args

    ok = validate_window_target_args(
        "window.focus", {"hwnd": 5, "process": " notepad ", "ignored_extra": 1}
    )
    assert ok["process"] == "notepad"
    assert ok["hwnd"] == 5
    # Non-window capabilities pass through untouched.
    assert validate_window_target_args("fs.read", {"path": "x"}) == {"path": "x"}
    # Empty/blank targets are dropped, then the requirement fails closed.
    with pytest.raises(ValueError, match="target is required"):
        validate_window_target_args("input.type", {"text": "hi", "process": "  "})
    for bad_args in (
        {"hwnd": 0},
        {"hwnd": -1},
        {"hwnd": True},
        {"hwnd": "42"},
        {"pid": 0},
        {"pid": False},
        {"title_contains": "x" * 201},
        {"title_contains": "   "},
        {"process": "x" * 81},
    ):
        with pytest.raises(ValueError):
            validate_window_target_args("window.minimize", bad_args)


def test_agent_tools_window_target_schemas() -> None:
    from app.ai.tools.agent_tools import TypeIntoWindowArgs, WindowTargetArgs
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        WindowTargetArgs()
    assert WindowTargetArgs(hwnd=5).to_args() == {"hwnd": 5}
    assert WindowTargetArgs(process="code", title_contains="main").to_args() == {
        "process": "code",
        "title_contains": "main",
    }
    with pytest.raises(ValidationError):
        WindowTargetArgs(hwnd=0)
    typed = TypeIntoWindowArgs(hwnd=3, text="hello")
    assert typed.to_args() == {"hwnd": 3, "text": "hello"}


# ---- Intelligence upgrade: one-step app/YouTube voice commands -------------


def test_youtube_search_url_encoding() -> None:
    agent = _load()
    assert agent.youtube_search_url("arijit singh tum hi ho") == (
        "https://www.youtube.com/results?search_query=arijit+singh+tum+hi+ho"
    )
    with pytest.raises(ValueError):
        agent.youtube_search_url("   ")


def test_app_open_youtube_and_new_aliases(monkeypatch) -> None:
    agent = _load()
    opened: list[str] = []
    monkeypatch.setattr(agent.os, "startfile", lambda p: opened.append(str(p)), raising=False)

    out = agent.app_open("youtube")
    assert out["opened"] == "youtube"
    assert opened[-1].startswith("https://www.youtube.com")
    out = agent.app_open("youtube", "https://www.youtube.com/watch?v=abc")
    assert opened[-1].endswith("watch?v=abc")

    assert agent.APP_ALLOWLIST["calculator"] == "calc"
    assert agent.APP_ALLOWLIST["spotify"] == "spotify"


def test_whatsapp_launch_chain_uwp_then_web(monkeypatch) -> None:
    agent = _load()
    opened: list[str] = []
    monkeypatch.setattr(agent.os, "startfile", lambda p: opened.append(str(p)), raising=False)
    monkeypatch.setattr(agent.shutil, "which", lambda *_a, **_k: None)

    monkeypatch.setattr(agent, "powershell_json", lambda script: "WhatsApp_2.0_x64__abc")
    out = agent._open_whatsapp()
    assert out["mode"] == "uwp_appsfolder"
    assert "shell:AppsFolder\\WhatsApp_2.0_x64__abc!App" in opened[-1]

    monkeypatch.setattr(agent, "powershell_json", lambda script: None)

    def _boom(*_a, **_k):
        raise OSError("no protocol handler")

    monkeypatch.setattr(agent, "spawn_detached", _boom)
    out = agent._open_whatsapp()
    assert out["mode"] == "web_fallback"
    assert opened[-1].startswith("https://web.whatsapp.com")


def test_app_open_desktop_first_discovery_then_web_fallback(monkeypatch) -> None:
    agent = _load()
    opened: list[str] = []
    launched: list[dict] = []
    monkeypatch.setattr(agent.os, "startfile", lambda p: opened.append(str(p)), raising=False)

    # No desktop app installed -> web fallback (never a fake desktop claim).
    monkeypatch.setattr(agent, "discover_desktop_app", lambda _name: None)
    out = agent.app_open("facebook")
    assert out["mode"] == "web_fallback"
    assert out["target"] == "desktop"
    assert opened[-1] == "https://facebook.com"

    # Installed desktop app -> discovered launch wins over the web.
    monkeypatch.setattr(
        agent,
        "discover_desktop_app",
        lambda _name: {"mode": "desktop_shortcut", "path": "C:/Fake/Facebook.lnk"},
    )
    monkeypatch.setattr(agent, "_launch_discovered", lambda found: launched.append(found))
    opened.clear()
    out = agent.app_open("facebook")
    assert out["mode"] == "desktop_shortcut"
    assert launched and launched[-1]["mode"] == "desktop_shortcut"
    assert opened == []


def test_app_open_web_target_skips_desktop_discovery(monkeypatch) -> None:
    agent = _load()
    opened: list[str] = []

    def _boom(_name):
        raise AssertionError("web target must not probe for desktop apps")

    monkeypatch.setattr(agent.os, "startfile", lambda p: opened.append(str(p)), raising=False)
    monkeypatch.setattr(agent, "discover_desktop_app", _boom)
    out = agent.app_open("whatsapp", target="web")
    assert out["mode"] == "web"
    assert opened[-1] == "https://web.whatsapp.com"


def test_bridge_open_app_passes_target(monkeypatch, bridge) -> None:
    agent, _server, base = bridge
    seen: dict[str, str] = {}

    def fake_open(name, extra=None, target="desktop"):
        seen["name"] = name
        seen["target"] = target
        return {"name": name, "opened": True}

    monkeypatch.setattr(agent, "app_open", fake_open)
    status, _, _body = _request(
        base,
        "POST",
        "/execute",
        {"action": "open_app", "args": {"name": "telegram", "target": "web"}},
        {"Origin": BRIDGE_ORIGIN, "Content-Type": "application/json"},
    )
    assert status == 200
    assert seen == {"name": "telegram", "target": "web"}


def test_app_open_dynamic_installed_app_by_name(monkeypatch) -> None:
    agent = _load()
    launched: list[dict] = []
    monkeypatch.setattr(
        agent,
        "_installed_app_index",
        lambda: {
            "docker desktop": {
                "mode": "desktop_shortcut",
                "path": "C:/ProgramData/Fake/Docker Desktop.lnk",
            },
            "visual studio code": {"mode": "desktop_exe", "path": "C:/Fake/Code.exe"},
        },
    )
    monkeypatch.setattr(agent, "_launch_discovered", lambda found: launched.append(found))
    monkeypatch.setattr(
        agent,
        "discover_desktop_app",
        lambda _name: {
            "mode": "desktop_shortcut",
            "path": "C:/ProgramData/Fake/Docker Desktop.lnk",
        },
    )
    out = agent.app_open("Docker Desktop")
    assert out["opened"] == "docker desktop"
    assert out["mode"] == "desktop_shortcut"
    assert out["target"] == "desktop"
    # Arbitrary (non-curated) installed software resolves dynamically too.
    monkeypatch.setattr(
        agent,
        "_installed_app_index",
        lambda: {
            "cursor": {"mode": "desktop_exe", "path": "C:/Fake/Cursor/Cursor.exe"},
            "visual studio code": {"mode": "desktop_exe", "path": "C:/Fake/Code.exe"},
        },
    )
    agent._DISCOVERY_CACHE.pop("cursor", None)
    out = agent.app_open("Cursor")
    assert out["opened"] == "Cursor"
    assert out["mode"] == "desktop_exe"
    # Fuzzy/substring tolerance for casual phrasing.
    out = agent.app_open("visual studio cod")
    assert out["mode"] == "desktop_exe"


def test_app_open_dynamic_not_found_fails_honestly(monkeypatch) -> None:
    agent = _load()
    monkeypatch.setattr(agent, "_installed_app_index", lambda: {})
    monkeypatch.setattr(agent.shutil, "which", lambda *_a, **_k: None)
    with pytest.raises(PermissionError, match="not found"):
        agent.app_open("Definitely Not Installed App XYZ")


def test_app_open_blocks_system_shells(monkeypatch) -> None:
    agent = _load()
    for name in ("cmd", "powershell", "pwsh", "wt", "regedit", "taskmgr", "shutdown"):
        with pytest.raises(PermissionError):
            agent.app_open(name)
    # Curated terminal alias resolves to wt, which is denied on purpose.
    with pytest.raises(PermissionError):
        agent.app_open("terminal")


def test_app_index_excludes_denied_stems(monkeypatch) -> None:
    agent = _load()

    def fake_scan(add) -> None:
        add("cmd", {"mode": "desktop_exe", "path": "C:/Windows/System32/cmd.exe"})
        add("Docker Desktop", {"mode": "desktop_shortcut", "path": "C:/Fake/Docker.lnk"})

    monkeypatch.setattr(agent, "_scan_shortcut_index", fake_scan)
    monkeypatch.setattr(agent, "_scan_uwp_index", lambda _add: None)
    monkeypatch.setattr(agent, "_scan_registry_index", lambda _add: None)
    monkeypatch.setattr(agent, "_scan_install_dirs_index", lambda _add: None)
    index = agent._installed_app_index()
    assert "cmd" not in index
    assert "docker desktop" in index


def test_app_open_dynamic_web_single_token(monkeypatch) -> None:
    agent = _load()
    opened: list[str] = []
    monkeypatch.setattr(agent.os, "startfile", lambda p: opened.append(str(p)), raising=False)
    out = agent.app_open("figma", target="web")
    assert out["mode"] == "web"
    assert opened[-1] == "https://www.figma.com"


def test_execute_browser_open_youtube_query(monkeypatch) -> None:
    agent = _load()
    seen: dict[str, str] = {}

    def fake_browser_open(url: str) -> dict:
        seen["url"] = url
        return {"url": url}

    monkeypatch.setattr(agent, "browser_open", fake_browser_open)
    agent.execute("browser.open", {"youtube_query": "lofi beats"}, {})
    assert seen["url"] == "https://www.youtube.com/results?search_query=lofi+beats"


def test_whatsapp_message_flow_types_contact_and_sends(monkeypatch) -> None:
    agent = _load()
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(agent, "_open_whatsapp", lambda: {"mode": "uwp_appsfolder"})
    monkeypatch.setattr(agent, "_focus_for_input", lambda name, **_kw: 42)
    monkeypatch.setattr(agent, "input_keys", lambda p, k, **_kw: calls.append(("keys", k)))
    monkeypatch.setattr(agent, "input_type", lambda p, t, **_kw: calls.append(("type", t)))
    monkeypatch.setattr(agent.time, "sleep", lambda _s: None)

    out = agent.whatsapp_message("Rahul", "hello, kmn acho?")
    assert out["sent"] is True
    assert out["contact"] == "Rahul"
    assert calls == [
        ("keys", "^f"),
        ("type", "Rahul"),
        ("keys", "{ENTER}"),
        ("type", "hello, kmn acho?"),
        ("keys", "{ENTER}"),
    ]

    with pytest.raises(ValueError):
        agent.whatsapp_message("", "hi")


def test_whatsapp_call_flow_clicks_call_button(monkeypatch) -> None:
    agent = _load()
    calls: list[tuple[str, str]] = []
    clicked: list[str] = []
    monkeypatch.setattr(agent, "_open_whatsapp", lambda: {"mode": "desktop_exe"})
    monkeypatch.setattr(agent, "_focus_for_input", lambda name, **_kw: 42)
    monkeypatch.setattr(agent, "input_keys", lambda p, k, **_kw: calls.append(("keys", k)))
    monkeypatch.setattr(agent, "input_type", lambda p, t, **_kw: calls.append(("type", t)))
    monkeypatch.setattr(
        agent,
        "get_active_window",
        lambda: {"hwnd": 99, "pid": 7, "process": "WhatsApp", "title": "WhatsApp"},
    )

    def fake_uia_click(hwnd, label):
        clicked.append(label)
        return {"button": label, "via": "invoke"}

    monkeypatch.setattr(agent, "_uia_click", fake_uia_click)
    monkeypatch.setattr(agent.time, "sleep", lambda _s: None)

    out = agent.whatsapp_call("Mahi Bhaiya", "voice")
    assert out["called"] is True
    assert out["contact"] == "Mahi Bhaiya"
    assert out["mode"] == "voice"
    assert out["button"] == "Voice call"
    assert calls == [("keys", "^f"), ("type", "Mahi Bhaiya"), ("keys", "{ENTER}")]

    out = agent.whatsapp_call("Rahim", "video")
    assert out["button"] == "Video call"
    assert out["mode"] == "video"

    with pytest.raises(ValueError):
        agent.whatsapp_call("Rahim", "hologram")
    with pytest.raises(ValueError):
        agent.whatsapp_call("", "voice")


def test_whatsapp_smart_reuse_skips_relaunch_when_already_open(monkeypatch) -> None:
    agent = _load()

    def relaunch():
        raise AssertionError("WhatsApp must not be relaunched when already open")

    monkeypatch.setattr(agent, "_open_whatsapp", relaunch)
    monkeypatch.setattr(
        agent,
        "_visible_windows",
        lambda **_kw: [
            {"hwnd": 5, "pid": 1, "process": "WhatsApp", "title": "WhatsApp",
             "is_foreground": False}
        ],
    )
    focused: list[str] = []
    monkeypatch.setattr(
        agent, "_focus_for_input", lambda name, **_kw: focused.append(name) or 5
    )
    monkeypatch.setattr(agent, "input_keys", lambda *_a, **_kw: None)
    monkeypatch.setattr(agent, "input_type", lambda *_a, **_kw: None)
    monkeypatch.setattr(agent.time, "sleep", lambda _s: None)

    out = agent.whatsapp_message("Rahul", "hi again")
    assert out["sent"] is True
    assert out["mode"] == "already_open"
    assert focused == ["whatsapp"]


def test_foreground_ui_validation_helpers() -> None:
    agent = _load()
    assert agent.validate_ui_label("Send") == "Send"
    with pytest.raises(PermissionError):
        agent.validate_ui_label("Delete")
    with pytest.raises(PermissionError):
        agent.validate_ui_label("Format")
    with pytest.raises(ValueError):
        agent.validate_ui_label("bad;label")
    with pytest.raises(ValueError):
        agent.validate_ui_label("`rm`")
    assert agent.normalize_foreground_keys("close tab") == "^w"
    assert agent.normalize_foreground_keys("^f") == "^f"
    assert agent.normalize_foreground_keys("next tab") == "^{TAB}"
    # Dangerous / unlisted combos are refused fail-closed.
    with pytest.raises(PermissionError):
        agent.normalize_foreground_keys("%{F4}")
    with pytest.raises(PermissionError):
        agent.normalize_foreground_keys("ctrl+alt+delete")
    assert set(agent.MEDIA_CONTROL_VK) == {
        "play_pause", "next", "previous", "volume_up", "volume_down", "mute",
    }


def test_execute_dispatches_foreground_capabilities(monkeypatch) -> None:
    agent = _load()
    seen = {}
    monkeypatch.setattr(
        agent, "get_active_window",
        lambda: seen.update(active=True) or {"hwnd": 1, "process": "chrome"},
    )
    monkeypatch.setattr(
        agent, "ui_elements",
        lambda q="", limit=60: seen.update(elements=(q, limit)) or {"elements": []},
    )
    monkeypatch.setattr(
        agent, "ui_click",
        lambda label: seen.update(click=label) or {"button": label},
    )
    monkeypatch.setattr(
        agent, "type_foreground",
        lambda text: seen.update(typed=text) or {"chars": len(text)},
    )
    monkeypatch.setattr(
        agent, "press_keys_foreground",
        lambda keys: seen.update(keys=keys) or {"keys": keys},
    )
    monkeypatch.setattr(
        agent, "scroll_foreground",
        lambda dy: seen.update(scroll=dy) or {"dy": dy},
    )
    monkeypatch.setattr(
        agent, "media_control",
        lambda action: seen.update(media=action) or {"action": action},
    )
    monkeypatch.setattr(
        agent, "whatsapp_call",
        lambda contact, mode="voice": seen.update(call=(contact, mode)) or {"called": True},
    )

    agent.execute("window.active", {}, {})
    agent.execute("ui.elements", {"query": "send", "limit": 10}, {})
    agent.execute("ui.click", {"label": "Send"}, {})
    agent.execute("input.type_foreground", {"text": "hello"}, {})
    agent.execute("input.press_keys", {"keys": "^w"}, {})
    agent.execute("input.scroll", {"dy": -600}, {})
    agent.execute("media.control", {"action": "next"}, {})
    agent.execute("whatsapp.call", {"contact": "Mahi", "mode": "video"}, {})

    assert seen["active"] is True
    assert seen["elements"] == ("send", 10)
    assert seen["click"] == "Send"
    assert seen["typed"] == "hello"
    assert seen["keys"] == "^w"
    assert seen["scroll"] == -600
    assert seen["media"] == "next"
    assert seen["call"] == ("Mahi", "video")


# ---- Localhost bridge (127.0.0.1:8765) ------------------------------------
import http.client  # noqa: E402
import json  # noqa: E402
import threading  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

BRIDGE_ORIGIN = "https://nexora.oxytumzone.com"


def _request(base, method, path, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(  # noqa: S310 - loopback test URL
        base + path, data=data, method=method, headers=headers or {}
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


@pytest.fixture()
def bridge(monkeypatch):
    agent = _load()

    def unexpected(*_args, **_kwargs):
        raise AssertionError("unexpected native action")

    monkeypatch.setattr(agent, "browser_open", unexpected)
    monkeypatch.setattr(agent, "app_open", unexpected)
    monkeypatch.setattr(agent, "_open_whatsapp", unexpected)
    monkeypatch.setattr(agent, "whatsapp_message", unexpected)
    server = agent.start_bridge(
        {"allowed_roots": [], "device_name": "NEXORA PC"},
        port=0,
        tts_available=False,
    )
    base = f"http://127.0.0.1:{server.server_port}"
    yield agent, server, base
    server.shutdown()
    server.server_close()


def test_bridge_health_is_loopback_and_cors_is_strict(bridge) -> None:
    _agent, _server, base = bridge
    status, _headers, body = _request(base, "GET", "/health")
    payload = json.loads(body)
    assert status == 200
    assert payload["ok"] is True
    assert payload["device"] == "NEXORA PC"
    assert payload["tts"] is False
    assert set(payload["capabilities"]) == {
        "open_app",
        "open_url",
        "youtube_search",
        "whatsapp_message",
        "whatsapp_call",
        "get_active_window",
        "ui_elements",
        "ui_click",
        "type_text",
        "press_keys",
        "scroll",
        "media_control",
    }

    status, headers, _ = _request(
        base,
        "OPTIONS",
        "/execute",
        headers={"Origin": BRIDGE_ORIGIN, "Access-Control-Request-Method": "POST"},
    )
    assert status == 204
    assert headers["Access-Control-Allow-Origin"] == BRIDGE_ORIGIN
    assert headers["Access-Control-Allow-Private-Network"] == "true"

    status, headers, _ = _request(
        base, "OPTIONS", "/execute", headers={"Origin": "https://evil.example"}
    )
    assert status == 403
    assert "Access-Control-Allow-Origin" not in headers

    # POSTs from a non-allowlisted origin are refused even with valid JSON.
    status, _, _ = _request(
        base,
        "POST",
        "/execute",
        {"action": "open_url", "args": {"url": "https://example.com"}},
        {"Origin": "https://evil.example", "Content-Type": "application/json"},
    )
    assert status == 403


def test_bridge_context_requires_origin_and_returns_active_window(
    bridge, monkeypatch
) -> None:
    agent, _server, base = bridge
    monkeypatch.setattr(
        agent,
        "get_active_window",
        lambda: {"title": "Video - Chrome", "process": "chrome", "hwnd": 42, "pid": 9},
    )
    # Window titles are private: unknown origins are refused.
    status, _, _ = _request(base, "GET", "/context", headers={"Origin": "https://evil.example"})
    assert status == 403

    status, _, body = _request(base, "GET", "/context", headers={"Origin": BRIDGE_ORIGIN})
    payload = json.loads(body)
    assert status == 200
    assert payload["active_window"]["process"] == "chrome"
    assert payload["active_window"]["hwnd"] == 42


def test_bridge_whatsapp_call_requires_confirm(bridge, monkeypatch) -> None:
    agent, _server, base = bridge
    called: list[tuple[str, str]] = []
    monkeypatch.setattr(
        agent, "whatsapp_call", lambda c, m="voice": called.append((c, m)) or {"called": True}
    )
    status, _, _ = _request(
        base,
        "POST",
        "/execute",
        {"action": "whatsapp_call", "args": {"contact": "Mahi", "mode": "video"}},
        {"Origin": BRIDGE_ORIGIN, "Content-Type": "application/json"},
    )
    assert status == 403

    status, _, body = _request(
        base,
        "POST",
        "/execute",
        {
            "action": "whatsapp_call",
            "args": {"contact": "Mahi", "mode": "video"},
            "confirm": True,
        },
        {"Origin": BRIDGE_ORIGIN, "Content-Type": "application/json"},
    )
    assert status == 202
    assert json.loads(body)["result"]["accepted"] is True


def test_bridge_rejects_dns_rebinding_host_header(bridge) -> None:
    _agent, server, _base = bridge
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    connection.putrequest("GET", "/health", skip_host=True)
    connection.putheader("Host", "attacker.example")
    connection.endheaders()
    response = connection.getresponse()
    assert response.status == 403
    connection.close()


def test_bridge_dispatches_safe_actions(monkeypatch, bridge) -> None:
    agent, _server, base = bridge
    opened: list[str] = []
    monkeypatch.setattr(
        agent,
        "browser_open",
        lambda url: opened.append(url) or {"url": url, "opened": True},
    )
    monkeypatch.setattr(
        agent,
        "app_open",
        lambda name, extra=None, target="desktop": {"name": name, "opened": True},
    )

    status, _, body = _request(
        base,
        "POST",
        "/execute",
        {"action": "open_url", "args": {"url": "https://facebook.com"}},
        {"Origin": BRIDGE_ORIGIN, "Content-Type": "application/json"},
    )
    assert status == 200
    assert json.loads(body)["result"]["url"] == "https://facebook.com"
    assert opened == ["https://facebook.com"]

    status, _, _ = _request(
        base,
        "POST",
        "/execute",
        {"action": "youtube_search", "args": {"query": "lofi beats"}},
        {"Origin": BRIDGE_ORIGIN, "Content-Type": "application/json"},
    )
    assert status == 200
    assert opened[-1] == "https://www.youtube.com/results?search_query=lofi+beats"

    status, _, body = _request(
        base,
        "POST",
        "/execute",
        {"action": "open_app", "args": {"name": "notepad"}},
        {"Origin": BRIDGE_ORIGIN, "Content-Type": "application/json"},
    )
    assert status == 200
    assert json.loads(body)["result"]["name"] == "notepad"


def test_bridge_whatsapp_is_non_blocking(monkeypatch, bridge) -> None:
    agent, _server, base = bridge
    done = threading.Event()

    def slow_send(contact: str, message: str) -> dict:
        threading.Event().wait(0.4)
        done.set()
        return {"sent": True, "contact": contact, "message": message}

    monkeypatch.setattr(agent, "whatsapp_message", slow_send)
    status, _, body = _request(
        base,
        "POST",
        "/execute",
        {
            "action": "whatsapp_message",
            "args": {"contact": "Rahim", "message": "hello"},
            "confirm": True,
        },
        {"Origin": BRIDGE_ORIGIN, "Content-Type": "application/json"},
    )
    payload = json.loads(body)
    assert status == 202
    assert payload["result"]["accepted"] is True
    # The HTTP response must not wait for the ~0.4s native UI sequence.
    assert payload["elapsed_ms"] < 250
    assert done.wait(3.0) is True


def test_bridge_blocks_l4_l5_and_unconfirmed_mutations(monkeypatch, bridge) -> None:
    _agent, _server, base = bridge
    headers = {"Origin": BRIDGE_ORIGIN, "Content-Type": "application/json"}
    for action in ("fs.delete", "terminal.run", "input.type", "screen.capture"):
        status, _, body = _request(
            base, "POST", "/execute", {"action": action, "args": {}}, headers
        )
        assert status == 403, action
        assert json.loads(body)["error"]["code"] == "ACTION_NOT_ALLOWED"

    status, _, body = _request(
        base,
        "POST",
        "/execute",
        {"action": "whatsapp_message", "args": {"contact": "Rahim", "message": "hi"}},
        headers,
    )
    assert status == 403
    assert json.loads(body)["error"]["code"] == "PERMISSION_DENIED"


def test_bridge_streams_local_edge_tts(monkeypatch, bridge) -> None:
    agent, server, base = bridge
    server.tts_available = True
    seen: dict[str, str] = {}

    def fake_chunks(text: str, voice: str):
        seen.update({"text": text, "voice": voice})
        yield b"ID3"
        yield b"\x04\x00\x00\x00\x00\x00\x00"

    monkeypatch.setattr(agent, "_bridge_tts_chunks", fake_chunks)
    status, headers, body = _request(
        base,
        "POST",
        "/tts",
        {"text": "হ্যালো নেক্সোরা", "language": "bn-BD", "gender": "female"},
        {"Origin": BRIDGE_ORIGIN, "Content-Type": "application/json"},
    )
    assert status == 200
    assert headers["Content-Type"] == "audio/mpeg"
    assert headers["X-Nexora-Voice"] == "bn-BD-NabanitaNeural"
    assert body == b"ID3\x04\x00\x00\x00\x00\x00\x00"
    assert seen == {"text": "হ্যালো নেক্সোরা", "voice": "bn-BD-NabanitaNeural"}

    status, _, _ = _request(
        base,
        "POST",
        "/tts",
        {"text": "hi", "language": "fr-FR"},
        {"Origin": BRIDGE_ORIGIN, "Content-Type": "application/json"},
    )
    assert status == 400


def test_bridge_secret_handshake(monkeypatch) -> None:
    agent = _load()
    seen: list[str] = []
    monkeypatch.setattr(
        agent, "browser_open", lambda url: seen.append(url) or {"url": url}
    )
    server = agent.start_bridge(
        {
            "allowed_roots": [],
            "device_name": "NEXORA PC",
            "bridge_secret": "unit-test-secret",
        },
        port=0,
        tts_available=False,
    )
    base = f"http://127.0.0.1:{server.server_port}"
    headers = {"Origin": BRIDGE_ORIGIN, "Content-Type": "application/json"}
    payload = {"action": "open_url", "args": {"url": "https://example.com"}}
    try:
        assert _request(base, "GET", "/health")[0] == 200
        assert _request(base, "POST", "/execute", payload, headers)[0] == 401
        assert (
            _request(
                base,
                "POST",
                "/execute",
                payload,
                {**headers, "X-Nexora-Bridge-Secret": "wrong"},
            )[0]
            == 401
        )
        assert (
            _request(
                base,
                "POST",
                "/execute",
                payload,
                {**headers, "X-Nexora-Bridge-Secret": "unit-test-secret"},
            )[0]
            == 200
        )
        assert seen == ["https://example.com"]
    finally:
        server.shutdown()
        server.server_close()
