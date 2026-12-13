# MISSION 21 — DESKTOP (TAURI v2)

**Status:** PARTIAL — audit only, no desktop code changed
**Date:** 2026-12-10
**No commit, push or deploy.**

---

## 1. Objective

Audit the Tauri shell for shipping readiness and record the exact gaps. Because the
shell is a thin wrapper around the deployed web app and no Rust toolchain/installer
work was requested in this pass, no desktop source was modified.

---

## 2. Audit findings

| Area | State |
|---|---|
| Shell | `tauri::Builder::default().run(...)`; **zero custom commands/plugins**. |
| Window | 1320×860 (min 900×600), loads `https://nexora.oxytumzone.com`. |
| CSP | Production origin + localhost; allows `unsafe-inline` and `unsafe-eval`. |
| Capabilities | `core:default` for `main` only; no fs/shell/http/dialog/notification. |
| Bundle | NSIS only; **no installer was built**. |
| Artifact | `src-tauri/target/debug/nexora-desktop.exe` (≈13 MB) exists. |
| Signing | None. |
| Updater | None (no plugin, endpoint or signing key). |
| Notifications | No native notification plugin; approvals only appear in-app. |
| Lifecycle | No tray, close-to-tray, single-instance, window-state or autostart. |
| Deep links | None. |
| Dev/prod | `devUrl=localhost:3000` is effectively ignored because the window has an
  absolute production `url`; `tauri dev` hits production. |
| Tests/CI | No Rust tests; CI has no `cargo check`/build job. |

Security upside: the minimal plugin surface means the shell cannot read arbitrary
files or run shell commands. The main residual risk is the permissive CSP inherited
from the remote app and the absence of a signed update path.

---

## 3. What was verified

- Configuration, capabilities, `Cargo.toml`, placeholder `web-dist` and the existing
  debug binary were inspected.
- No build was executed in this pass (no new artifact claimed).
- Documentation `docs/PHASE6_DESKTOP_APPLICATION.md` correctly self-describes as
  partially complete; `docs/DESKTOP_BUILD.md` describes the debug build.

---

## 4. Limitations / owner actions

1. Produce and verify an **NSIS installer** (`cargo tauri build`), then document
   SmartScreen behavior.
2. Add **code signing** before distribution.
3. Add the **Tauri updater** with signature verification and a release channel;
   never auto-update unsigned binaries.
4. Add **native notifications** for approvals/urgent events, and decide on tray /
   close-to-tray behavior explicitly.
5. Add **single-instance** and **window-state** plugins; split dev/prod config so
   `tauri dev` uses localhost.
6. Add a `cargo check`/build job to CI.
7. Consider tightening CSP (`unsafe-eval` is usually avoidable; `unsafe-inline`
   may be required by the Next.js payload).

No desktop capability is claimed beyond the existing debug binary.

---

## 5. Files inspected

- `apps/desktop-tauri/src-tauri/src/main.rs`
- `apps/desktop-tauri/src-tauri/tauri.conf.json`
- `apps/desktop-tauri/src-tauri/capabilities/default.json`
- `apps/desktop-tauri/src-tauri/Cargo.toml`
- `apps/desktop-tauri/web-dist/index.html`
- `docs/DESKTOP_BUILD.md`, `docs/PHASE6_DESKTOP_APPLICATION.md`
