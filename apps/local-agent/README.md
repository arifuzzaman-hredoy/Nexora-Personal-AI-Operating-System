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
3. Install the browser-automation dependency (free, pure Python):
   `py -3 -m pip install websocket-client`
4. Start it:

   ```powershell
   py -3 nexora_agent.py --config agent_config.json
   ```

   Use `--once` for a single poll cycle, `--log <file>` to append output to a
   log file, `--interval` to change the idle poll interval. Only one instance
   can run per install (OS lock file `agent.lock`); a second exits with code 3.

## Browser automation (Mission 17)

The agent controls your **installed Edge or Chrome** through the DevTools
protocol using a **dedicated NEXORA profile** (`%LOCALAPPDATA%\NEXORA\
browser-profile` by default; override with `browser_profile_dir` in the config).
It never reads your personal browser profile, cookies or passwords.

Ask NEXORA (web or Telegram) to "open YouTube" / "search Docker tutorials" /
"summarize this page", or use Computer Control → Browser session (start /
status / stop). Typing text, uploading files and other sensitive browser
actions always wait for your approval; Level 3 actions require re-auth.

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
