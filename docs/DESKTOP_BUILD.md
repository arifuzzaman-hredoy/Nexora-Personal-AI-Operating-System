# Windows Desktop Build — Tauri Shell

**Date:** 2026-12-09 · **App:** NEXORA 0.1.0 (`app.nexora.desktop`), Tauri v2.

## What it is

A deliberately thin shell (`apps/desktop-tauri/src-tauri/src/main.rs` — no
custom commands, no fs/shell/http capabilities, `core:default` only for the
main window). The window loads the deployed web app
(`https://nexora.oxytumzone.com`; `devUrl` remains `http://localhost:3000`
for `tauri dev`). Authentication/session/CSRF/reauth are the backend's —
the shell stores no credentials and no user data (WebView cookie store only).
There is no hidden startup, background monitoring, or microphone access.
Notifications inside the shell are the web app's in-app notification center;
native OS toasts are a documented future addition behind the same approval
policy.

## Configuration verified (this mission)

- `tauri.conf.json`: production window URL + CSP allowlist extended to the
  production origin (previously localhost-only).
- `capabilities/default.json`: main window only, `core:default` — no
  filesystem, shell, dialog, notification or microphone permissions.
- `web-dist/index.html`: packaging placeholder only (real UI is remote).

## Build evidence

- **Debug build verified 2026-12-09** on this Windows host:
  `cargo build` in `apps/desktop-tauri/src-tauri` →
  `target/debug/nexora-desktop.exe` (13,015,552 bytes, compiled with the
  production-origin config). The GUI was not launched during the automated
  session (would open a window on the owner's desktop).
- Prerequisites present: Windows `cargo` 1.99.1, WebView2 runtime (Windows 11).

## Release build (owner-run, unsigned until signing exists)

```powershell
cd apps/desktop-tauri/src-tauri
cargo install tauri-cli --locked   # once
cargo tauri build                  # release exe + NSIS installer (bundle.targets: nsis)
```

- Output: `target/release/` (exe + `target/release/bundle/nsis/*.exe`).
- **Signing:** no code-signing certificate is available to this project;
  builds are unsigned (SmartScreen warnings expected). To sign later:
  purchase an OV/EV certificate, set `bundle.windows.certificateThumbprint`
  (and timestamp server) in `tauri.conf.json`, rebuild. Never commit
  certificates, passwords, or key files.
- Resource note: first cold release build downloads/compiles all crates
  (10–30 min). The committed `target/` cache on the dev machine makes
  incremental builds fast; CI does not build the desktop app.

## Lifecycle / offline behaviour

Closing the window ends the WebView session view only (server sessions
remain governed by backend TTLs). Offline, the loaded web app shows its PWA
offline shell and honest API-unreachable states; reconnecting resumes the
same server-side data — no local queue exists to reconcile.
