# Mission 16 Implementation Plan — Desktop Automation & Complete Approval System

**Date:** 2026-12-09 · **Baseline HEAD:** `34341a8` (verified clean, in sync)

## Current architecture (audited)

- Hybrid cloud + Windows Local Agent (Mission 15): Vercel FastAPI, durable
  `computer.agent_tasks`, bearer-token device identity (SHA-256 at rest),
  outbound-only polling, local capability validation.
- Existing capabilities: `system.info`, `app.open/list/close`, `browser.open`,
  file operations (confined), `docker.ps`, `git.status`, `terminal.run`
  (prefix allowlist), `comm.whatsapp_draft`.
- Approval lifecycle: L1 direct, L2 approve (web UI or Telegram `approve [id]`),
  L3 refused everywhere (no execution path).
- Reusable primitives: `session_service.reauth_valid()` + single-use reauth
  grant (already used by settings resume and workflow approvals).

## Existing vs missing

| Area | Exists | Missing (this mission) |
|---|---|---|
| App lifecycle | open/list/close | focus, switch, minimize/maximize/restore |
| Desktop input | — | typed text, allowlisted key combos, screenshots |
| Browser | open URL | deep interaction (click/type/tabs) |
| Approvals | L1/L2 | L3 secure execution path |
| WhatsApp | prefilled draft | contact resolution + send + verified sent-state |
| Universal commands | partially (`computer.*` tools) | `computer.open_url`, richer dispatcher |
| Autostart | — | owner-controlled enable/disable with visible status |
| Tauri controls | web Computer Control page | in-shell agent controls |
| Voice → computer | same chat pipeline | end-to-end verification |

## Security risks identified

1. Desktop input can type into any focused window → mitigate: focus only
   allowlisted, non-system processes; verify foreground window handle before
   typing; block protected processes (lsass, winlogon, csrss, services, svchost,
   System, Registry, smss, dwm).
2. Screenshots can capture secrets → capture is local-only, saved under an
   allowed root, returns metadata (path/size/dimensions), never uploads pixels.
3. L3 execution must not be a trivial confirm button → requires a fresh
   single-use reauth grant (same primitive as autonomy resume), exact proposal
   identity, expiry, and atomic state transition.
4. Autostart could become stealth persistence → default disabled, visible
   Startup-folder shortcut only, `-Status`/`-Disable` documented.
5. Browser: no cookie/profile export; Playwright deep automation requires a
   heavy runtime not installed → URL-level interaction verified, deep
   automation documented as blocked (not claimed).

## Implementation phases

1. Agent window/input/screenshot engine (PowerShell + .NET, typed, allowlisted).
2. Backend capability catalogue + L3 reauth approval endpoint + tests.
3. Universal command tools (`computer.open_url`, agent task dispatch).
4. Autostart script (`install_autostart.ps1` enable/disable/status).
5. Real Windows verification harness (Notepad type/focus/max/capture/close).
6. Full regression (backend + frontend).
7. Documentation set (plan, security, tests, owner guide, final report).

## Test strategy

- Backend: existing 18 agent tests + new L3 reauth tests + new capability level
  assertions; full suite required.
- Agent: Windows capability harness executed on the real machine (native
  Python), evidence recorded in the test report; refusals asserted
  (protected process, unknown key combo, path outside roots).
- No mocked-only claims: each Windows capability is either executed for real or
  marked UNVERIFIED.

## Rollback strategy

No production change is authorized by this mission. Locally: `git stash` or
revert of the uncommitted working tree; migration (if any) is additive and
backward compatible; the agent config file is gitignored and can be rotated by
revoking the device.
