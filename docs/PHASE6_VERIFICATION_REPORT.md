# NEXORA — Phase 6 Verification Report

**Date:** 2026-12-09 · **Branch:** `main` · Commits: `6d70649` · `d6190c9` · `4a9ae4a` · `55c7e10`

Mock and live results are reported **separately** throughout. No live third-party
integration was verified in Phase 6 because no third-party credentials exist;
every such row below says so plainly.

## Automated verification (executed on this machine)

| Check | Command | Result |
|---|---|---|
| Backend tests | `cd apps/api && .venv/bin/python -m pytest -q` (WSL, real PG `nexora_test`) | **1412 collected, exit 0** (1354 baseline + Phase 6 packs incl. parametrized route-security over all new routes) |
| Phase 6 platform tests | `pytest tests/integration/test_phase6_platform.py` | **PASS** (free-only config/registry blocking, devices, notifications quiet/dedup/delivery, Telegram link flow + fail-closed webhook, voice fake-labelled, readiness/metrics gating, benchmark `NOT_VERIFIED` without key) |
| Lint | `.venv/bin/ruff check app tests alembic` | **clean** |
| Types | `.venv/bin/mypy app` | **clean (136 files)** |
| Migrations | `.venv/bin/alembic upgrade head` + `alembic check` (dev + test DBs) | **`0006_phase6_platform` applied; no drift** |
| OpenAPI | `python scripts/export_openapi.py` + `--check` | **re-exported; up to date** |
| Memory eval | `python scripts/eval_memory.py` | **PASS** (precision/recall/MRR thresholds met; sensitive/cross-domain leaks 0; flags all true) |
| Frontend typecheck | `npm run typecheck` | **clean** |
| Frontend tests | `npm test` | **19 passed, 0 failed** (13 prior + 6 Phase 6) |
| Frontend build | `npm run build` | **clean** — routes incl. `/ai-models`, `/devices`, `/observability`, `/offline`, `/manifest.webmanifest` |
| Desktop compile | `cargo check` + `cargo build` (`apps/desktop-tauri/src-tauri`) | **PASS** — `nexora-desktop.exe` 13,015,552 bytes (debug) |
| Backup drill | `scripts/backup_postgres.py` → decrypt → `pg_restore --list` | **PASS (archive)** — 939 TOC entries, SHA-256 manifest match; full restore `BLOCKED` (CREATEDB) |
| Docs | `python scripts/verify_docs.py` | **OK** (run after docs commit; see git history) |

## Live smoke (restarted servers, new code)

Restarted API (killed stale 7h-old process; WSL `uvicorn` on 8000) + web production
(`npm run start` on 3000). Observed:

```text
GET  /api/v1/system/readiness  -> ready=true, migration 0006 == head, free_only=true, neon=false
GET  /api/v1/system/health     -> ok (PostgreSQL 18.7, pgvector v0.8.1)
GET  /login                    -> 200
GET  /manifest.webmanifest     -> 200
POST /api/v1/auth/login        -> 200 (owner session via web proxy; pre-existing temp password)
GET  /api/v1/auth/session      -> authenticated owner@nexora.app
GET  /dashboard /ai-models /devices /observability /chat /offline /sw.js -> 200
GET  /api/v1/ai/free-policy    -> 200   GET /api/v1/devices -> 200
GET  /api/v1/voice/status      -> 200 (browser_web_speech=true, live_verified=false, honest)
```

## Final integration matrix (mock vs live)

| # | Test area | Mock/unit | Live |
|---|---|---|---|
| 1 | Web login | tests PASS | **PASS** (above) |
| 2 | Desktop login | shell loads web origin (config) | `NOT VERIFIED` (no GUI launch run) |
| 3 | Mobile auth | PWA same backend; tests PASS | Install on device `NOT VERIFIED` |
| 4 | Telegram auth | link flow + refusal tests PASS | `BLOCKED` (no token/webhook) |
| 5 | AI conversation | fake-provider suite PASS | `NOT VERIFIED` (no key) |
| 6 | Free model selection | registry unit tests PASS | `NOT VERIFIED` (no verified model) |
| 7 | Free fallback | chain ordering tests PASS | `NOT VERIFIED` |
| 8 | Paid blocking | exploding-provider + guard tests PASS | **PASS** (structural: fake is the only routable model and paid routes are never called) |
| 9 | Memory retrieval | eval PASS | local PASS (no live embeddings) |
| 10 | Academic / life domains | Phase 4 suite PASS | local PASS |
| 11 | Productivity workflow | Phase 4/5 suites PASS | local PASS |
| 12 | Project monitoring | Phase 5 templates PASS | local PASS |
| 13 | Browser automation | mock PASS | `NOT VERIFIED` (Playwright absent) |
| 14 | Account integrations | mock PASS | `BLOCKED` (credentials) |
| 15 | Neon connection | config-ready | `BLOCKED` (owner sign-in) |
| 16 | DB migrations | 0006 applied both DBs PASS | local PASS; Neon `NOT VERIFIED` |
| 17 | Workflow approval | suites PASS | local PASS |
| 18 | Scheduled execution | scheduler tests PASS | local PASS (worker off by default) |
| 19 | Notifications | prefs/quiet/delivery tests PASS | in-app PASS; external `BLOCKED` (unconfigured) |
| 20 | Voice | fake-labelled tests PASS | mic/STT/TTS live `NOT VERIFIED` |
| 21 | Cross-device sync | devices API tests PASS | web PASS; other surfaces per above |
| 22 | Security enforcement | route-security + suites PASS | local PASS |
| 23 | Emergency stop | Phase 5 suites PASS | local PASS (incl. Telegram `/pause` path tested) |
| 24 | Backup/recovery | encrypted backup + archive verify PASS | full restore `BLOCKED` (CREATEDB) |

## Honesty statement

Phase 6 is **`PARTIALLY COMPLETE`**: all locally-buildable scope is implemented and
verified above; every live-third-party row is blocked on a named human-only step
(sign-in, key entry in the secure UI, bot token + public webhook, package install,
DB admin grant, or a production host decision). No paid service was used, no account
was entered by the agent, and no secret was requested in chat.
