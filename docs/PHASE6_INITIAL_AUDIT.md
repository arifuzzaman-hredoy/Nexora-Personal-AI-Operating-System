# NEXORA — Phase 6 Initial Audit (Stage 1)

**Date:** 2026-12-09
**Branch:** `main` · **HEAD:** `b84719a97d52fbe1bc9992e8e72155b2b5290a6b`
**Git status at audit:** clean except untracked generated `apps/api/tests/eval/report.json` (preserved, not committed).
**Recent commits:** `b84719a` docs verification · `43b64b1` approval scrubbing · `b0d917b` progress hashes · `5e26d61` Phase 3–5 final report · `ee68c3e` Phase 4+5 frontend · `3c35e9b` tests · `feca250` Phase 4+5 backend · `81ee8fc` Phase 3 finalize.
**Remotes:** none configured; no push performed (and none planned without authorization).

Status vocabulary used throughout Phase 6: `COMPLETE` / `PARTIALLY COMPLETE` /
`MOCKED` / `BLOCKED` / `NOT IMPLEMENTED` / `NOT VERIFIED` (live vs mock always separated).

---

## 1. Repository verified (independently re-inspected)

| Area | Verified state |
|---|---|
| Backend | FastAPI modular monolith, `apps/api/app` (~127 source files). Modules: `ai` (providers/planner/tools/orchestrator), `memory`, `life` (15 domains), `integrations` (9 providers), `computer`, `workflows`, `proactive`, `notifications`, `analytics`, `search`, `users`, `sessions`, `settings`, `audit`, `ai_automation`. |
| Frontend | Next.js 16.5.1 App Router, React 19.3.1, 23 app routes (dashboard, chat, memory×4, 15 life modules, integrations, computer-control, workflows, approvals, analytics, settings, login). Nav = 21 required + Chat + Memory (`components/app-shell.tsx`). |
| Database | Local WSL2 PostgreSQL **18.7** + pgvector **0.8.1**, DBs `nexora` + `nexora_test`. Alembic head `0005_life_computer_workflows`. Schemas `core`, `ai` (12 tables), `memory` (6), `life`, `integrations`, `computer`, `workflow`, `proactive`, `notifications`. |
| Tests (last recorded) | Backend **1354 passed**, frontend **13 passed**, Ruff/Mypy clean, `alembic check` no drift, OpenAPI drift OK, docs OK, memory eval PASS (precision@5=0.950, recall@10=1.000, mrr=0.956). Re-run in Stage 10. |
| Live servers at audit | API `127.0.0.1:8000` **UP** (`/system/health` ok, uptime ~6h, old process). Web `127.0.0.1:3000` **DOWN** (connection refused). Both will be restarted on new code in Stage 10. |
| Owner account | `owner@nexora.app` exists; temporary password was set + login verified end-to-end in the pre-Phase-6 session (user asked to change it in Settings → Security). No credential read from chat. |

## 2. AI provider system — verified gaps (drives Stage 3)

- Providers implemented: `openai`, `anthropic`, `openai_compatible`, `fake`
  (`app/ai/providers/registry.py` builds routes from DB rows + encrypted keys).
- **Live DB state (read-only check):** providers seeded but **disabled, no keys**:
  `openai`/`anthropic`/`openai_compatible` `is_enabled=false`, `has_key=false`;
  models table has exactly **1 row**: `fake:nexora-fake-1` (enabled, default).
  ⇒ In practice NEXORA currently runs **fake-only**. No live LLM request has ever been verified.
- Model registry (`ai.models`) has tier/cost/context/tool/vision/json flags only —
  **no free/paid classification, no hosting (local/hosted), no quotas, no latency/verification tracking**.
- Catalog (`app/ai/catalog.py`) lists only paid-vendor models (GPT-5.1, Claude 4.5) with prices unset.
- Routing (`ProviderRegistry.route`) orders by requested → default → tier distance.
  **No capability-based selection, no agent-to-model assignments, no free-only guard.**
  Budget guard exists (`AI_DAILY_BUDGET_USD=3.00`, `AI_RUN_BUDGET_USD=0.25`) but paid spend is allowed.
- **No `AI_FREE_ONLY` / paid-lock configuration exists anywhere.** `.env` has no AI keys (by design — keys live encrypted in DB).
- Embeddings: fake (384-dim) verified; OpenAI embedding adapter implemented, live `pending_credentials`. Dimension must never silently change.

**Free-provider research (official sources, 2026-12-09):**

| Provider | Official endpoint | Free access found | Phase 6 treatment |
|---|---|---|---|
| OpenRouter | `https://openrouter.ai/api/v1` | **Yes** — `:free` models listed (26 incl. `google/gemma-4-*:free`, `nvidia/nemotron-*:free`); `/api/v1/models` catalog API | Adapter via OpenAI-compatible; models `billing=free_tier` **unverified until key+test** |
| Groq | `https://api.groq.com/openai/v1` | Free tier exists (dev limits); pricing page counters; OpenAI-compatible + whisper STT/TTS | Compatible adapter; `free_tier` unverified |
| Cerebras | `https://api.cerebras.ai/v1` | OpenAI-compatible; free dev tier per docs | Compatible adapter; `free_tier` unverified |
| GitHub Models | `https://models.github.ai/inference` | Free tier with rate limits (per GitHub docs) | Compatible adapter; `free_tier` unverified |
| Hugging Face Router | `https://router.huggingface.co/v1` | Free inference credits vary | Compatible adapter; `unknown` until verified |
| Google AI Studio (Gemini) | OpenAI-compat `https://generativelanguage.googleapis.com/v1beta/openai/` | Free API tier | Compatible adapter; `free_tier` unverified |
| Ollama (local) | `http://127.0.0.1:11434/v1` | **Fully free/local**; binary **absent** on this machine | Adapter present; `free_local`; needs user install |
| OpenAI / Anthropic | vendor APIs | Paid | Adapters kept; **paid-locked under free-only** |

Web search was unavailable (HTTP 402); figures above come only from official docs fetched directly. No provider is claimed live without a key + test.

## 3. Integrations — verified state

Framework (`app/modules/integrations`): encrypted tokens (`SecretBox`, purpose `integrations`), scopes, health/sync/revoke, audit. 9 adapters: Google Calendar, Gmail, Google Drive, GitHub, LinkedIn, Cloudflare, AWS, Vercel, Telegram — **all `MOCKED`** except GitHub read-only listing (real HTTP when a token is stored). No credentials configured (`.env` integration tokens empty; DB connections none live). **No live verification for any provider.** Telegram = mock adapter only (no webhook, no bot runtime).

## 4. Computer / browser — verified state

Phase 5 confined FS + allowlisted terminal + policy tests green. `PlaywrightBrowserProvider` adapter exists but **Playwright package is not installed** (`import playwright` fails in venv) ⇒ live browser `NOT VERIFIED`. No unrestricted shell (by design, preserved).

## 5. Platforms — verified absence

| Platform | State |
|---|---|
| Web | Functional (23 routes). **No PWA**: no `manifest.webmanifest`, no service worker, `public/` empty except `.gitkeep`. No push. |
| Desktop (Tauri/Electron) | **Absent.** Toolchain present: cargo/rustc 1.99.1, Node 22.22. WebView2/MSVC build unverified. |
| Mobile (PWA/React Native/Expo) | **Absent** (no PWA → no installable mobile experience). |
| Telegram interface | **Absent** beyond mock adapter (no webhook/link/commands). |
| Voice | **Absent.** `Permissions-Policy: microphone=()` in both API (`main.py`) and web (`next.config.ts`) actively blocks mic APIs. |
| Devices / cross-device sync | **Absent.** Only auth sessions exist (`core.sessions`); no device registry, heartbeat, revocation, or sync status. Central backend already guarantees shared state for web. |
| Notifications | In-app center exists (kinds, priority, read/dismiss, proactive). **No preferences, quiet hours, dedup, delivery tracking/retry, or external channels.** |

## 6. Neon — verified state

- `DATABASE_URL` host = `127.0.0.1:5432` (local WSL PostgreSQL). **Not Neon.** No `NEON_DATABASE_URL`, no `sslmode` param.
- Browser check (authorized in-app browser): `https://console.neon.tech/` shows **login page — not authenticated**. Google sign-in requires the user's own credentials/MFA (human-only; never entered by agent; browser passwords/cookies never extracted).
- ⇒ Neon configuration is **`BLOCKED (user authentication required)`**. Local DB preserved; Phase 6 prepares Neon-ready config (SSL/`sslmode` support, pooled-connection guidance, backup/restore scripts + drill) and documents exact manual steps. No project created, nothing paid, connection string never requested in chat.

## 7. Production hardening — verified gaps

- Health exists (`/system/health`, `/ping`); **no `/system/readiness`, no `/system/metrics`** (`ENABLE_METRICS` flag only; status doc records 501/absent).
- Logging: structlog JSON + request IDs ✓. **Metrics/alerts: none.**
- **Backup/restore: no scripts.** Only docs. No restore drill ever run.
- **CI/CD: none** (no `.github/`). All gates local-only.
- Deployment: `docker-compose.yml` + 2 Dockerfiles prepared & config-validated, **never run** (Docker daemon stopped; C: disk constraint historically). No reverse-proxy/TLS config files. Production guards exist (secure cookie, no localhost origins, docs/openapi hidden).
- Security headers: API CSP `default-src 'none'`, nosniff, DENY frame, HSTS in production; web nosniff/DENY/referrer/permissions. CSRF + reauth + L0–L5 + hash-bound single-use approvals + audit hash-chain verified in Phases 1–5.
- Environment: Node 22.22.0, cargo 1.99.1, C: ~31 GB free, G: ~52 GB free (improved since earlier audits), Ollama absent, Playwright absent, Ryzen 5 7430U / ~14.9 GB RAM / no CUDA (local models must stay small, CPU/quantized, one at a time).

## 8. Execution plan (Stages 2–10) — what will be built

1. **Stage 2 — Neon-ready infrastructure:** `sslmode`/pooling-safe config support, `scripts/backup_postgres.py` + `restore_postgres.py`, real backup + restore drill into a throwaway DB; Neon stays `BLOCKED` with exact user steps (login tab left open in browser).
2. **Stage 3 — Free AI ecosystem:** config paid-lock (`AI_FREE_ONLY=true` default, `AI_PAID_*=false/0` enforced by validator); migration `0006` (billing/hosting/capabilities/quota/verification fields, `agent_models`, `model_benchmarks`); compatible adapters (Groq, Cerebras, OpenRouter, GitHub Models, HF Router, Gemini, Ollama); capability + role-aware routing with bounded free→local fallback (never paid); discover/register models; benchmarks with honest `NOT VERIFIED` when no live route; Models & Providers UI (`/ai-models`). Fake stays dev-only and is labelled as such.
3. **Stage 4 — Integration onboarding:** status-accurate adapters (already honest); Telegram runtime (Stage 7) completes the set; credentials only via Settings UI (encrypted). Still no live claims without keys.
4. **Stage 5 — Web + Desktop:** PWA (manifest, service worker, offline shell) making web installable on mobile/desktop; web upgrades (voice UI, AI Models, Devices, Observability, notification prefs); Tauri v2 desktop scaffold pointing at the central backend (build attempted; labelled honestly).
5. **Stage 6 — Mobile:** PWA is the functional mobile client (installable, responsive, central backend, central memory). Native Expo app `NOT IMPLEMENTED` (documented rationale: one codebase, resource limits).
6. **Stage 7 — Telegram + Voice:** webhook (secret-verified, linked-users-only), link codes, `/status` `/tasks` `/pause` `/chat`, approval **intent** via Telegram (execution still requires web reauth — no bypass); voice via browser Web Speech (consent-gated, visible indicator) + backend STT/TTS provider endpoints (fake deterministic offline; live endpoints require keys).
7. **Stage 8 — Sync + Notifications:** `core.devices` registry (register/heartbeat/revoke/sync-status); notification preferences, quiet hours, dedup, deliveries with retry; channels in-app (+ Telegram/email only when configured & opted-in, else honest blocked records).
8. **Stage 9 — Hardening:** readiness + metrics endpoints, CI workflow (no auto-deploy), security audit doc, headers fix for consented mic, deployment guide (TLS/reverse-proxy/rollback), observability dashboard.
9. **Stage 10 — Verification:** full backend + frontend suites, ruff/mypy/alembic/openapi/docs checks, migration apply, live restart + login/dashboard smoke, backup/restore evidence, 13 required Phase 6 docs, status ledgers updated, logical commits (no push).

**Completion honesty rule:** Phase 6 will be marked `COMPLETE` only for criteria actually met on evidence; otherwise `PARTIALLY COMPLETE` with precise blockers (Neon auth, provider keys, Playwright package, desktop build, native mobile). Mock success is never reported as live success.
