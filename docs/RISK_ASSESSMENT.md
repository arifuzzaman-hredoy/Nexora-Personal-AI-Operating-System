# NEXORA — Risk Assessment

**Scale:** Likelihood (L) and Impact (I) 1–5. Score = L × I. Anything ≥ 12 requires an owner action before the related phase.

---

## 1. Environment and infrastructure risks

| ID | Risk | L | I | Score | Mitigation | Owner |
|----|------|---|---|-------|------------|-------|
| R1 | **`C:` drive fills up** (11.6 GB free; Docker vhdx already 45.5 GB) | 5 | 5 | **25** | Relocate Docker disk image to `G:`; keep all volumes on `G:`; alert at < 10 GB; prune images monthly | User |
| R2 | WSL limited to 6 GB RAM → OOM during builds | 3 | 3 | 9 | Raise to 8 GB in `.wslconfig`; run Compose from WSL with build concurrency 1 | User |
| R3 | Docker daemon not running / Desktop instability | 3 | 3 | 9 | Start before work; document native-dev fallback (local Postgres) | Both |
| R4 | No GPU → local LLM impossible | 5 | 2 | 10 | Cloud-first AI gateway; local models explicitly out of scope on this machine | Architect |
| R5 | Machine is a laptop — sleep/reboot kills long jobs | 4 | 2 | 8 | Jobs are resumable; no assumption of uptime; scheduler catches up on start | Architect |
| R6 | Windows path length / spaces in `G:\My Skill Learn Plan\…` | 3 | 3 | 9 | Enable long paths; avoid deep nesting; test toolchain early in Phase 2 | Architect |

---

## 2. Technical risks

| ID | Risk | L | I | Score | Mitigation |
|----|------|---|---|-------|------------|
| R7 | **Scope explosion** — 15 modules + 20 agents + 5 interfaces is 9–14 months of work | 5 | 5 | **25** | Strict phase gates; MVP first; modules are incremental; "what will not be built" list is binding |
| R8 | Prompt injection triggers a dangerous tool | 3 | 5 | 15 | Code-level permission gates, approval hashes, tool allowlists, injection corpus in CI |
| R9 | AI hallucinated personal facts contaminate memory | 4 | 4 | 16 | `verification_status` enforced at the DB layer; AI facts always `unverified`; citations required |
| R10 | LLM provider API/SDK breaking change | 4 | 3 | 12 | Adapter isolation, pinned SDKs, contract tests with fakes, fallback provider |
| R11 | Cost overrun from agent loops | 3 | 3 | 9 | Per-run token/cost ceiling, per-day budget, fallback to cheaper tier, cost dashboard |
| R12 | Windows UI automation brittleness (DPI, focus, timing) | 4 | 3 | 12 | Prefer APIs over UI; capability flags; explicit "unsupported app" errors; no silent retries of clicks |
| R13 | pgvector recall/latency degrades with corpus growth | 2 | 3 | 6 | HNSW tuning; 1024-dim for bulk chunks; benchmark at 100k chunks |
| R14 | Data corruption during migration | 2 | 5 | 10 | Reversible migrations, pre-migration dump, restore drill |
| R15 | Single-user auth is over-engineered or under-engineered | 3 | 4 | 12 | Keep session auth simple but auditable; security matrix tests; no custom crypto |
| R16 | Frontend/backend contract drift | 3 | 3 | 9 | Generated OpenAPI types + CI diff check |

---

## 3. Security and privacy risks

| ID | Risk | L | I | Score | Mitigation |
|----|------|---|---|-------|------------|
| R17 | Health/financial data leaks via an agent scope bug | 2 | 5 | 10 | Deny-by-default scopes, scope-filtered retrieval, column encryption, authz matrix tests |
| R18 | API key exposure in logs / error messages | 3 | 5 | 15 | Redaction processor, `SecretStr`, log-scan test, masked API responses |
| R19 | Local agent token theft → remote control of the PC | 2 | 5 | 10 | Hashed tokens, per-action signatures, expiry, capability limits, revocation, panic hotkey |
| R20 | Session theft via XSS | 2 | 4 | 8 | httpOnly cookies, CSP, sanitized markdown, no raw HTML |
| R21 | Supply-chain compromise (npm/PyPI) | 3 | 4 | 12 | Lockfiles, `pip-audit`, `npm audit`, minimal deps, no postinstall scripts where avoidable |
| R22 | Backups stolen from disk | 2 | 5 | 10 | Encrypt dumps (`age`), restrict ACLs, optional offsite encrypted copy |
| R23 | Over-broad autonomy grant by the user | 3 | 4 | 12 | Default `manual` mode; L5 always confirms; standing grants have boundaries + expiry |
| R24 | Cloud provider retains prompts | 3 | 3 | 9 | Per-provider consent, redaction of sensitive fields before send, local-only mode option |

---

## 4. Product and human risks

| ID | Risk | L | I | Score | Mitigation |
|----|------|---|---|-------|------------|
| R25 | Unrealistic expectations ("it will run my life") | 4 | 3 | 12 | Honest status docs; no fake green checkmarks; limitations section in every doc |
| R26 | Metric theatre (fake productivity/health scores) | 3 | 4 | 12 | `metric_definitions` with published formulas; no composite score without inputs |
| R27 | Burnout / abandoned project | 4 | 4 | 16 | MVP in 10–12 weeks; visible wins each phase; modular so partial value is real |
| R28 | Legal/medical overreach (health advice) | 2 | 5 | 10 | Explicit non-medical disclaimer; no diagnosis; trend reporting only |
| R29 | Financial overreach | 1 | 5 | 5 | No transaction capability exists in the codebase; read/record only |
| R30 | User's real data used in tests | 2 | 5 | 10 | Synthetic personas only; enforced by test-data policy |

---

## 5. Top 5 risks and required actions

| Rank | Risk | Action before Phase 2 |
|------|------|------------------------|
| 1 | R1 disk exhaustion | Relocate Docker data root to `G:`; confirm ≥ 20 GB free on `G:` |
| 2 | R7 scope explosion | Freeze MVP scope to Phases 2–4 + Productivity/Academic/Goals |
| 3 | R9 hallucinated facts | Memory write policy implemented **before** chat is enabled |
| 4 | R18 key leakage | Redaction + log-scan test in the first backend commit |
| 5 | R8 prompt injection | Permission gate implemented in the tool registry before the first mutating tool |

---

## 6. Risk review cadence

- Reviewed at the start of every phase and recorded in `IMPLEMENTATION_STATUS.md`.
- Any risk that materializes gets an entry in `CHANGELOG.md` under "Known issues".
- New risks discovered during implementation are added here with a date, not silently absorbed.
