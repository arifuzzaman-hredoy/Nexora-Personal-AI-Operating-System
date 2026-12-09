# Computer Control Architecture (Mission 15)

**Date:** 2026-12-09 · **Status:** implemented & tested (see
`docs/UNIVERSAL_COMPUTER_CONTROL_REPORT.md` for evidence).

## The hard constraint

The NEXORA cloud API runs on Vercel and **cannot touch the owner's Windows
machine**. Any architecture where the cloud "opens YouTube" directly is a
simulation. Therefore all local operations execute in a **Windows Local
Agent** that runs on the owner's computer and talks to the cloud over
outbound HTTPS only.

```text
OWNER (Telegram / Web / Desktop / Voice)
        │
        ▼
NEXORA CLOUD API (FastAPI on Vercel)
  ├─ AI orchestrator → intent → typed tools (computer.*)
  ├─ permission engine (levels 1–3) + approvals + audit
  └─ durable task queue  computer.agent_tasks
        ▲                    │
        │ outbound HTTPS     │ (agent polls; no inbound port)
        │ Bearer device token│
        ▼                    ▼
WINDOWS LOCAL AGENT (apps/local-agent, stdlib Python)
  └─ validates capability locally → executes → structured result
```

## Why polling instead of WebSocket

Vercel serverless functions cannot hold long-lived WebSocket connections.
The agent therefore uses short outbound HTTPS calls (heartbeat / atomic poll /
result) against the same REST API. Poll interval defaults to 10 s; the
`computer.system_info` tool waits up to 35 s for a result so chat answers
feel synchronous.

## Components

| Component | Location | Responsibility |
|---|---|---|
| Capability catalogue | `apps/api/app/modules/computer/agent_policy.py` | Levels (1 direct, 2 confirm, 3 high-impact), app/terminal allowlists |
| Task ledger | `apps/api/app/modules/computer/models.py` (`AgentTask`) + migration `0008` | Durable lifecycle, idempotency, expiry, attempts |
| Owner API | `apps/api/app/api/v1/computer_agent.py` | Pair device, create/approve/reject/cancel tasks, list |
| Agent API | same module (`agent_router`) | Bearer-token heartbeat, atomic claim, result |
| Orchestrator tools | `apps/api/app/ai/tools/agent_tools.py` | `computer.agent_status` (L0), `computer.system_info` (L1), `computer.open_app` (L1), `computer.agent_task` (L2 proposal) |
| Telegram approval | `apps/api/app/modules/integrations/telegram_service.py` | `approve` / `approve <id>` executes one unambiguous Level-2 task; Level 3 stays web-only |
| Windows agent | `apps/local-agent/nexora_agent.py` | Executes capabilities with native Windows facilities, confined paths |

## Security model

- **Pairing:** owner-authenticated, CSRF-protected. The token (`nxra_…`) is
  shown once; only its SHA-256 is stored (`core.devices.agent_token_hash`,
  unique index). Revocation invalidates immediately; pause stops dispatch.
- **No inbound surface:** the agent never listens on a port; there is no
  remote shell endpoint.
- **Local validation:** the agent refuses unknown capabilities, non-allowlisted
  applications/commands, paths outside `allowed_roots`, protected system
  folders and `.git/.venv/node_modules` even if the server asks.
- **Approval gates:** Level 2/3 capabilities become `pending_approval` tasks;
  Level 3 cannot be approved from the AI/Telegram surface at all (403).
- **Exactly-once claim:** `UPDATE … WHERE id = (SELECT … FOR UPDATE SKIP
  LOCKED)`; result submission only from `executing`, so retries/replays never
  execute twice.
- **Audit:** pairing, creation, approval, denial, and results are recorded in
  the hash-chained audit log.

## Lifecycle states

`pending_approval → queued → executing → completed | failed`, with terminal
`rejected`, `expired`, `cancelled`. Expired queued tasks are swept on poll.

## Deliberate limits (documented, not hidden)

- WhatsApp: opens a prefilled draft (`whatsapp://send?text=…`); the owner
  sends it. Fully automated sending/verification would require fragile UI
  automation and is not claimed.
- Browser: opening URLs is supported; tab-level automation (click/type) is
  not implemented in this release.
- Recursive folder deletion, UAC bypass, credential extraction, background
  screen capture: not implemented by design.
