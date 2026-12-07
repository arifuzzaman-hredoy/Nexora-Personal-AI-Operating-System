# NEXORA — Deployment Guide

**Target environments:** Windows 11 host + Docker Desktop (primary), WSL2 Ubuntu (dev), single Linux VPS (optional remote). All commands below state **where** they run.

---

## 1. Prerequisites

| Requirement | Minimum | Check |
|-------------|---------|-------|
| RAM | 8 GB free | Task Manager |
| Disk (project drive) | 15 GB free | `Get-PSDrive G` |
| Docker Desktop | 4.x with WSL2 backend | `docker version` |
| Node.js | 20.9+ (22 LTS recommended) | `node -v` |
| Python (only for non-Docker dev) | 3.12+ | `python --version` |
| Git | 2.40+ | `git --version` |

> **This machine's constraint:** `C:` has ~11.6 GB free. Before running Compose, relocate Docker's disk image to `G:`:
> Docker Desktop → Settings → Resources → Advanced → *Disk image location* → `G:\DockerData` → Apply & Restart.
> Verify with `docker info --format '{{.DockerRootDir}}'`.

---

## 2. Local deployment (Docker Compose) — recommended

### 2.1 First-time setup

**PowerShell (Windows), in the repo root:**

```powershell
# 1. Start Docker Desktop and wait for the engine
docker version

# 2. Create the environment file from the template
Copy-Item .env.example .env

# 3. Generate the master key (32 random bytes, base64)
$bytes = New-Object byte[] 32
[Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
$master = [Convert]::ToBase64String($bytes)
(Get-Content .env) -replace '^NEXORA_MASTER_KEY=.*', "NEXORA_MASTER_KEY=$master" | Set-Content .env

# 4. Generate the DB password
$dbPass = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 32 | % {[char]$_})
(Get-Content .env) -replace '^POSTGRES_PASSWORD=.*', "POSTGRES_PASSWORD=$dbPass" | Set-Content .env

# 5. Never commit .env
git status --short
```

**WSL Ubuntu (recommended for running Compose — faster bind mounts):**

```bash
cd /mnt/g/My\ Skill\ Learn\ Plan/Technology/FDE
docker compose up -d --build
docker compose ps
```

### 2.2 Migrations and seed

```bash
docker compose exec api alembic upgrade head
docker compose exec api python -m scripts.seed
```

### 2.3 First login

1. Open `http://localhost:3000`.
2. The first-run screen creates the owner account (email + password ≥ 12 chars).
3. Set timezone and operating mode (`manual` recommended initially).
4. Add an LLM provider key in Settings → AI Providers (optional until Phase 3).

### 2.4 Useful commands

```bash
docker compose logs -f api          # follow API logs
docker compose exec api pytest      # run backend tests
docker compose exec db psql -U nexora -d nexora   # psql
docker compose down                 # stop (keeps volumes)
docker compose down -v              # stop and DELETE data (asks for confirmation)
```

---

## 3. Native development (no Docker for the app)

Useful when Docker is unavailable or for fast iteration. **Requires a running Postgres** (Docker container is fine: `docker compose up -d db`).

**WSL Ubuntu:**

```bash
cd /mnt/g/My\ Skill\ Learn\ Plan/Technology/FDE/apps/api

# Install uv once (user-local, no sudo)
curl -LsSf https://astral.sh/uv/install.sh | sh

uv venv --python 3.12
source .venv/bin/activate
uv pip install -e ".[dev]"

cp ../../.env.example ../../.env    # then edit DATABASE_URL to 127.0.0.1
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

**Second terminal (web):**

```bash
cd /mnt/g/My\ Skill\ Learn\ Plan/Technology/FDE
npm install
npm run dev --workspace apps/web
```

> Windows-native Python is **not** the recommended path (3.14 is too new for a few pinned wheels). Use WSL or Docker.

---

## 4. Environment variables

| Variable | Required | Example | Notes |
|----------|----------|---------|-------|
| `NEXORA_ENV` | yes | `development` | `development|test|production` |
| `NEXORA_MASTER_KEY` | yes | base64(32 bytes) | encrypts provider keys & sensitive columns |
| `DATABASE_URL` | yes | `postgresql+psycopg://nexora:…@db:5432/nexora` | async driver |
| `POSTGRES_PASSWORD` | yes (compose) | random | |
| `SESSION_COOKIE_SECURE` | yes | `false` (local http) / `true` (TLS) | |
| `ALLOWED_ORIGINS` | yes | `http://localhost:3000` | CORS |
| `OPENAI_API_KEY` | no | — | optional; prefer UI storage |
| `ANTHROPIC_API_KEY` | no | — | optional |
| `GOOGLE_API_KEY` | no | — | optional |
| `LOG_LEVEL` | no | `INFO` | |
| `ENABLE_METRICS` | no | `false` | Prometheus endpoint |

`.env.example` contains **placeholders only**. Startup fails with a clear message if a required variable is missing or malformed.

---

## 5. Docker Compose topology

```yaml
services:
  db:      pgvector/pgvector:0.8.7-pg17   # 127.0.0.1:5432 only
  api:     build ./apps/api               # 127.0.0.1:8000, depends_on db healthy
  worker:  build ./apps/api (cmd: worker) # no published ports
  web:     build ./apps/web               # 127.0.0.1:3000
volumes:
  pgdata:  # named volume, backed up nightly
```

- No service publishes to `0.0.0.0` by default.
- Containers run as non-root.
- `api` and `worker` share an image, different entrypoints.
- Healthchecks: `pg_isready`, `GET /system/health`.

---

## 6. Backup and restore

### 6.1 Backup (nightly, scripted)

```bash
# WSL
docker compose exec -T db pg_dump -U nexora -Fc nexora > "backups/nexora-$(date +%F).dump"
sha256sum "backups/nexora-$(date +%F).dump" > "backups/nexora-$(date +%F).dump.sha256"

# Encrypt before it leaves the machine (optional but recommended)
age -r <recipient> -o "backups/nexora-$(date +%F).dump.age" "backups/nexora-$(date +%F).dump"
```

Retention: 14 daily, 8 weekly, 12 monthly. A verification job restores the latest dump into a scratch database and compares table counts.

### 6.2 Restore drill (must be rehearsed, not assumed)

```bash
docker compose stop api worker
docker compose exec -T db dropdb -U nexora nexora
docker compose exec -T db createdb -U nexora nexora
docker compose exec -T db pg_restore -U nexora -d nexora --clean --if-exists < backups/nexora-2026-12-08.dump
docker compose exec api alembic current
docker compose start api worker
curl -s localhost:8000/api/v1/system/health
```

Expected: `status: ok`, row counts match the pre-restore snapshot recorded in `backups/manifest.json`.

---

## 7. Optional remote deployment (VPS)

**Only with explicit user approval and a cost check.** Do not create cloud resources autonomously.

| Component | Recommendation | Cost |
|-----------|----------------|------|
| API + worker | 1 vCPU / 2 GB VPS (Hetzner CX22-class) | ~€4–6/mo |
| Postgres | same VPS, Docker volume | included |
| Web | same VPS or Vercel free tier | $0 |
| TLS | Caddy automatic HTTPS | $0 |
| Backups | local + encrypted object storage | ~$1/mo |

**Hard rules for remote:**
1. `deployment_scope=cloud` → local-control tools are disabled server-side.
2. Health/finance tables excluded from sync unless explicitly enabled.
3. Postgres never exposed publicly; only the API via Caddy.
4. Fail2ban + SSH keys only + no password auth.
5. `SESSION_COOKIE_SECURE=true`, HSTS on.

---

## 8. Upgrade procedure

```bash
git pull
docker compose build
docker compose exec api alembic upgrade head
docker compose up -d
docker compose exec api pytest -m "not e2e"   # smoke
curl -s localhost:8000/api/v1/system/health
```

Rollback: `git checkout <previous-tag>`, restore the pre-upgrade dump if the migration was destructive (all migrations must state their reversibility).

---

## 9. Incident runbook (one page)

| Symptom | First check | Action |
|---------|-------------|--------|
| 503 on `/system/health` | `docker compose ps`, `logs db` | restart unhealthy service; check disk |
| Login loop | cookie `Secure` flag vs http | set `SESSION_COOKIE_SECURE=false` locally |
| "Master key invalid" | `.env` length/format | regenerate **only** if data can be re-encrypted; otherwise restore key |
| LLM 401 | provider key in Settings | re-enter key; check `ai_providers.health_status` |
| Agent offline | Windows service / pairing | restart agent; re-pair if token revoked |
| Disk full | `df -h`, `docker system df` | prune images, move volumes, expand disk |
| Suspected compromise | `audit_log` recent denials | `POST /autonomy/pause`, `logout-all`, rotate keys |

---

## 10. Deployment acceptance checklist

- [ ] `.env` exists, is git-ignored, contains no placeholder secrets
- [ ] `docker compose up -d` → all services healthy
- [ ] `alembic upgrade head` from empty DB succeeds
- [ ] Owner account created; login/logout verified in a browser
- [ ] `GET /system/health` returns real dependency status
- [ ] Backup created **and** restore drill passed
- [ ] Logs are JSON and contain no secrets
- [ ] Ports bound to loopback only (`docker compose ps` / `netstat`)
- [ ] `pytest` and `npm test` pass
- [ ] Evidence recorded in `IMPLEMENTATION_STATUS.md`
