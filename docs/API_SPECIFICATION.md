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
  "message": "Plan my week; I have a physics exam on the 19th",
  "mode": "assisted",
  "attachments": []
}
```

Event stream:
```
event: run_started
data: {"run_id":"018f…","packs":["academic","productivity"]}

event: step
data: {"seq":1,"tool":"academic.list_exams","status":"ok","duration_ms":84}

event: token
data: {"text":"You have "}

event: proposal
data: {"id":"018f…","tool":"productivity.create_task","level":3,"preview_md":"…"}

event: done
data: {"run_id":"018f…","citations":[…],"warnings":[],"cost_usd":0.0031}
```

Errors mid-stream: `event: error` + `data: {code, message, request_id}`. The client must handle a truncated stream as a failure, never as success.

### Other chat endpoints
| Method | Path | Purpose |
|--------|------|---------|
| GET | `/conversations` | list, cursor paginated |
| POST | `/conversations` | create |
| GET | `/conversations/{id}/messages` | history |
| DELETE | `/conversations/{id}` | archive (soft) |
| POST | `/chat/stop` | cancel an active run (`{run_id}`) |
| GET | `/runs/{id}` | full trace (steps, tools, cost) |
| POST | `/runs/{id}/cancel` | cancel |

### Approvals
| Method | Path | Body | Notes |
|--------|------|------|-------|
| GET | `/approvals` | — | pending proposals |
| POST | `/approvals/{proposal_id}/approve` | `{reauth_token?}` | executes the **exact** `args_hash` |
| POST | `/approvals/{proposal_id}/reject` | `{reason}` | |
| POST | `/autonomy/pause` | — | emergency stop |
| POST | `/autonomy/resume` | `{reauth_token}` | |

```json
{"error":{"code":"PROPOSAL_STALE","message":"Underlying data changed since the proposal was created","request_id":"req_…"}}
```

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

- The FastAPI app is the single source of truth; the OpenAPI schema is exported at build time to `packages/contracts/openapi.json`.
- TypeScript types are generated with `openapi-typescript` into `packages/contracts/src/api.ts`.
- A CI check fails if the committed schema differs from the generated one — this prevents frontend/backend drift.

---

## 9. Non-goals for v1

- GraphQL.
- Public third-party API access.
- Multi-tenant API keys.
- WebSocket chat (SSE is sufficient and simpler to secure).
