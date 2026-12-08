# NEXORA — API Specification

**Base URL:** `http://localhost:8000/api/v1` (dev) · **Style:** REST + SSE · **Auth:** session cookie · **Spec:** OpenAPI 3.1 auto-generated at `/api/v1/openapi.json`, docs at `/docs` (dev only).

---

## 1. Conventions

### 1.1 Versioning
URL-major (`/api/v1`). Breaking changes → `/api/v2` with a 6-month overlap. Additive changes are non-breaking.

### 1.2 Content type
`application/json; charset=utf-8`. Streaming: `text/event-stream`. File export: `application/json` or `text/markdown`.

### 1.3 Identifiers
UUIDv7 strings. Timestamps are RFC 3339 UTC (`2026-12-08T14:03:00Z`). Dates are `YYYY-MM-DD` in the user's timezone.

### 1.4 Errors
```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "due_at must be in the future",
    "request_id": "req_01J…",
    "details": {"field": "due_at"}
  }
}
```

| HTTP | Code | Meaning |
|------|------|---------|
| 400 | `VALIDATION_ERROR` | schema/semantic failure |
| 401 | `UNAUTHENTICATED` | no/invalid session |
| 403 | `FORBIDDEN` | authenticated but not allowed |
| 404 | `NOT_FOUND` | |
| 409 | `CONFLICT` | version/state conflict |
| 422 | `UNPROCESSABLE` | valid syntax, invalid domain state |
| 429 | `RATE_LIMITED` | includes `Retry-After` |
| 500 | `INTERNAL_ERROR` | generic message + `request_id` |
| 503 | `DEPENDENCY_UNAVAILABLE` | provider/DB down |

### 1.5 Pagination
Cursor-based: `?limit=50&cursor=<opaque>`. Response:
```json
{"items": [], "next_cursor": "eyJpZCI6…", "total_estimate": 128}
```

### 1.6 Idempotency
`Idempotency-Key: <uuid>` on all POST/PATCH/DELETE. Replays return the stored response with `Idempotent-Replay: true`.

### 1.7 Concurrency
`If-Match: <version>` or `updated_at` on mutable resources → `409 CONFLICT` on mismatch.

### 1.8 Rate limits (default)
| Bucket | Limit |
|--------|-------|
| `auth.login` | 5/min/IP |
| `chat` | 20/min/session |
| `tools.invoke` | 60/min/session |
| `upload` | 10/min |
| global | 300/min/session |

Headers: `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`.

---

## 2. Authentication

| Method | Path | Body | Result |
|--------|------|------|--------|
| GET | `/auth/setup-status` | — | `{setup_completed}` — the only unauthenticated read besides health/ping |
| POST | `/auth/bootstrap` | `{email, password}` | creates the single owner and starts a session; `409` once an owner exists |
| POST | `/auth/login` | `{email, password, totp_code?}` | sets session cookie; returns `{user, csrf_token, mode}` |
| POST | `/auth/logout` | — | revokes the current session (`204`) |
| POST | `/auth/logout-all` | — | revokes every session of the user |
| GET | `/auth/session` | — | `{user, mode, csrf_token, expires_at}` |
| POST | `/auth/reauth` | `{password, totp_code?}` | `{reauth_token, expires_at}` (5 min) |
| POST | `/auth/totp/setup` | — | `{secret, otpauth_url}` (shown once; not yet enabled) |
| POST | `/auth/totp/enable` | `{code}` | `{enabled: true}` |
| POST | `/auth/totp/disable` | `{password, totp_code?}` | `{enabled: false}` |
| POST | `/auth/password` | `{current_password, new_password}` | `204`; revokes other sessions |
| GET | `/auth/sessions` | — | list active sessions (id, created, last seen, ip, user agent) |
| DELETE | `/auth/sessions/{id}` | — | revoke one session (`204`) |

```http
POST /api/v1/auth/login
Content-Type: application/json

{"email":"me@example.com","password":"••••••••••••"}
```
```http
HTTP/1.1 200 OK
Set-Cookie: __Host-nexora_session=…; HttpOnly; Secure; SameSite=Lax; Path=/
```
```json
{"user":{"id":"018f…","display_name":"…","timezone":"Asia/Dhaka"},"csrf_token":"…"}
```

---

## 3. Chat and agents

### `POST /chat/stream` (SSE)
```json
{
  "conversation_id": "018f…" | null,
  "message": "Change my theme to dark",
  "mode": "assisted",
  "model": "openai:gpt-4o-mini",
  "attachments": []
}
```

`conversation_id` may be null (a new conversation is created, titled from the first
message). `mode` is accepted for compatibility but **ignored**: the operating mode is a
security setting owned by `/settings` and is never taken from the request. `model` is an
optional routing hint (qualified name `provider:model_id`).

Event stream (a subset appears per run):
```
event: run_started
data: {"run_id":"018f…","conversation_id":"018f…","mode":"assisted","status":"planning"}

event: step
data: {"seq":1,"kind":"plan","tool":null,"status":"ok","intent":"settings_update_preferences","steps":1}

event: step
data: {"seq":2,"kind":"tool","tool":"settings.update_preferences","status":"awaiting_approval","level":3,"proposal_id":"018f…"}

event: proposal
data: {"id":"018f…","run_id":"018f…","tool":"settings.update_preferences","level":3,"risk":"medium","preview_md":"…","args_hash":"…","expires_at":"…"}

event: token
data: {"text":"I'll update "}

event: done
data: {"run_id":"018f…","conversation_id":"018f…","status":"awaiting_approval","model":"fake:nexora-fake-1","usage":{"prompt_tokens":…,"completion_tokens":…,"total_tokens":…},"cost_usd":0.0,"citations":[…],"warnings":[]}
```

Errors mid-stream: `event: error` + `data: {code, message, request_id}`. The client must
treat a truncated stream as a failure, never as success. A `done` with `status:
awaiting_approval` means the answer is complete but a mutating step is waiting in the
approvals list.

### Other chat endpoints
| Method | Path | Purpose |
|--------|------|---------|
| GET | `/conversations` | list, cursor paginated (`cursor`, `limit`) |
| POST | `/conversations` | create (`{title}`) |
| GET | `/conversations/{id}` | read one |
| GET | `/conversations/{id}/messages` | history (`limit`) |
| DELETE | `/conversations/{id}` | archive (soft) |
| GET | `/runs/{id}` | full trace (steps, plan, cost) |
| POST | `/runs/{id}/cancel` | cancel an active run |

### Approvals
| Method | Path | Body | Notes |
|--------|------|------|-------|
| GET | `/approvals` | — | pending proposals |
| POST | `/approvals/{proposal_id}/approve` | `{note?}` | requires `X-Reauth-Token` header + CSRF; executes the **exact** `args_hash` |
| POST | `/approvals/{proposal_id}/reject` | `{reason?}` | |
| POST | `/settings/autonomy/pause` | — | emergency stop (no re-auth) |
| POST | `/settings/autonomy/resume` | — | requires `X-Reauth-Token` header |

Approval failure codes: `REAUTH_REQUIRED`, `PROPOSAL_STALE` (args changed), `PROPOSAL_EXPIRED`,
`PROPOSAL_NOT_PENDING` (already decided), `PROPOSAL_NOT_APPROVED`.
```json
{"error":{"code":"PROPOSAL_STALE","message":"Underlying action changed since the proposal was created","request_id":"req_…"}}
```

### AI configuration and usage
| Method | Path | Purpose |
|--------|------|---------|
| GET | `/ai/usage` | today + 30-day totals, budgets |
| GET | `/ai/models` | model registry (pricing, tier, flags) |
| PATCH | `/ai/models/{id}` | edit pricing/tier/enablement/default |
| GET | `/ai/providers` | provider status (`configured`, `is_enabled`, `key_hint`) |
| PUT | `/ai/providers/{name}` | set API key (encrypted at rest), base URL, enable |
| DELETE | `/ai/providers/{name}` | remove the key and disable |
| GET | `/ai/tools` | tool catalogue with level and schema |

Provider responses never return a key: only `configured` and a masked `key_hint` (last four
characters). The `fake` provider is managed by the environment and cannot be edited via the API.

---

## 4. Domain resources

All follow the same CRUD shape: `GET /{resource}` (filters + cursor), `POST /{resource}`, `GET /{resource}/{id}`, `PATCH /{resource}/{id}`, `DELETE /{resource}/{id}` (soft unless noted).

| Group | Path | Notable filters / actions |
|-------|------|---------------------------|
| Tasks | `/tasks` | `status`, `due_before`, `project_id`, `tag`; `POST /tasks/{id}/complete` |
| Time | `/time-entries` | `from`, `to`, `task_id`; `POST /time-entries/start`, `/stop` |
| Focus | `/focus-sessions` | `POST /focus/start`, `POST /focus/{id}/stop` |
| Habits | `/habits`, `/habits/{id}/logs` | `POST /habits/{id}/log {date,value}` |
| Calendar | `/events` | `from`, `to`, `source` |
| Projects | `/projects`, `/projects/{id}/milestones`, `/projects/{id}/issues` | |
| Academic | `/institutions`, `/subjects`, `/syllabi`, `/topics`, `/assignments`, `/exams`, `/results` | `POST /topics/{id}/progress` |
| Study | `/study-plans`, `/study-sessions` | `POST /study-plans/generate` (returns proposal) |
| Skills | `/skills`, `/roadmaps`, `/courses`, `/certifications` | |
| Career | `/career-goals`, `/applications`, `/interviews`, `/resumes` | |
| Health | `/workouts`, `/sleep`, `/nutrition`, `/water`, `/body-metrics` | `GET /health/trends?metric=&window=` |
| Relationships | `/contacts`, `/interactions`, `/commitments`, `/dates` | |
| Finance | `/accounts`, `/transactions`, `/budgets`, `/savings`, `/subscriptions` | `GET /finance/summary?period=` |
| Extracurricular | `/activities`, `/achievements`, `/certificates` | |
| Goals | `/goals`, `/goals/{id}/milestones` | `GET /goals/graph` |
| Knowledge | `/notes`, `/documents`, `/collections` | `POST /documents/ingest` (path or upload) |
| Memory | `/memory` | `domain`, `kind`, `status`; `/confirm`, `/dispute`, `/export`, `/import` |
| Reports | `/reports` | `POST /reports/generate {type, period}`; `GET /reports/{id}/export?format=md|json` |
| Automation | `/automations`, `/jobs` | `POST /automations/{id}/run-now`, `/pause` |
| Settings | `/settings` (implemented: `GET`, `PATCH`, `/settings/autonomy/pause`, `/settings/autonomy/resume`) | typed preference object, not arbitrary key/value |
| Devices | `/devices` | `POST /devices/pair/start`, `/pair/confirm`, `DELETE /devices/{id}` |
| Audit | `/audit` | `actor`, `action`, `from`, `to`; read-only |
| System | `/system/health`, `/system/info`, `/system/metrics` | |

### Example — create task
```http
POST /api/v1/tasks
Idempotency-Key: 6f1c…
Content-Type: application/json
X-CSRF-Token: …

{
  "title": "Finish Physics Chapter 7 problems",
  "priority": 2,
  "due_at": "2026-12-12T18:00:00Z",
  "estimate_min": 90,
  "tags": ["physics", "exam-prep"],
  "project_id": null
}
```
```json
{
  "id": "018f9c…",
  "title": "Finish Physics Chapter 7 problems",
  "status": "todo",
  "priority": 2,
  "due_at": "2026-12-12T18:00:00Z",
  "created_at": "2026-12-08T09:12:44Z",
  "updated_at": "2026-12-08T09:12:44Z",
  "version": 1
}
```

### Example — memory search
```http
GET /api/v1/memory/search?q=when%20did%20I%20last%20study%20chapter%207&limit=5
```
```json
{
  "items": [
    {
      "id": "018f…",
      "title": "Studied Physics Ch.7",
      "content": "Completed problems 1–18 on 2026-12-02.",
      "domain": "academic",
      "verification_status": "confirmed",
      "source": "user",
      "score": 0.91,
      "citations": [{"type":"memory","memory_id":"018f…"}]
    }
  ]
}
```

---

## 5. Local agent protocol

The agent connects **outbound** to `wss://<host>/api/v1/devices/ws` with `Authorization: Device <token>`.

| Direction | Message | Payload |
|-----------|---------|---------|
| agent→server | `hello` | `{device_id, platform, capabilities[], version}` |
| server→agent | `welcome` | `{server_time, policy_hash}` |
| server→agent | `action` | `{action_id, tool, args, level, expires_at, signature}` |
| agent→server | `ack` | `{action_id, status:"running"}` |
| agent→server | `result` | `{action_id, status, result, error?, duration_ms}` |
| either | `ping`/`pong` | heartbeat 30 s |

Signature: `HMAC-SHA256(device_secret, action_id|tool|sha256(args)|expires_at|nonce)`. The agent rejects anything that fails verification, is expired, or exceeds its capability set.

REST fallback for queued actions (agent offline): `GET /devices/{id}/actions?status=queued`, `POST /devices/{id}/actions/{action_id}/result`.

---

## 6. Webhooks

| Path | Auth | Purpose |
|------|------|---------|
| `/webhooks/telegram` | secret token header + chat allowlist | inbound bot commands |
| `/webhooks/github` | HMAC `X-Hub-Signature-256` | push/issue events (Phase 7) |

Webhook handlers must be idempotent (dedupe by delivery ID) and must never trust payload fields for authorization.

---

## 7. Health and system

```http
GET /system/health   → 200 {"status":"ok","version":"0.1.0","environment":"development",
                             "uptime_seconds":19.3,
                             "dependencies":{"database":{"status":"ok","detail":"PostgreSQL 18.7 …"},
                                             "pgvector":{"status":"ok","detail":"v0.8.1"}}}
GET /system/info     → {"version","environment","deployment_scope","features":{…}}
GET /system/ping     → {"status":"ok","app":"NEXORA"}   (liveness; excluded from OpenAPI)
GET /system/metrics  → Prometheus text (Phase 10; `ENABLE_METRICS` is false)
```

`/system/health` returns `503` with per-dependency detail when any critical dependency is down. It never returns stack traces or secrets.

---

## 8. OpenAPI and client generation

- The FastAPI app is the single source of truth; the OpenAPI schema is exported to `packages/contracts/openapi.json` with `python scripts/export_openapi.py`.
- The contract is drift-checked with `python scripts/export_openapi.py --check` (the committed file must match the running app).
- TypeScript types are currently hand-written in `apps/web/lib/types.ts`; generating them with `openapi-typescript` is a tracked follow-up.

---

## 9. Non-goals for v1

- GraphQL.
- Public third-party API access.
- Multi-tenant API keys.
- WebSocket chat (SSE is sufficient and simpler to secure).

---

## 10. Memory & Embedding Endpoints (Implemented)

All `/api/v1/memory/*` and `/api/v1/ai/embeddings*` routes require an authenticated session cookie; mutating routes require `X-CSRF-Token` and are rate-limited.

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/memory/stats` | Overview counts (total, confirmed, unverified, disputed, archived, documents, open_conflicts) |
| POST | `/memory` | Create memory (provenance defaults, dedup `409 DUPLICATE_MEMORY`, conflict detection) |
| GET | `/memory` | List memories (cursor pagination, category/kind/source/verification/sensitivity/confidence/status filters; excludes `sensitive` unless `include_sensitive=true`; `domain_scope` enforcement) |
| GET | `/memory/search` | Hybrid vector + FTS search (`q`, filters, `include_sensitive`, `domain_scope`, `top_k`) |
| GET | `/memory/{id}` | Retrieve single memory (`403 SENSITIVE_ACCESS_REQUIRED` on `sensitive` without `include_sensitive=true`) |
| PATCH | `/memory/{id}` | Update memory (writes `memory_versions` snapshot first) |
| POST | `/memory/{id}/archive` · `/restore` · `/delete` | Lifecycle management (soft or `force=true` purge) |
| POST | `/memory/{id}/confirm` · `/dispute` · `/reject` | Verification transitions (`confirm` restricted to `source_type='user'`) |
| GET | `/memory/{id}/versions` | Snapshot history |
| GET / POST | `/memory/{id}/links` | Relationship links |
| GET | `/memory/{id}/conflicts` | Conflicts involving this memory |
| GET | `/memory/conflicts` | List conflicts (`status=open\|resolved`) |
| POST | `/memory/conflicts/{id}/resolve` | Resolve conflict (`kept_a`, `kept_b`, `merged` requiring `merged_content`, `dismissed`) |
| POST / GET | `/memory/documents` | Ingest document (`409 DUPLICATE_DOCUMENT` on SHA-256 match) / list documents |
| GET / DELETE | `/memory/documents/{id}` | Document metadata / delete document + chunks |
| GET | `/memory/documents/{id}/chunks` | Document chunks with embedding model metadata |
| GET / PUT | `/ai/embeddings` | Read / switch active embedding provider (`fake` \| `openai`) & model |
| POST | `/ai/embeddings/reembed` | Re-embed active memories & chunks whose `embedding_model` differs from active provider |
