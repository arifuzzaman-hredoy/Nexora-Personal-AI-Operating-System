# NEXORA — Phase 6 Desktop Application (Windows)

**Date:** 2026-12-09 · **Status:** `PARTIALLY COMPLETE` — scaffold + compile + debug build verified; installer/signing/GUI launch `NOT VERIFIED`

## Evaluation (from audit)

| Option | RAM/binary | Code reuse | Verdict |
|---|---|---|---|
| **Tauri v2 (chosen)** | ~13 MB debug exe; WebView2 shared | 100% (wraps web app) | ✅ lowest cost on a 15 GB host |
| Electron | ~150 MB+ bundled Chromium | 100% | ❌ duplicates a browser we ship |
| Native WinUI rewrite | small | 0% (second UI) | ❌ drift guaranteed |

## Implemented (`apps/desktop-tauri/`)

- `src-tauri/Cargo.toml` (tauri 2, serde), `build.rs`, `src/main.rs` — deliberately boring:
  one window, **zero custom commands**.
- `tauri.conf.json` — window 1320×860 (min 900×600), loads the central backend origin
  (`http://localhost:3000` dev), CSP allowlist limited to that origin, NSIS bundle target.
- `capabilities/default.json` — `core:default` for `main` window only. **No fs/shell/http/dialog/notification permissions.**
- `web-dist/index.html` placeholder for packaging checks (real UI comes from the backend URL).
- Generated `icons/icon.ico` + `icon.png` (256² PNG-in-ICO, NEXORA mark).
- README with build instructions + update/security strategy.

## Verified on this machine (2026-12-09)

- Rust toolchain: cargo/rustc 1.99.1 present.
- `cargo check` → **PASS** (exit 0). First run failed only on missing `icon.ico`; fixed by generating icons, re-run clean.
- `cargo build` (debug) → **PASS** in 3m06s → `target/debug/nexora-desktop.exe` (13,015,552 bytes).
- `Cargo.lock` committed for reproducible builds; `target/` gitignored.

## Not verified (explicit)

- GUI launch against a running backend (window opens, login renders) — needs a desktop session run.
- NSIS installer (`cargo tauri build` needs the Tauri CLI: `cargo install tauri-cli --locked`).
- Code signing / auto-update — intentionally unwired; never ship unsigned auto-updates.
- Production origin: point `url` + CSP at the deployed HTTPS origin before packaging.

## Security posture

All data, memory, permissions and approvals stay server-side; the shell stores nothing
and exposes no computer-access surface (Phase 5 computer control remains the only,
allowlisted path — desktop adds none). Session handling is the backend cookie flow
(same CSRF/reauth rules). Background work = backend scheduler; native toast notifications
for approvals are a future addition behind the existing notification preferences
(opt-in channels already modelled server-side).

## Next steps for the owner (optional)

```powershell
cd apps/desktop-tauri/src-tauri
cargo install tauri-cli --locked   # once
cargo tauri build                  # produces NSIS installer under target/release/bundle
```
