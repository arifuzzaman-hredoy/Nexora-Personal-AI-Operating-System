# Mission 16 Security Report

**Date:** 2026-12-09 · **Scope:** desktop automation engine, Level-3 approvals,
agent autostart, task dispatch. No production change was made or authorized.

## Threat model

| Threat | Mitigation (implemented) | Verified |
|---|---|---|
| Remote shell abuse | Fixed capability catalogue; no arbitrary command execution; `terminal.run` prefix allowlist | ✅ allowlist refusal tested on Windows |
| Token theft from DB | Only SHA-256 of device token stored; plaintext shown once at pairing | ✅ integration test |
| Stolen/leaked token reuse | Device revocation invalidates immediately; pause halts dispatch | ✅ integration test |
| Cross-owner task access | Every owner path filters `user_id`; agent paths filter by its `device_id` | ✅ integration test |
| Replay / duplicate execution | Atomic `FOR UPDATE SKIP LOCKED` claim; results accepted only from `executing`; duplicate ack without re-record | ✅ integration test |
| Approval bypass | Mutating AI tools are proposals; L3 needs a fresh single-use reauth grant | ✅ integration test (grant consumed, replay rejected) |
| Path traversal / private data access | Resolved-path confinement to `allowed_roots`; protected system dirs and `.git/.venv/node_modules` refused | ✅ on Windows (outside-root and `.git` refusals) |
| Typing into the wrong/privileged window | Process allowlist validation; protected process blocklist (lsass, winlogon, csrss, services, svchost, System, Registry, smss, dwm, defender…); target handle re-checked against the foreground window immediately before input | ✅ protected-process refusal tested |
| Screenshot exfiltration | Capture is local-only, confined path, returns metadata (path/size/resolution); pixels never uploaded to cloud or AI | ✅ outside-root refusal tested |
| Stealth persistence | Autostart is a visible Startup shortcut; default DISABLED; `-Status`/`-Disable`; no registry/service persistence | ✅ enable→disable round-trip tested |
| Keylogger-like abuse | No continuous key capture; input is one-shot, owner-requested, targeted | by design |
| Secret leakage in logs | Task ledger stores capability/args/result; no token columns exposed; DB slow logs contain placeholders only | ✅ code review |

## Level model (as implemented)

- **L1 direct:** window list/focus/min/max/restore, app open/list, browser open,
  read-only file ops, system info, docker/git inspect, screenshot (local).
- **L2 confirmation:** typing text, key combos, closing apps, file writes/
  rename/move, terminal allowlist, WhatsApp draft.
- **L3 high-impact (reauth):** file deletion (moves to review by the owner;
  agent refuses recursive folders), future shutdown/uninstall-class actions.
- Telegram can approve **L2 only**; L3 requires the web/desktop reauth flow.
  The AI planner can never approve.

## Resolved during the mission

- `SendInput` struct size bug (union lacked MOUSEINPUT → Windows rejected
  events): fixed, verified on Windows.
- PowerShell-based window/input engine was intermittently hanging and raced
  across processes: replaced with in-process Win32 `ctypes` calls.
- Clipboard-based text verification leaked unrelated local `.env` content in
  a **test harness** (not a product path). Harness removed; product input now
  uses `KEYEVENTF_UNICODE` (no clipboard at all). **Owner action:** rotate the
  keys that appeared in that harness output (listed in the owner guide).

## Residual risks / limitations

- `input.type` content was verified only at the delivery-API level; reading it
  back from modern Notepad was not reliable → **content-level verification
  UNVERIFIED** (marked in the test report).
- Console windows hosted by other processes (Windows Terminal/conhost) cannot
  be reliably activated; GUI-app targeting is the supported path.
- Autostart uses `pythonw` from the user's PATH; a compromised user account
  can modify it like any user-level setting (no elevation is involved).
- The agent runs with the owner's user privileges; it does not sandbox
  arbitrary code because it never runs arbitrary code.
