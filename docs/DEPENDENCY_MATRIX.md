# NEXORA — Dependency Matrix

**Verified:** 2026-12-08 against npm and PyPI registries (live queries). Docker image tags verified on Docker Hub.

---

## 1. Runtime versions (verified)

| Component | Version | Source | Compatibility note |
|-----------|---------|--------|--------------------|
| Node.js | 22.22.x (LTS) | local | Next.js 16 requires ≥ 20.9 |
| Python (backend) | **3.12** (pinned in image) | Docker | FastAPI/SQLAlchemy require ≥ 3.11; 3.12 has the broadest wheel coverage. Local 3.14 exists but is not the pinned target. |
| PostgreSQL | **18** | native 18.7 (WSL) / image | 18 is the native package on Ubuntu 26.04; Compose pins the same major |
| pgvector | **0.8.1** native · **0.8.7** image | `postgresql-18-pgvector` / `pgvector/pgvector:0.8.7-pg18` | HNSW + `vector` type (ADR-015) |
| Docker Engine | 29.x | local | Compose v2 syntax |
| TypeScript | **7.0.2** | npm `latest` | Native compiler. Fallback pin `5.9.3` if any plugin breaks (documented in ADR-009). |
| Next.js | **16.5.1** | npm `latest` | App Router, React 19 |
| React | **19.3.1** | npm `latest` | |

---

## 2. Backend dependencies

| Package | Version | Purpose | Risk |
|---------|---------|---------|------|
| `fastapi` | 0.165.2 | HTTP framework, OpenAPI | low |
| `uvicorn[standard]` | 0.56.0 | ASGI server | low |
| `sqlalchemy[asyncio]` | 2.1.10 | ORM / core | low |
| `alembic` | 1.20.1 | migrations | low |
| `psycopg[binary,pool]` | 3.3.9 | Postgres driver | low |
| `pydantic` | 2.14.4 | validation | low |
| `pydantic-settings` | latest 2.x | env config | low |
| `pgvector` | 0.5.1 | SQLAlchemy vector type | low |
| `argon2-cffi` | 25.1.0 | password hashing | low |
| `cryptography` | latest 4x | AES-GCM, HKDF | low |
| `structlog` | 26.1.0 | structured logging | low |
| `httpx` | 0.29.0 | outbound HTTP for provider adapters + tests (runtime dep since Phase 3) | low |
| `apscheduler` | 3.11.3 | scheduling (Phase 8) | medium — in-process scheduler; replace with a queue if multi-worker |
| `openai` | 3.65.0 | **not installed** — OpenAI adapter is hand-rolled over `httpx` (ADR-018) | — |
| `anthropic` | 2.18.0 | **not installed** — Anthropic adapter is hand-rolled over `httpx` | — |
| `google-genai` | 3.7.0 | **not installed** — Gemini adapter deferred | — |
| `tiktoken` | 0.14.0 | **not installed** — token counts use the provider's `usage` or a char/4 estimate | — |
| `pypdf` | latest | PDF extraction | low |
| `python-docx` | latest | DOCX extraction | low |
| `pytest` | 9.2.0 | tests | low |
| `pytest-asyncio`, `pytest-cov` | latest | tests | low |
| `ruff` | latest | lint + format | low |
| `mypy` | latest | typing | low |
| `pip-audit` | latest | dependency CVE scan | low |

**Deliberately excluded:** Celery/Redis (unneeded at this scale), LangChain/LlamaIndex (opaque orchestration; we need explicit control over tool authz), SQLModel (redundant layer), Django (wrong shape for an API-first system).

**Phase 3 note:** provider adapters speak HTTP directly via `httpx` (no vendor SDK),
so the only Phase 3 addition to runtime deps is `httpx`. The `openai`/`anthropic`
SDK rows above are future options only if a capability is needed that the raw HTTP
path cannot express.

---

## 3. Frontend dependencies

| Package | Version | Purpose | Risk |
|---------|---------|---------|------|
| `next` | 16.5.1 | framework | low |
| `react`, `react-dom` | 19.3.1 | UI | low |
| `typescript` | 7.0.2 | types | medium (new major) |
| `tailwindcss` | 4.3.5 | styling | low — v4 uses CSS-first config |
| `@tanstack/react-query` | 5.108.6 | server state, caching | low |
| `zod` | 4.6.7 | client validation | low |
| `openapi-typescript` | latest | generated API types | low |
| `vitest` | 5.1.2 | unit tests | low |
| `@playwright/test` | 1.65.2 | E2E | low — Chromium only to save disk |
| `eslint` | 10.16.0 | lint | low |
| `lucide-react` | latest | icons (tree-shaken) | low |
| `recharts` | latest | charts | medium — heavy; only if needed, else hand-rolled SVG |

**Deliberately excluded:** shadcn/ui CLI (we hand-roll ~8 primitives to avoid a dependency tree), Redux (React Query + local state suffices), NextAuth (session auth is simple and must be auditable), any CSS-in-JS runtime.

**Phase 3 note:** only `next`, `react`, `react-dom`, `tailwindcss`, `typescript`,
and `@types/*` are installed today. `react-query`, `zod`, `vitest`, `eslint`,
`lucide-react`, and `recharts` are options for later phases, not current dependencies —
the chat UI uses plain React state and a hand-written SSE reader.

---

## 4. Local agent dependencies

| Package | Purpose | Note |
|---------|---------|------|
| `websockets` | outbound WSS | |
| `pyautogui` | mouse/keyboard | fails on multi-monitor DPI edge cases — documented |
| `mss` | screenshots | fast, no deps |
| `pygetwindow` | window management | Windows-only |
| `playwright` | browser automation | Chromium download ~350 MB — install on demand |
| `pywin32` | Win32 APIs | Windows-only |
| `psutil` | process inspection | |

The agent is a **separate venv** so its heavier deps never enter the API image.

---

## 5. Version policy

1. **Pin exact versions** in `package.json` (no `^`) and `pyproject.toml` (via `uv.lock`).
2. Lockfiles committed: `package-lock.json`, `uv.lock`.
3. Upgrades happen in dedicated PRs with the full test suite + a changelog entry.
4. A dependency is added only if it replaces ≥ 50 lines of security-sensitive code or is a well-maintained standard. Otherwise write it.
5. Every new dependency must be justified in `ARCHITECTURE_DECISIONS.md`.

---

## 6. Compatibility matrix (verified pairs)

| Pair | Status |
|------|--------|
| Next 16.5 + React 19.3 | ✅ peer range satisfied |
| Next 16.5 + Node 22.22 | ✅ engines `>=20.9` |
| Tailwind 4.3 + Next 16 | ✅ via PostCSS plugin |
| FastAPI 0.165 + Pydantic 2.14 | ✅ |
| SQLAlchemy 2.1 + psycopg 3.3 (async) | ✅ |
| Alembic 1.20 + SQLAlchemy 2.1 | ✅ |
| pgvector 0.8.x (server, 0.8.1 native / 0.8.7 image) + pgvector 0.5.1 (python) | ✅ client supports `vector`/`halfvec` |
| PostgreSQL 18 + pgvector 0.8.x | ✅ native 18.7 verified; image `0.8.7-pg18` |
| Python 3.12 + all backend pins | ✅ (3.14 not guaranteed for every wheel) |

---

## 7. Disk footprint estimate

| Item | Size |
|------|------|
| `apps/web/node_modules` | ~450 MB |
| `apps/api/.venv` | ~120 MB |
| Docker images (postgres, api, web) | ~1.2 GB |
| Playwright Chromium | ~350 MB |
| Postgres data (year 1) | ~1 GB |
| **Total** | **~3.2 GB** |

Fits in the 26.6 GB free on `G:`. Does **not** fit comfortably on `C:` — see the environment audit.

---

## 8. Registry verification commands

```bash
npm view next version
npm view typescript version
curl -s https://pypi.org/pypi/fastapi/json | jq -r .info.version
docker manifest inspect pgvector/pgvector:0.8.7-pg18 > /dev/null && echo ok
```
