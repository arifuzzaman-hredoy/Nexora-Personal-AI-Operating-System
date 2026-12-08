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

Prerequisites: Rust (cargo), Microsoft C++ Build Tools, WebView2 runtime (preinstalled on Windows 11).

```powershell
cd apps/desktop-tauri/src-tauri
cargo check            # type/compile check (downloads crates on first run)
cargo tauri build      # requires the Tauri CLI: cargo install tauri-cli --locked
```

Status: scaffold committed in Phase 6. A verified `.exe`/NSIS installer is recorded in `docs/PHASE6_DESKTOP_APPLICATION.md` only after a successful local build on this machine (no claimed binary without evidence).

> Resource note: first `cargo check/build` downloads several hundred MB of crates and compiles Tauri — run it while the machine is otherwise idle, expect 10–30 minutes cold.
