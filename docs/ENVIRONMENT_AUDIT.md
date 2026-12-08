# NEXORA — Phase 0 Environment Audit

**Audit date:** 2026-12-08
**Auditor:** NEXORA build agent
**Working directory:** `G:\My Skill Learn Plan\Technology\FDE`
**Scope:** Read-only inspection. No files were modified, no services were started, no credentials were read or printed.

---

## 1. Executive summary

The machine can host NEXORA's development stack, but there are **three hard constraints** that change the deployment plan:

| # | Constraint | Measured | Impact |
|---|------------|----------|--------|
| 1 | Windows system drive is nearly full | `C:` 11.6 GB free of 300 GB | Postgres + Docker images + `node_modules` cannot live on `C:`. Docker's WSL disk image alone is already 45.5 GB. |
| 2 | Docker daemon is not running | `npipe:////./pipe/dockerDesktopLinuxEngine` unreachable | Container-based DB/services unavailable until Docker Desktop is started. Phase 2 must degrade gracefully to a local Postgres install. |
| 3 | No GPU, 6 GB WSL RAM | Radeon iGPU, no CUDA; WSL2 sees 6 GB | Local LLM inference is not viable for anything beyond tiny models. AI must be cloud-first via the provider gateway. |

No API keys, tokens, or cloud credentials are present in the environment. No `.env` files exist. Nothing was committed anywhere.

---

## 2. Hardware inventory

| Item | Value |
|------|-------|
| Device | Lenovo 82YY |
| CPU | AMD Ryzen 5 7430U — 6 cores / 12 threads |
| RAM (host) | 14.86 GB usable (16 GB) |
| GPU | AMD Radeon integrated — **no CUDA, no ROCm, no NVIDIA passthrough in WSL** |
| Disk `C:` | 300 GB total — **11.6 GB free (critical)** |
| Disk `G:` | 174.8 GB total — 26.6 GB free (project drive) |
| WSL virtual disk | 1007 GB visible, 941 GB free inside ext4 (sparse vhdx, **physically on `C:`**) |

> The 941 GB "free" inside WSL is misleading: the ext4 vhdx grows on `C:`. Writing 50 GB of Docker volumes inside WSL will exhaust `C:`. This is the single largest operational risk.

---

## 3. Operating system and shells

| Component | Version / state |
|-----------|-----------------|
| Windows | Windows 11 (PowerShell 7 `pwsh` as agent shell) |
| WSL2 kernel | `6.6.87.2-microsoft-standard-WSL2` |
| WSL networking | `mirrored`, `dnsTunneling=true`, `autoProxy=true`, `firewall=true` |
| WSL systemd | enabled (`systemd=true`) |
| WSL distros | `Ubuntu` (default, stopped), `kali-linux`, `archlinux`, `docker-desktop` |
| WSL default user | `hredoy` |
| `/mnt/g` | mounted and writable |

---

## 4. Toolchain inventory

| Tool | Windows | WSL Ubuntu | Status |
|------|---------|-----------|--------|
| Node.js | 22.22.0 | 22.22.1 | ✅ Matches Next.js 16 requirement (`>=20.9`) |
| npm | 10.9.4 | — | ✅ |
| pnpm | not installed | not installed | ⚠️ Optional; corepack 0.34 present |
| Python | 3.14.3 | 3.14.4 | ⚠️ Very new; backend will pin **3.12/3.13** in Docker |
| pip | not on PATH (`python -m pip` only) | present | ⚠️ Use venv + `python -m pip` or `uv` |
| uv | not installed | not installed | ⚠️ Recommended install (fast, lockfile) |
| Git | 2.55.0.windows.3 | 2.53.0 | ✅ |
| Docker CLI | 29.9.2 | 29.9.2 | ✅ CLI present |
| Docker Compose | v5.6.1 | — | ✅ |
| Docker daemon | **STOPPED** | n/a | ❌ Blocker for containers |
| VS Code | 1.149.0 | — | ✅ |
| Vercel CLI | 67.0.0 (global) | — | ✅ |
| Ollama | not installed | not installed | ➖ Not recommended (no GPU) |

---

## 5. Git state

| Item | Value |
|------|-------|
| Global `user.name` | **not set** |
| Global `user.email` | **not set** |
| `init.defaultBranch` | not set (defaults to `master`) |
| Repository in working dir | **none** — directory is empty |

> Commits require an identity. NEXORA will use a **repo-local** identity (`NEXORA Builder <nexora@localhost>`) unless the user overrides it. Global config is left untouched.

---

## 6. Existing project analysis

The working directory `G:\My Skill Learn Plan\Technology\FDE` is **completely empty**. There is nothing to reuse, nothing to overwrite, and no risk of damaging prior work.

Sibling directories (names only, contents **not** read — they are personal learning material and out of scope):

```
Technology/  AI & Automation, Cloud & DevOps, Cyber Security, FDE, Programming, Web Development
```

**Reuse decision:** No existing code is reused. NEXORA starts clean. The sibling folders may later become *content sources* for the Knowledge module, but only with explicit per-folder authorization.

**Ports:** 3000, 3001, 5432, 6379, 8000, 8080, 11434 are all free.

---

## 7. Credentials and integrations

| Integration | Env var present? | State |
|-------------|------------------|-------|
| OpenAI | no | Not configured |
| Anthropic | no | Not configured |
| Google Gemini | no | Not configured |
| AWS | no | Not configured |
| Cloudflare | no | Not configured |
| Vercel | CLI installed, no token | Not configured |
| GitHub | no token | Not configured |
| Database | no | Will be generated locally |

**Consequence:** every external integration ships as a *tested adapter interface with a `not_configured` status*, never as a fake success. Phase 7 requires the user to supply keys through the settings UI.

---

## 8. Resource budget vs. NEXORA requirements

| Service | RAM | Disk | Verdict |
|---------|-----|------|---------|
| PostgreSQL 18 + pgvector | ~250 MB | ~300 MB + data | ✅ Fits |
| FastAPI (uvicorn, 2 workers) | ~200 MB | ~150 MB | ✅ Fits |
| Next.js dev server | ~600 MB | ~500 MB `node_modules` | ✅ Fits |
| Redis (optional, Phase 8) | ~50 MB | ~30 MB | ✅ Fits |
| Playwright Chromium | ~400 MB | ~350 MB | ⚠️ Tight, install on demand |
| Local LLM (7B) | 5–8 GB | 4–8 GB | ❌ Not viable |
| Docker Desktop overhead | ~1.5 GB | 45.5 GB already | ⚠️ Disk risk |

---

## 9. Recommended environment layout

```
Windows host
├── G:\My Skill Learn Plan\Technology\FDE        ← repo, node_modules, venv  (26.6 GB free)
│   ├── apps/api            FastAPI backend
│   ├── apps/web            Next.js dashboard
│   └── apps/local-agent    Windows-side automation agent
├── Docker Desktop
│   └── data-root  →  G:\DockerData             ← MUST be relocated off C:
└── WSL Ubuntu
    └── /mnt/g/...            run compose from here
```

**Required pre-flight actions (user-owned, not done by the agent):**

1. Start Docker Desktop (or accept the no-Docker fallback).
2. Free at least 15 GB on `C:` **or** relocate the Docker WSL disk image to `G:`.
3. Optionally raise WSL memory to 8 GB in `%USERPROFILE%\.wslconfig` (`memory=8GB`).
4. Provide at least one LLM API key in Phase 3.

---

## 10. What the audit deliberately did not do

- Did not read the contents of sibling personal folders.
- Did not print, copy, or transmit any credential (none existed).
- Did not install packages, start containers, or create cloud resources.
- Did not modify Git global config, `PATH`, or WSL settings.
- Did not create any paid resource.

---

## 11. Verification commands (reproducible)

```powershell
# Windows
Get-CimInstance Win32_ComputerSystem | Select Manufacturer,Model,TotalPhysicalMemory
Get-PSDrive C,G
node --version; npm --version; python --version; git --version
docker version; docker compose version

# WSL
wsl -l -v
wsl -e bash -lc "uname -a; free -g; df -h /; python3 --version; node --version"
```
