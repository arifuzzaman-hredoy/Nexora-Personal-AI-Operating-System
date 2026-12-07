# NEXORA — Integration Matrix

**Status:** All integrations are **not configured** at Phase 1. Nothing below is claimed as working until a live call is verified and recorded in `IMPLEMENTATION_STATUS.md`.

Legend — Status: `adapter` = interface + tests with a mock, `unconfigured` = needs credentials, `verified` = live call succeeded (requires evidence).

---

## 1. AI providers

| Provider | Adapter | Auth | Models (examples) | Status | Cost tier | Notes |
|----------|---------|------|-------------------|--------|-----------|-------|
| OpenAI | `OpenAIProvider` (official SDK) | API key | GPT-5.x family | unconfigured | $$ | Primary candidate; tool calling + JSON schema |
| Anthropic | `AnthropicProvider` (official SDK) | API key | Claude family | unconfigured | $$ | Strong long-context reasoning |
| Google Gemini | `GoogleProvider` (`google-genai`) | API key | Gemini family | unconfigured | $–$$ | Cheap bulk summarization |
| OpenAI-compatible | `CompatibleProvider` | base URL + key | Ollama, LM Studio, OpenRouter, Groq, vLLM | adapter | varies | One adapter unlocks many local/edge providers |
| Local (Ollama) | via compatible adapter | none | small models | unconfigured | $0 | **Not viable on this hardware** (no GPU, 6 GB WSL) — kept for future machines |
| Embeddings | `EmbeddingProvider` | provider key | 1536-dim default | unconfigured | $ | Pluggable; dimension stored per model |

**Selection rule:** the registry picks by `tier` + capability requirements (`tools`, `vision`, `json`) + remaining budget. Fallback chain is ordered and recorded in `llm_calls.fallback_index`.

**Key handling:** entered in Settings → encrypted with AES-GCM → validated with a 1-token ping → `health_status=ok`. A failed validation shows the provider error and stores nothing.

---

## 2. Productivity & calendar

| Integration | Protocol | Scopes | Status | Risk | Phase |
|-------------|----------|--------|--------|------|-------|
| Local calendar (built-in) | internal | own data | planned | low | 5 |
| CalDAV (Nextcloud, Fastmail) | HTTP/CalDAV | calendar read/write | adapter | medium | 7 |
| Google Calendar | OAuth 2.0 | `calendar.readonly`, `calendar.events` | adapter | medium | 7 |
| ICS subscription | HTTP | read-only feed | adapter | low | 7 |
| Telegram Bot | Bot API webhook/polling | send messages | adapter | medium | 9 |

**Policy:** write access to external calendars is L3 (approval). Reads are L0.

---

## 3. Development & cloud

| Integration | Auth | Capability | Status | Notes |
|-------------|------|-----------|--------|-------|
| GitHub | PAT (fine-grained) | repos, issues, PRs, actions status | adapter | Read L0; create issue L3; merge/PR L5 |
| Git (local) | none | status, log, diff, branch | adapter | Read-only in v0.1 |
| Docker (local) | socket (opt-in) | list/inspect containers | adapter | Never mount the socket into the API container by default |
| AWS | IAM keys / SSO | read-only inventory | adapter | **No resource creation.** Cost guard required |
| Cloudflare | API token | DNS read, zone list | adapter | Read-only |
| Vercel | token | deployments read | adapter | Read-only |
| SSH / VPS | key | command execution | adapter | L5 per command; allowlist required |

---

## 4. Communication

| Integration | Status | Policy |
|-------------|--------|--------|
| Telegram (outbound notifications) | adapter | Allowed after user enables; message content previewed in settings |
| Telegram (inbound commands) | adapter | Requires webhook secret + chat-ID allowlist |
| Email (IMAP read) | adapter | Read-only, opt-in per folder |
| Email (SMTP send) | **not planned** | External messages require explicit human send; NEXORA drafts only |
| WhatsApp / SMS / social | **not planned** | No unofficial APIs; no automated messaging |

---

## 5. Data sources

| Source | Method | Status | Sensitivity |
|--------|--------|--------|-------------|
| Local files (explicit paths) | path allowlist | adapter | user-classified |
| Markdown/notes folder | watcher (opt-in) | adapter | private |
| PDF/DOCX/CSV | parser | adapter | private |
| Web pages | fetch + readability | adapter | public |
| Browser history | **not collected** | — | privacy |
| Screenshots | on-demand only | adapter | sensitive |

---

## 6. Hardware / OS

| Capability | Technology | Status | Gate |
|-----------|-----------|--------|------|
| Screenshot | `mss` / Win32 | adapter | L0 (capture is observe) |
| Mouse / keyboard | `pyautogui`-class | adapter | L3, signed action |
| App launch | `subprocess` + allowlist | adapter | L3 |
| Window management | `pygetwindow` / Win32 | adapter | L3 |
| File operations | `pathlib` + jail | adapter | read L0, write L3, delete L5 |
| Terminal | PowerShell/WSL allowlist | adapter | L3 (allowlisted), L5 otherwise |
| Browser automation | Playwright (Chromium) | adapter | L2 navigation, L3 form submit |
| Clipboard | Win32 | adapter | L3 (contains secrets risk) |
| Audio capture | **not planned** | — | privacy |

---

## 7. Infrastructure services

| Service | Purpose | Required? | Status |
|---------|---------|-----------|--------|
| PostgreSQL 17 + pgvector | all persistence | yes | planned |
| Docker Compose | local orchestration | recommended | planned |
| Redis | job queue (Phase 8) | optional | not needed v0.1 |
| Prometheus/Grafana | metrics (Phase 10) | optional | deferred |
| S3-compatible storage | encrypted backups | optional | deferred |
| Vercel | web hosting | optional | deferred |
| Sentry | error tracking | optional | deferred (local logs first) |

---

## 8. Credential acquisition checklist (user action)

Provide these **only when the relevant phase starts**. Never paste keys into chat; enter them in the Settings UI or `.env` locally.

| Credential | Needed for | Phase | Where to get it |
|-----------|-----------|-------|-----------------|
| One LLM API key (OpenAI / Anthropic / Gemini) | AI chat, planning, embeddings | 3 | Provider console |
| GitHub fine-grained PAT | repo/issues integration | 7 | GitHub → Developer settings |
| Telegram bot token + chat ID | notifications, bot interface | 9 | @BotFather |
| Google OAuth client | calendar | 7 | Google Cloud Console |
| Cloudflare API token (read) | DNS inventory | 7 | Cloudflare dashboard |
| Vercel token (read) | deployment status | 7 | Vercel account settings |

---

## 9. Honesty rules for this matrix

1. A row may only move to `verified` with a recorded live call (timestamp, endpoint, response code, no secrets).
2. If a provider changes its API, the row moves back to `adapter` and the breakage is documented in `CHANGELOG.md`.
3. Mock-only tests are labeled `adapter`, never `working`.
4. Integrations that require paid tiers are marked with their cost before the user enables them.
