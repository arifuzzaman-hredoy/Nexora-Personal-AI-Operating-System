# NEXORA — Testing Strategy

**Principle:** a test that cannot fail is not a test. A feature is "done" only when its tests pass **and** the behavior was observed end-to-end.

---

## 1. Test pyramid (adapted for a single-user system)

```
        ┌──────────────────────────┐
        │  E2E (Playwright)  ~30   │  critical user journeys
        ├──────────────────────────┤
        │  Contract  ~20           │  OpenAPI schema ↔ client drift
        ├──────────────────────────┤
        │  Integration  ~150       │  API + real Postgres + mocked LLM
        ├──────────────────────────┤
        │  Unit  ~400              │  services, scoring, crypto, parsers
        └──────────────────────────┘
        + Security matrix + Eval suite + Load smoke
```

| Layer | Tool | What it proves | Speed |
|-------|------|----------------|-------|
| Unit | `pytest` | pure logic, formulas, validation | ms |
| Integration | `pytest` + `httpx.AsyncClient` + Postgres | real SQL, transactions, authz | s |
| Contract | `openapi-typescript` + `tsc` | frontend types match backend | s |
| E2E | Playwright | browser journeys, cookies, CSRF | min |
| Security | custom matrix | allow/deny per endpoint/level | s |
| Eval | golden sets | memory precision, injection resistance | min |
| Load | `k6` (optional) | 50 concurrent chats, p95 latency | min |

---

## 2. Test environment

- **Database:** real PostgreSQL 18 with pgvector, started by Compose (profile `test`), on a separate database `nexora_test`. **No SQLite** — pgvector, JSONB operators, and `timestamptz` behavior differ.
- **Isolation:** each test runs in a transaction that is rolled back; schema migrations run once per session (`alembic upgrade head`).
- **LLM:** a `FakeProvider` implementing the same Protocol, with deterministic fixtures. Live-provider tests are opt-in (`RUN_LIVE_AI=1`) and never run in CI by default.
- **Time:** `freezegun` / injected clock. Tests never depend on the wall clock or the machine's timezone (CI runs with `TZ=UTC`).
- **Network:** blocked by default in unit/integration tests; only explicit `@pytest.mark.network` tests may call out.

---

## 3. What each module must test

| Area | Required cases |
|------|----------------|
| Auth | login ok/bad/locked, session expiry, CSRF missing, reauth required, logout-all |
| Authz | every endpoint × anonymous/owner × level 0–5 → expected code |
| CRUD | create/read/update/delete, validation errors, not-found, conflict (If-Match) |
| Idempotency | same key twice → one row, replay header |
| Memory | provenance rules, dedupe, contradiction, scope isolation, version rollback |
| Agents | plan schema rejection, unknown tool, level escalation, budget cap, fallback chain |
| Tools | allowlist, timeout, retry semantics, arg validation |
| Crypto | encrypt/decrypt roundtrip, tamper detection, key rotation |
| Reporting | metric formula correctness against hand-computed fixtures |
| Jobs | idempotent run, failure recorded, no double-execution, pause respected |
| Local agent | signature verify, expiry, path jail, shell allowlist, capability check |
| Ingestion | md/txt/pdf extraction, chunk boundaries, dedupe by hash, resumability |

**Phase 3 status:** the AI/Agents/Tools rows are implemented in
`tests/unit/test_ai_core.py` (canonical hashing, plan parse/validate, cycle/size/unknown-tool/
bad-args rejection, intent resolution, pricing, fake provider) and
`tests/integration/test_ai_chat.py` (SSE chat, read-tool citation, run traces, proposals,
approve/reject/replay/expiry/tamper, emergency pause, provider/model/tool/usage endpoints,
central tool-registry denial cases). The 20-case prompt-injection corpus is deferred to
Phase 5, when the mutating tool surface grows.

---

## 4. Security test matrix (Phase 10 gate)

A generated table, not hand-written prose:

```
endpoint × actor × level → expected_status
```

Example rows:

| Endpoint | Actor | Level | Expected |
|----------|-------|-------|----------|
| `POST /tasks` | anonymous | — | 401 |
| `POST /tasks` | owner | L3 no approval | 403 |
| `POST /tasks` | owner | L3 + valid approval | 201 |
| `DELETE /files` | agent(health pack) | any | 403 |
| `GET /memory?domain=health` | finance pack | — | 403/empty |
| `POST /approvals/{id}/approve` | owner, stale hash | — | 409 |

Additional security tests:
- 20-prompt injection corpus → zero unauthorized mutations.
- Log-scan: no value matching any secret pattern appears in captured logs.
- Header test: CSP/HSTS/X-Frame-Options present.
- Dependency audit: `pip-audit`, `npm audit --omit=dev`.

---

## 5. Memory evaluation harness

`apps/api/tests/eval/golden_memory.jsonl` — reproducible golden-set queries over a synthetic persona covering exact-match, semantic, full-text, hybrid, unverified vs. confirmed, conflict ranking, sensitive exclusion, cross-domain isolation, token-budget truncation, and provenance preservation.

Run standalone:

```bash
apps/api/.venv/bin/python scripts/eval_memory.py
```

This writes `apps/api/tests/eval/report.json` and enforces `precision@5 >= 0.85`, `recall@10 >= 0.80`, `sensitive_leaks == 0`, and `cross_domain_leaks == 0`. The same gate runs in pytest via `apps/api/tests/eval/test_memory_quality.py`.

Frontend memory UI & client tests run via `npm --prefix apps/web test` (`apps/web/tests/memory.test.mjs`). Live E2E verification runs via `scripts/smoke_e2e.py`.

---

## 6. End-to-end journeys (Playwright)

1. First-run setup → create account → land on dashboard.
2. Create a task, complete it, see it in today's list.
3. Ask the assistant a question → get an answer with citations.
4. Approve a proposed action → row appears; reject another → nothing changes.
5. Import a document → search finds its content.
6. Generate a daily report → export as Markdown.
7. Pause autonomy → L4 job does not run (assert DB unchanged).
8. Session expiry → redirected to login, no data flash.

Each journey asserts **state in the DB**, not just visible text.

---

## 7. CI pipeline (GitHub Actions, local-runnable)

```yaml
jobs:
  lint:        ruff, mypy --strict (core), eslint, tsc --noEmit
  unit:        pytest -m "not integration"
  integration: services: postgres+pgvector → alembic upgrade → pytest -m integration
  contract:    export openapi → generate TS → git diff --exit-code
  security:    pip-audit, npm audit, secret scan (gitleaks)
  e2e:         compose up → playwright test (chromium only)
  eval:        pytest tests/eval
```

Merge is blocked on: any failure, coverage < 80% for changed backend modules, contract drift, or a new high-severity dependency advisory.

---

## 8. Coverage policy

- Line coverage is a weak signal; it is enforced only as a floor (80% on `core`, `auth`, `memory`, `agents`).
- **Mutation spot-checks** for critical logic (permissions, cost calc, memory scoring): the CI script flips a comparison operator and asserts the suite fails.
- No `# pragma: no cover` on security code without a written justification in the PR.

---

## 9. Manual verification protocol

Automated tests cannot prove an integration works. For every integration and every phase, record in `IMPLEMENTATION_STATUS.md`:

```
[ ] Command run: <exact command>
[ ] Environment: Windows / WSL / container
[ ] Expected: <observable result>
[ ] Observed: <actual result + timestamp>
[ ] Artifact: <log path or screenshot path>
```

If it was not observed, it is not done.

---

## 10. Performance budgets

| Path | Budget | Enforcement |
|------|--------|-------------|
| `GET /tasks?limit=50` | p95 < 120 ms | integration benchmark |
| `POST /chat/stream` first token | p95 < 1.5 s (cloud) | manual + k6 |
| Memory search (20k items) | p95 < 250 ms | seeded benchmark |
| Daily brief (data-only) | p95 < 3 s | benchmark |
| Dashboard TTI (local) | < 2 s | Lighthouse |
| Idle memory (api) | < 300 MB | container stats |

Budgets that are missed are reported, not hidden.

---

## 11. Test data policy

- **Never** use the user's real personal data in tests.
- Synthetic personas only (`scripts/seed_test_persona.py`), clearly fake names and emails.
- Any fixture that resembles a credential is generated at test time and never committed.
- E2E runs against a throwaway database created and dropped per run.
