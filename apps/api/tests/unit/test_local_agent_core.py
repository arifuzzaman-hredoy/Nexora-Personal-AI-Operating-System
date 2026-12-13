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
    monkeypatch.setattr(agent, "_focus_for_input", lambda name: 0)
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
