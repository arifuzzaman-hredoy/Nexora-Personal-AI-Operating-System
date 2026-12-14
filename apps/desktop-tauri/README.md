# NEXORA Desktop (Windows, Tauri v2)

A thin, secure desktop shell around the **central** NEXORA web backend.

## Design choices (Phase 6 evaluation)

| Option | Verdict |
|---|---|
| **Tauri v2 (chosen)** | Rust + WebView2: ~3–10 MB binary, low RAM (critical on this 15 GB host), reuses 100% of the Next.js web app, minimal capability surface. |
| Electron | Rejected: bundles Chromium (~150 MB+) and duplicates a browser we already ship. |
| Native rewrite (WinUI) | Rejected: second UI codebase, guaranteed drift from web. |

## Security posture

- Main window loads **only** the configured backend origin (`http://localhost:3000` dev; change to your HTTPS origin for production + update CSP).
- Capability file grants `core:default` for the main window only — **no** fs, shell, http, dialog or notification permissions. There are no custom Tauri commands.
- No local database, no credential storage: login/session/CSRF/reauth are the backend's (same rules as the browser). System notifications for approvals arrive via the in-app notification center today; native toasts can be added later behind the existing approval policy.
- Updates: NSIS bundle via Tauri updater (not wired — add signing keys before enabling; never auto-download unsigned binaries).

## Build (Windows)

Prerequisites: Rust (cargo), Microsoft C++ Build Tools, WebView2 runtime (preinstalled on Windows 11), Node 22, Python 3 (for the agent sidecar).

```powershell
# 1. Build the Local Agent sidecar (PyInstaller --onefile --noconsole).
#    Produces apps/local-agent/dist/nexora-agent.exe, a dist/windows/ copy,
#    and the Tauri sidecar at src-tauri/binaries/nexora-agent-<triple>.exe.
pwsh -File apps/local-agent/build_exe.ps1

# 2. Build the shell + NSIS installer (Tauri CLI via npm).
cd apps/desktop-tauri
npm ci
npm run build
```

Outputs:

- `src-tauri/target/release/bundle/nsis/NEXORA_0.1.0_x64-setup.exe` — installer (also embeds `nexora-agent.exe`).
- `src-tauri/target/release/nexora-desktop.exe` — standalone shell (copy as `NEXORA.exe`).
- Convenience copies land in repo-root `dist/windows/`.

On launch the shell best-effort starts the bundled `nexora-agent.exe` sitting next to it (with a paired `agent_config.json` beside it, or under `%LOCALAPPDATA%\NEXORA`) so the loopback bridge on `127.0.0.1:8765` is up; the agent enforces its own single-instance lock. The CSP in `tauri.conf.json` allows the bridge origin for PC actions/local TTS (`connect-src`/`media-src`) and `blob:`/`data:` media/images for TTS playback and camera/screen-share captures. Microphone/camera work through WebView2's standard permission prompt (consent-gated by Windows and by the web app's Permissions-Policy); the shell grants no filesystem/shell capabilities to web content.

Status: verified locally and via the manual `windows-exe.yml` GitHub Actions workflow, which uploads `NEXORA_*_x64-setup.exe`, `NEXORA.exe` and `nexora-agent.exe` as the `nexora-windows-exe` artifact.
