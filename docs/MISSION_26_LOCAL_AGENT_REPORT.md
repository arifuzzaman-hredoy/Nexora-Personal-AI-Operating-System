# MISSION 26 — LOCAL COMPUTER AGENT REPORT (PHASE 2)

**Status:** PARTIAL (hardened and real-machine tested; pairing UI and multi-window targeting remain limited)
**Date:** 2026-12-10
**Cost:** $0.00

---

## 1. Scope audited

`apps/local-agent/nexora_agent.py` (outbound-only executor) plus the server side in
`apps/api/app/api/v1/computer_agent.py` and
`apps/api/app/modules/computer/agent_policy.py`.

| Requirement | Status | Evidence |
|---|---|---|
| Pairing | COMPLETE (API) / missing UI | `POST /computer/agent/pair` returns a one-time `nxra_…` token; only SHA-256 stored. Web UI has no pairing form. |
| Authentication | COMPLETE | Bearer token hashed and compared server-side; revoked devices fail on every request. |
| Device revocation | COMPLETE | Integration test; auth query excludes revoked devices. |
| Heartbeat | COMPLETE | Heartbeat endpoint plus a daemon `HeartbeatThread` while long tasks run. |
| Reconnection | COMPLETE | Exponential backoff 5 s → 60 s, reset after a healthy heartbeat. |
| Duplicate instance prevention | COMPLETE | OS file lock (`msvcrt`/`fcntl`); second instance exits code 3; unit-tested. |
| Task polling | COMPLETE | `FOR UPDATE SKIP LOCKED` claim; one task at a time. |
| Exactly-once execution | COMPLETE | Atomic claim + status-guarded result submission; concurrent-poll test. |
| Approval lifecycle | COMPLETE | L2/L3 stay `pending_approval` until owner approval; reject/cancel/expire covered. |
| Level-3 reauthentication | COMPLETE | Single-use reauth grant bound to the session; L3 via Telegram is impossible. |
| Audit logging | COMPLETE | Every task transition and stale reclaim is audited; agent logs locally. |
| Filesystem confinement | COMPLETE | Allowed roots, protected names/prefixes; real-machine refusals verified. |
| Protected-process restrictions | COMPLETE | `lsass`, `winlogon`, `services`, … refused for focus/type/close; verified live. |
| Shell command restrictions | COMPLETE | Exact argv allowlist, `shell=False`; real `git status` ran, 4 chained/extra-arg commands refused. |
| Browser integration | COMPLETE (code) | Dedicated NEXORA profile, CDP, no `execute_js`; live site test covered in the browser report. |
| Screenshot privacy | PARTIAL | PNG saved locally under an allowed root, only metadata returned; it captures the whole primary screen (owner should know). |
| Download/upload restrictions | COMPLETE | Downloads only to `nexora-downloads`; metadata-only listing flags executables; upload confined + 100 MB cap + L2 approval. |
| Application launching | COMPLETE | Fixed allowlist only; non-allowlisted names refused. |
| Window management | COMPLETE (single-window) | list/focus/minimize/maximize/restore verified on a real Notepad window. |
| Keyboard interaction | COMPLETE (with caveat) | Real `SendInput` Unicode keystrokes delivered; see §4. |
| Unicode / Bangla input | COMPLETE | UTF-16 event generation verified for Bangla; non-BMP emoji now sent as a surrogate pair (fixed this mission). |

## 2. Real-machine tests executed

Harness kept outside the repo (`%TEMP%`), using only safe temporary files, and
deleted afterwards.

| Test | Result |
|---|---|
| `system.info` | PASS — AMD Ryzen 5 7430U, 13.84 GB RAM, 2 disks |
| `fs.*` round trip (mkdir/write/read/copy/rename/move/list/delete) | PASS on temp root |
| Path confinement | PASS — outside root, `.git`, `C:\Windows\win.ini`, no-roots all refused |
| Protected process | PASS — `lsass` refused |
| `terminal.run` | PASS — real read-only `git status`; `;`, `&&`, `|`, extra flags refused |
| Bangla Unicode events | PASS — 17 Bangla chars → 34 UTF-16 events matching `ord()` |
| Non-BMP emoji | PASS — U+1F600 sent as `D83D DE00` |
| `screen.capture` | PASS — 1.66 MB PNG written locally, then deleted; returned metadata only |
| `docker.ps` | PASS after fix — native `docker` CLI preferred; 25 containers listed read-only |
| Typing into protected process | PASS — refused before any input |
| Notepad window lifecycle | PASS — opened, minimized, maximized, restored, focused |
| Graceful close (`app_close`) | PASS — `close_requested`, process exited |

No terminal window appeared during any test; all subprocesses use
`CREATE_NO_WINDOW`. Under `pythonw` autostart there is intentionally no console,
and the autostart shortcut now passes `--log` so output is not lost.

## 3. Fixes made this mission

1. **`docker.ps`** now tries the native `docker` CLI first and falls back to
   `wsl -e docker`. On this machine the WSL form failed (`Wsl/Service/0x8007274c`)
   while Windows Docker Desktop worked; previously the agent would report Docker
   unavailable. Unit-tested with a fake runner.
2. **Non-BMP Unicode input** now encodes each character to UTF-16LE code units, so
   emoji are sent as proper surrogate pairs instead of a truncated BMP value.
   Unit-tested for Bangla and emoji.

Both changes are local-agent only; no new dependency was added.

## 4. Finding: window targeting is process-name based

A real keystroke test opened Notepad while Windows 11 restored a previous
`.env` tab. `_find_window` returns the first visible top-level window of the
process, so the typed text landed in that restored tab's unsaved buffer.

What was done:
- The buffer was identified as containing the test string using UI Automation
  (content never printed).
- It was closed **without saving** via `WM_CLOSE`.
- `G:\…\FDE\.env` on disk was verified unchanged (same modification time,
  same key count).
- No Notepad process was left running.

What was **not** done: the targeting model was not changed. It remains a real
limitation: typing/keys/window actions address a process name, not a specific
window or tab. Owners should close unrelated documents of the same app before
granting an interaction task, and interaction capabilities should be reviewed
for approval level.

## 5. Other limitations (unchanged)

1. No pairing/device-selection UI; tasks go to the most recently seen device.
2. Stale `executing` tasks are reclaimed on the next poll (15-minute policy), not by an independent watchdog.
3. The heartbeat is a daemon thread, not a separate process.
4. No log rotation/levels; logs are plain text under `%LOCALAPPDATA%\NEXORA`.
5. No TLS pinning (system CA store).
6. `PairResponse.api_base` can be null when the Telegram webhook URL is unset.
7. Screenshots capture the full primary screen.

## 6. Tests

- `tests/unit/test_local_agent_core.py`: lock, protected processes, path
  confinement, app allowlist, terminal argv, upload validation, download
  metadata, browser URL/selector, Unicode events, Docker fallback.
- `tests/integration/test_computer_agent.py`: pairing, revocation, authz,
  approval/reauth, claim-once, idempotency constraint, stale reclaim, cancel,
  expiry, pause, Telegram approval rules.
- Result: 47/47 passed in this run (see the final QA report for the full suite).
