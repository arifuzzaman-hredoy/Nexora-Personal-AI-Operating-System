# Mission 16 Test Report

**Date:** 2026-12-09 · All results below were actually executed on this machine
(Windows 11 host + WSL2 Ubuntu), never inferred from code.

## Automated suites

| Suite | Result |
|---|---|
| Backend full (pytest, real PostgreSQL) | **1,530 passed / 0 failed / 0 skipped** (EXIT 0) |
| Computer-agent integration tests | **19 passed** (13 queue/lifecycle/isolation + 5 Telegram approval + 1 L3 reauth + tool dispatch) |
| Route-security matrix (bearer-auth exemptions documented) | ✅ included in the 1,530 |
| Ruff | ✅ All checks passed |
| Mypy | ✅ no issues in 140 source files |
| Frontend typecheck | ✅ |
| Frontend unit tests | ✅ 19/19 |
| Frontend production build | ✅ (see build log; 34 routes) |
| OpenAPI contract | regenerated for the new endpoints/tools |

## Windows real-world tests (native Python 3.14, this machine)

| # | Test | Result |
|---|---|---|
| 1 | Open Notepad | ✅ real process |
| 2 | List windows | ✅ Notepad visible among 12 windows |
| 3 | Focus Notepad | ✅ `focused` |
| 4 | Type ASCII text | ✅ SendInput accepted (unicode method) |
| 5 | Type Bangla text | ✅ SendInput accepted |
| 6 | Maximize window | ✅ verified `IsZoomed=true` |
| 7 | Minimize window | ✅ verified `IsIconic=true` |
| 8 | Restore window | ✅ verified `IsIconic=false` |
| 9 | Screenshot (local, confined) | ✅ PNG 42 KB, 1536×864, metadata only |
| 10 | Focus protected process (`svchost`) | ✅ refused `PermissionError` |
| 11 | Disallowed key combo (`%{F4}`) | ✅ refused |
| 12 | Screenshot outside allowed roots | ✅ refused |
| 13 | Type into non-existent app | ✅ explicit error |
| 14 | Close Notepad gracefully | ✅ `close_requested`, process count 0 |
| 15 | Autostart status (default) | ✅ DISABLED |
| 16 | Autostart enable → verify → disable | ✅ shortcut created then removed |
| 17 | Typed-text content read-back | ❌ **UNVERIFIED** (Notepad RichEdit does not return editable text via WM_GETTEXT; clipboard read hangs on this host) |
| 18 | Browser deep interaction (click/type/tabs) | ❌ **NOT IMPLEMENTED** (URL opening verified earlier; Playwright runtime not installed) |
| 19 | WhatsApp automated send + sent-state verification | ❌ **NOT IMPLEMENTED** (draft-only retained; official interface sends are manual) |
| 20 | Voice → computer command round trip | ❌ **UNVERIFIED** (needs a real microphone session) |

## Bugs found and fixed by real testing

1. `SendInput` rejected events: `INPUT` union lacked `MOUSEINPUT` → wrong
   `cbSize` (32 vs Windows' 40). Fixed and re-verified.
2. PowerShell-based window/input engine raced between processes and could
   hang; replaced with in-process Win32 `ctypes` (no compile, no race).
3. Test harness printed unrelated clipboard contents once. Harness removed;
   the product path no longer uses the clipboard (`KEYEVENTF_UNICODE`).
   Rotation of the exposed keys is an owner action.

## Not run / not applicable

- Tauri in-shell agent controls (not implemented; see final report).
- Mobile/iOS tests (no native app in this mission).
- WhatsApp end-to-end send test (would require sending a real message;
  not performed).

## Reproduce

```powershell
# backend (from repo root, WSL)
wsl -e bash -lc "cd apps/api && set -a && . <(tr -d '\r' < ../../.env) && set +a && .venv/bin/python -m pytest -q"
# frontend
cd apps/web; npm run typecheck; npm test; npm run build
# agent windows capabilities (owner machine)
py -3 apps/local-agent/nexora_agent.py --config apps/local-agent/agent_config.json --once
```
