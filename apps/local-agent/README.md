# NEXORA Windows Local Agent

Lightweight executor that lets NEXORA act on the owner's Windows machine.
Runs as a plain Python process, makes **outbound** HTTPS calls for the cloud
task queue, and exposes a **loopback-only** bridge on `127.0.0.1:8765` for the
owner's own desktop browser (safe PC actions + Edge Neural TTS). No other
inbound port is opened.

## Setup (owner, once)

1. In NEXORA web: **Settings → Integrations** (or `POST /api/v1/computer/agent/pair`
   with a session) → pair a device. Copy the one-time `agent_token` and
   `device_id` from the response.
2. Copy `agent_config.example.json` to `agent_config.json` in this folder and
   fill in the token, device id and the folders the agent may touch
   (`allowed_roots`). `agent_config.json` is gitignored.
3. Install the browser-automation dependency (free, pure Python):
   `py -3 -m pip install websocket-client edge-tts` (`edge-tts` powers local
   Edge Neural speech; without it the bridge advertises `tts: false` and the web
   falls back to cloud TTS).
4. Start it:

   ```powershell
   py -3 nexora_agent.py --config agent_config.json
   ```

   Use `--once` for a single poll cycle, `--log <file>` to append output to a
   log file, `--interval` to change the idle poll interval. Only one instance
   can run per install (OS lock file `agent.lock`); a second exits with code 3.

## Standalone `nexora-agent.exe` (optional)

Package the agent as a single background executable (no Python install needed
on the target machine; Edge TTS included):

```powershell
pwsh -File .\build_exe.ps1
# -> dist\nexora-agent.exe (+ repo dist\windows\ copy and the Tauri sidecar)
```

The exe still reads its paired `agent_config.json` from the folder it runs in
(when frozen, the default config path is next to the `.exe`; pass `--config`
to override). Nothing secret is baked into the binary. The NEXORA desktop
shell (`apps/desktop-tauri`) bundles this exe as its sidecar and starts it on
launch; `install_autostart.ps1 -Enable` prefers the exe (same folder, agent
`dist\`, or repo `dist\windows\`) over `pythonw`, falling back to `pythonw`
when no exe has been built.

## Localhost bridge (`127.0.0.1:8765`)

The paired agent hosts a thread-safe loopback server so the owner's desktop
browser can execute four safe actions and Edge Neural TTS without a
Vercel → Render → Neon round-trip:

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | `{ ok, device, version, tts, capabilities }` |
| `POST /execute` | `open_app`, `open_url`, `youtube_search`, `whatsapp_message` |
| `POST /tts` | streamed MP3 (`bn-BD-NabanitaNeural`/`PradeepNeural`, `en-US-AriaNeural`/`GuyNeural`) |

Guardrails:

- Binds to `127.0.0.1` only; rejects non-loopback `Host` headers (DNS
  rebinding) and any `Origin` other than `https://nexora.oxytumzone.com` or
  `http://localhost:3000`.
- Filesystem, terminal, raw-input, screen and every L4/L5 capability are not
  reachable through the bridge. WhatsApp sends require `confirm: true`.
- Slow native work (WhatsApp focus/type/send, Store-app launch) runs in a
  worker thread; the HTTP response returns immediately.
- Optional shared secret: set `"bridge_secret"` in `agent_config.json`, then
  once in the web console run
  `localStorage.setItem("nexora-bridge-secret", "<the same value>")`.
  Requests without the matching `X-Nexora-Bridge-Secret` are rejected.
- `bridge_enabled` defaults to `true`; set it to `false` to keep the cloud-only
  path. `bridge_port` defaults to `8765`.

Repo root has a one-click launcher for all three processes:

```powershell
pwsh -File .\start_nexora_local.ps1
```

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
