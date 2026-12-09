# Contributing to NEXORA

Thanks for your interest. NEXORA is a free-first personal AI operating system.
Contributions are welcome, but every change must preserve its two hard rules:

1. **No paid AI by default.** `AI_FREE_ONLY=true` and all `AI_PAID_*` switches
   stay off/zero unless the owner explicitly changes the policy.
2. **No secrets in the repository.** Never commit `.env`, tokens, DSNs,
   cookies, private keys, or real user data.

## Development setup

Prerequisites: Python 3.12, Node.js 20+, PostgreSQL 18 with pgvector, and
(optionally) Docker. On Windows, WSL2 is the supported backend environment.

```bash
git clone https://github.com/arifuzzaman-hredoy/Nexora-Personal-AI-Operating-System.git
cd Nexora-Personal-AI-Operating-System
cp .env.example .env          # fill in secrets locally; never commit .env
```

### Backend

```bash
cd apps/api
python -m venv .venv
source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Frontend

```bash
cd apps/web
npm install
npm run dev                   # http://localhost:3000
```

The Next.js app proxies `/api/*` to `API_INTERNAL_URL` (default
`http://127.0.0.1:8000`), so the browser uses one origin and the session cookie
stays first-party.

## Checks before a pull request

```bash
# backend
cd apps/api
.venv/bin/ruff check .
.venv/bin/mypy app
.venv/bin/python -m pytest

# frontend
cd apps/web
npm run typecheck
npm test
npm run build
```

CI runs the same gates in `.github/workflows/ci.yml`. A red pipeline is a
blocker.

## Commit messages

Use a scoped conventional style, for example:

- `feat(ai): add free-model verification endpoint`
- `fix(api): reject empty synthesis and fall back`
- `docs(phase6): record live Neon evidence`

Keep each commit focused. Do not rewrite shared history or force-push `main`.

## Pull requests

- Explain the behaviour change and the verification you ran.
- List any live integration evidence separately from unit/mock evidence.
- Never claim “live verified” without a timestamped response from the real
  service.
- Add or update tests for behaviour changes.
- Update the relevant report under `docs/` when a live integration changes.

## Security

Read [SECURITY.md](SECURITY.md). Report vulnerabilities privately through a
GitHub security advisory, not a public issue.

## Free-first policy

Hosted free models are only routable after a successful `/verify` call stamps
`last_verified_at` and the owner enables the model. Free-only mode must never
invoke paid, unknown, or unverified models; there is no paid fallback.

## Deployment

Production uses two Vercel projects (web + API) connected to this GitHub
repository, with Neon PostgreSQL as the cloud database. See
`docs/VERCEL_DEPLOYMENT_REPORT.md`. Do not change the domain or enable paid
features without owner approval.
