# Universal Computer Control Report (Mission 15)

**Date:** 2026-12-09 · **Releases:** `91d24c0` (feature), `5a66044` (migration-model
alignment), `627cab6` (approval-ID fix), this release (agent process fix + report).
**Production:** `https://nexora.oxytumzone.com` · Neon migration head
`0008_computer_agent` · **Spend $0.00**.

Status legend: **Implemented** · **Unit tested** · **Integration tested** ·
**Verified on real Windows** · **Production deployed** · **Owner action required**.

## 1. Architecture

The cloud API on Vercel cannot touch the owner's PC, so all local execution runs
in a Windows Local Agent and the cloud only records, authorizes and dispatches
typed tasks. Full diagram in `docs/COMPUTER_CONTROL_ARCHITECTURE.md`. Agent
communication is outbound HTTPS only (heartbeat / atomic poll / result) because
Vercel serverless cannot hold WebSocket connections.

## 2. Local Agent implementation

`apps/local-agent/nexora_agent.py` (stdlib-only Python; runs natively on
Windows 11, also usable under WSL for development):

- Pair-once device token (`nxra_…`, stored server-side only as SHA-256).
- Heartbeat → poll → local validation → execute → structured result.
- Pause/resume and revocation honoured on every call.
- Detached GUI spawning (no inherited pipes), timeouts, output clipping.
- Local console log per task id; no background recording, no screenshots.

## 3. Supported capabilities (typed, allowlisted)

`system.info` · `app.open` · `app.list` · `app.close` (L2) · `browser.open` ·
`fs.list` · `fs.search` · `fs.read` · `fs.mkdir` · `fs.copy` · `fs.write` (L2) ·
`fs.rename` (L2) · `fs.move` (L2) · `fs.delete` (L3) · `docker.ps` ·
`git.status` · `comm.whatsapp_draft` (L2) · `terminal.run` (L2, prefix allowlist).

Application allowlist: Chrome, Edge, Firefox, VS Code, Notepad, WhatsApp,
Explorer, Windows Terminal, Docker Desktop, PowerShell.

## 4. Supported Windows operations (real, verified)

- Hardware/OS report via PowerShell CIM: CPU, cores/threads, RAM total/free,
  GPU, disks, uptime.
- Launch/close real applications (graceful `CloseMainWindow`), list running
  windowed apps.
- File operations confined to owner-configured roots.
- Docker and Git inspection through fixed commands.

## 5. Approval lifecycle

`pending_approval → queued → executing → completed | failed`, with terminal
`rejected`, `expired`, `cancelled`; Level 1 queues directly, Level 2 needs
explicit approval (web UI or Telegram `approve [id]`), Level 3 is refused on
chat surfaces. Exactly-once claim (`FOR UPDATE SKIP LOCKED`), result accepted
only from `executing`, so retries/replays cannot execute twice.

## 6. Telegram integration

Normal commands flow through the same orchestrator. `approve` with exactly one
pending Level-2 task queues it; ambiguity lists full task IDs; Level 3 replies
that web/desktop re-authentication is required. Phone round-trip remains
**owner action required** (account linking).

## 7. Voice integration

Voice is an input modality in the same chat/orchestrator, so spoken requests use
the identical tools and permissions (`computer.*`). No separate voice path was
added; stronger confirmation for sensitive actions applies unchanged.
**Not verified**: real microphone → computer-command round trip.

## 8. Security model

Pairing is session+CSRF protected; tokens stored hashed; revocation immediate;
no inbound port; local re-validation of capability, allowlist and path
confinement; protected folders refused; audit log records pairing, approvals,
denials and results. No UAC bypass, no persistence, no credential access, no
recursive deletion, no stealth behaviour.

## 9. Performance and resource usage

The agent is a single stdlib Python process, idle at ~10 s poll intervals
(one small HTTPS call per poll, no task → no work). Typical task execution is
sub-second to a few seconds (hardware query ~1–2 s). No containers, no extra
services, no continuous capture. Task dispatch adds one indexed insert to the
existing Neon database.

## 10. Tests

- `apps/api/tests/integration/test_computer_agent.py` — **18 tests**
  (pairing/hash-only storage, bearer auth + revocation, Level-1 end-to-end,
  concurrent claim-once, idempotency key, Level-2 approve→execute, Level-3
  denial, reject/cancel, expiry sweep, pause, unknown capability, cross-owner
  isolation, Telegram approvals incl. ambiguity and Level-3 refusal, AI tools
  status/offline/queue). **Integration tested** ✅
- Route-security matrix extended to account for bearer-authenticated agent
  routes (with dedicated auth tests). ✅
- Full backend suite: **1,529 passed / 0 failed / 0 skipped** (CI green).
- Frontend: typecheck ✅ · 19/19 ✅ · production build ✅.
- Windows capability harness (native Python 3.14 on Windows 11): hardware
  report, Notepad launch + close, file CRUD, confinement refusals, allowlist
  refusals, Docker inspection — **Verified on real Windows** ✅ (one real bug
  found and fixed: PowerShell pipe continuation).

## 11. Actual Windows verification (production end-to-end)

Native Windows agent ↔ deployed cloud API:

| Check | Result |
|---|---|
| Pair device on production | PASS |
| `system.info` → real hardware | PASS — AMD Ryzen 5 7430U, 6C/12T, **13.84 GB RAM**, AMD Radeon GPU |
| `app.open notepad` → real process | PASS (process count ≥ 1, then closed) |
| `fs.mkdir` inside allowed root | PASS (folder created) |
| `fs.write` Level-2 lifecycle | PASS — `pending_approval` → owner approve → executed, file exists |
| Blocked shell command | PASS — agent refused locally (`PERMISSION_DENIED`) |
| Path outside allowed roots | PASS — refused |
| Queue drained, no duplicate execution | PASS |
| Revoked device rejected | PASS (401) |
| Cleanup | PASS — verification devices revoked, tasks cancelled |

One FAIL in the second run was a harness artifact (a stale paired device from
the crashed first run received the first task); hardware info had already passed
in run 1, and the stale device was revoked afterwards.

## 12. Build and deployment status

API `0008` deployed to Vercel (`Ready`) and migration applied to Neon (readiness
`ready=true`, head `0008`). Desktop shell unchanged. The agent is a standalone
script (no installer yet). CI green on release commits.

## 13. Remaining limitations (honest)

- WhatsApp: opens a prefilled draft; the owner presses send. Automated send +
  delivery verification not implemented (UI-automation fragility, unverified).
- Browser: URL opening only; tab-level click/type automation not implemented.
- Windows UI Automation (focus/switch/minimize windows) not implemented; app
  open/close/list are.
- Level-3 approvals have no API execution path yet (deliberately conservative);
  the deletion capability exists but cannot currently be approved from any
  surface without a future reauth-confirmation endpoint.
- Agent is not yet embedded/auto-started by the Tauri desktop app.
- Voice → computer command not verified end-to-end.
- Telegram phone round-trip requires the owner's client.

## 14. Owner setup instructions

1. In NEXORA web → Computer Control (or `POST /api/v1/computer/agent/pair`),
   pair an agent and copy the one-time token + device id.
2. On the Windows machine: copy `apps/local-agent/agent_config.example.json` to
   `agent_config.json`, fill token/device id and `allowed_roots` (folders the
   agent may touch).
3. Run: `py -3 nexora_agent.py --config agent_config.json`
   (add `--once` to test a single cycle).
4. Ask NEXORA: “Open YouTube”, “Check my computer RAM”, or approve a Level-2
   task from Computer Control / Telegram (`approve <id>`).
5. Pause or revoke the device any time in Computer Control.
