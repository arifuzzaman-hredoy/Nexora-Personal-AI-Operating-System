# NEXORA Windows Local Agent

Lightweight executor that lets NEXORA act on the owner's Windows machine.
Runs as a plain Python process (stdlib only, Python 3.10+), makes **outbound**
HTTPS calls only, and never opens an inbound port.

## Setup (owner, once)

1. In NEXORA web: **Settings → Integrations** (or `POST /api/v1/computer/agent/pair`
   with a session) → pair a device. Copy the one-time `agent_token` and
   `device_id` from the response.
2. Copy `agent_config.example.json` to `agent_config.json` in this folder and
   fill in the token, device id and the folders the agent may touch
   (`allowed_roots`). `agent_config.json` is gitignored.
3. Start it:

   ```powershell
   py -3 nexora_agent.py --config agent_config.json
   ```

   Use `--once` for a single poll cycle (useful for testing).

## What the agent will and will not do

- Fixed application allowlist (Chrome/Edge/Firefox/VS Code/Notepad/WhatsApp/
  Explorer/Terminal/Docker Desktop/PowerShell) — no arbitrary executables.
- File operations are confined to `allowed_roots`; protected system folders
  and `.git/.venv/node_modules` are always refused.
- Deletions, messaging drafts, file writes and window closing require the
  owner's approval in NEXORA before the task is ever queued.
- Recursive folder deletion, UAC bypass, credential access, background
  recording and stealth persistence are not implemented by design.
- Pause or revoke the device any time in NEXORA web (Settings → Devices).
  Revocation invalidates the token immediately.

## Privacy

The agent reports structured results only (system specs, paths, command
output of allowlisted read-only commands). It does not capture screenshots,
keystrokes, or microphone input.
