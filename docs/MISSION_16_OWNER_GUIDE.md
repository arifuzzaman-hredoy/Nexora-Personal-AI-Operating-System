# Mission 16 Owner Guide

How to run, pair, enable, stop and troubleshoot the NEXORA Windows Local Agent.
No step below is performed automatically for you, and nothing is hidden:
every component is a normal user-level process or Startup shortcut.

## 1. Install / run the agent

Requirements: Windows 11 with Python 3.10+ (`py -3 --version`).

```powershell
cd "G:\My Skill Learn Plan\Technology\FDE\apps\local-agent"
py -3 nexora_agent.py --config agent_config.json
```

`--once` runs one poll cycle and exits (useful for testing).
The agent only makes outbound HTTPS calls; it never opens a port.

## 2. Pair the device

1. Sign in to NEXORA web → **Computer Control** (or call
   `POST /api/v1/computer/agent/pair` with your session).
2. Copy the one-time token (`nxra_…`) and device id shown once.
3. Create `agent_config.json` from `agent_config.example.json`:

```json
{
  "api_base": "https://nexora.oxytumzone.com",
  "agent_token": "nxra_...",
  "device_id": "...",
  "allowed_roots": ["C:\\Users\\USER\\Documents", "G:\\My Skill Learn Plan"]
}
```

The token is stored only on your machine (file is gitignored) and hashed on
the server. Never paste it into chat or commit it.

## 3. Configure allowed directories

`allowed_roots` = the ONLY folders file operations may touch. Protected
system folders and `.git/.venv/node_modules` are always refused regardless.

## 4. Enable / disable autostart (optional, default OFF)

```powershell
.\install_autostart.ps1 -Status    # what is configured/running now
.\install_autostart.ps1 -Enable    # adds a visible Startup shortcut
.\install_autostart.ps1 -Disable   # removes it
```

It uses `pythonw` (no console) and requires `agent_config.json` to exist.
There is no registry/service persistence to undo.

## 5. Approvals

- **Level 1** (open app, open URL, system info, window focus, screenshot
  metadata): runs when you ask.
- **Level 2** (type text, key combos, close app, file write/rename/move,
  allowlisted terminal, WhatsApp draft): NEXORA shows the exact operation and
  waits. Approve in **Computer Control** (or Telegram `approve <id>` when
  exactly one is pending).
- **Level 3** (file delete, etc.): requires your password in the approval
  dialog (fresh single-use re-authentication). Telegram cannot approve these.

Every task is recorded with its result in the task history and the audit log.

## 6. Browser interaction

Opening any http(s) URL is supported (`browser.open`). Deeper interaction
(clicking, typing into pages, tabs) is **not implemented** in this build;
Playwright-based automation would need a runtime install and is documented as
a limitation, not silently faked.

## 7. Stop automation / emergency stop

- Click the red **Stop** (emergency stop) on Computer Control: pauses
  autonomy and stops NEXORA-launched processes.
- Pause the agent device (Computer Control → Pause): no new tasks are claimed.
- Stop the agent process (Ctrl+C in its console, or Task Manager →
  `python/pythonw` running `nexora_agent.py`).

Cancellation is honoured between steps; an action already sent to Windows
completes but nothing further is dispatched.

## 8. Revoke the device

Computer Control → device → **Revoke** (or
`POST /api/v1/devices/{id}/revoke`). The bearer token stops working
immediately; the agent sees 401 and idles.

## 9. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `Missing config` | Create `agent_config.json` (step 2). |
| `HTTP 401` | Token revoked/invalid — pair again and replace the token. |
| `agent is paused` | Resume the device in Computer Control. |
| `AGENT_OFFLINE` in chat | The agent process is not running (start it, check `-Status`). |
| No tasks claimed | Device must be unpaused/unrevoked; poll happens every ~10 s. |
| Window focus fails | Windows foreground lock; retry once. Console windows hosted by Terminal cannot be targeted. |
| `Path is outside the agent's allowed directories` | Add the folder to `allowed_roots` or use an allowed path. |

## 10. Rotate exposed credentials (owner action)

During testing, a harness printed part of your local `.env` (Cloudinary keys).
Rotate any keys that appeared there in their provider consoles, update `.env`,
and never share the new values in chat. Also still pending from earlier
missions: Telegram bot token, Neon password, Groq/OpenRouter keys.
