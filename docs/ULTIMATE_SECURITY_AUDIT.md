# ULTIMATE SECURITY AUDIT — MISSIONS 16.2–25

**Date:** 2026-12-10
**Scope:** API, web app, Windows Local Agent, Telegram integration, memory, voice,
mobile shell, desktop shell, CI.
**Method:** code read, targeted tests, static checks, migration inspection. No live
penetration test against production was performed and **nothing was deployed**.
**Overall verdict:** security-critical server controls are solid; remaining risk is
concentrated in OAuth/SSRF edges, distributed rate limiting, the unbuilt mobile/desktop
shells, and owner-side credential hygiene.

Legend: **COMPLETE** / **PARTIAL** / **BLOCKED** / **OWNER ACTION REQUIRED**.

---

## 1. Control matrix

| # | Control | Status | Evidence / notes |
|---|---|---|---|
| 1 | Session authentication | COMPLETE | HttpOnly cookies, hashed session tokens, expiry, rotation on login, server-side revocation. |
| 2 | CSRF | COMPLETE | Double-submit token; all mutating routes use `CsrfProtected`; tests assert a missing token returns 403. |
| 3 | Owner isolation | COMPLETE | Every query is scoped by `user_id`; cross-owner tests exist for memory, tasks, agent and search. |
| 4 | Reauthentication (L3) | COMPLETE | L3 tasks require a single-use reauth grant tied to the session; grant is cleared after use. L2 requires approval only, by design. |
| 5 | Risk model L0–L3 | COMPLETE | Server-side catalogue (`agent_policy.py`); L0 reads, L1 queued directly, L2/L3 blocked until approval. AI output cannot approve or downgrade. |
| 6 | Agent task idempotency | COMPLETE (fixed) | New `UniqueConstraint(user_id, idempotency_key)` + migration `0009`; API catches `IntegrityError` and returns the existing row. Closes a concurrent double-enqueue race. |
| 7 | Agent claim / replay | COMPLETE | `FOR UPDATE SKIP LOCKED` claim, status-guarded result submission, exactly-once outcome. |
| 8 | Stale task recovery | COMPLETE (fixed) | Tasks stuck in `executing` > 15 min are marked `failed` (`TASK_STALE`), never silently re-run; cancel now accepts `executing`. |
| 9 | Audit trail | COMPLETE | Hash-chained events, actor/outcome/level, redaction before persistence; new events: memory purge/import/export, study plan applied, stale reclaim, rate-limit denials. |
| 10 | Secret redaction | COMPLETE | Central redaction guard; unit tests (`test_redaction_guard.py`). |
| 11 | Sensitive memory | COMPLETE | AES-GCM at rest via `SecretBox`, excluded from list/search/export unless explicitly requested and audited. |
| 12 | Path confinement (agent) | COMPLETE | `resolve_confined` rejects outside roots, protected names (`.git`, `.venv`, `node_modules`) and system prefixes; unit tests. |
| 13 | Command execution (agent) | COMPLETE (fixed) | `terminal.run` now uses an exact argv allowlist with `shell=False`; `;`, `&&`, `|`, redirection and extra flags are refused. Adversarial tests added. |
| 14 | Protected processes | COMPLETE | Focus/type/close refused for LSASS, Winlogon, services, etc.; tests. |
| 15 | Upload validation (agent) | COMPLETE (fixed) | Confined to allowed roots, must exist, 100 MB cap. Upload stays L2 (owner approval). |
| 16 | Download handling (agent) | COMPLETE (fixed) | Downloads only to `<allowed_root>/nexora-downloads`; new `browser.list_downloads` returns metadata only and flags executables; files are never opened or executed. |
| 17 | Browser engine isolation | COMPLETE | Dedicated NEXORA profile, CDP on loopback, no `execute_js` capability, URL scheme allowlist (http/https), selector length/validation. |
| 18 | Untrusted content / prompt injection | PARTIAL | Content is never treated as instructions and no browser/Telegram content can approve an action; defense is architectural + unit-tested, not fuzz-tested against a live malicious site. |
| 19 | Telegram approvals | COMPLETE | Only UUID task IDs are accepted; natural-language yes/no (typos, Bangla/Banglish) maps to a task ID; web-only proposals can never execute from Telegram; dedupe ledger + retention. |
| 20 | Voice consent / privacy | PARTIAL | Mic starts only on explicit click or explicit wake-word toggle; no background capture. Server voice status now fixed to include env keys and to stop claiming "on-device". Browser vendor cloud STT is disclosed. |
| 21 | Mobile shell storage | COMPLETE (fixed) | `allowBackup=false`; `usesCleartextTraffic=false`; INTERNET + optional RECORD_AUDIO only. |
| 22 | Desktop shell attack surface | PARTIAL | No IPC/fs/shell plugins; CSP allows `unsafe-inline`/`unsafe-eval` for the remote app. Installer/signing/updater still absent. |
| 23 | OAuth PKCE / state / callback | PARTIAL | GitHub path is implemented; other providers are labelled mocks. Live token exchange/refresh requires owner credentials. |
| 24 | SSRF on provider `base_url` / `open_url` | PARTIAL | URL scheme checks and localhost handling exist, but no exhaustive private-IP/DNS-rebinding block. |
| 25 | Rate limiting | PARTIAL | Per-session in-process limits (tasks 60/min, memory write 30, memory search 60, chat/voice limits). No shared Redis store; multi-instance deployments would not share counters. |
| 26 | Dependency / secret scanning | PARTIAL | CI runs gitleaks, `pip-audit`, `npm audit`, but the audits are currently `|| true` (non-blocking). Gitleaks failures should be made blocking. |
| 27 | TLS / transport | COMPLETE | HTTPS-only production origins, secure cookies, HSTS at the edge; agent uses system CA store (no pinning). |
| 28 | Logging hygiene | PARTIAL (improved) | Agent now logs to `%LOCALAPPDATA%\NEXORA\agent.log` under autostart; no rotation/levels/structured fields. Server logs are structured and redacted. |

---

## 2. Changes made by this mission

| Change | File(s) |
|---|---|
| Idempotency unique constraint + dedupe migration | `app/modules/computer/models.py`, `alembic/versions/0009_agent_task_idempotency.py` |
| `IntegrityError` fallback + task-create rate limit | `app/api/v1/computer_agent.py` |
| Stale `executing` reclaim, cancel executing | `app/api/v1/computer_agent.py` |
| Exact-argv terminal execution (`shell=False`) | `apps/local-agent/nexora_agent.py` |
| Upload size/confinement helper, download metadata listing | `apps/local-agent/nexora_agent.py`, `app/modules/computer/agent_policy.py` |
| Heartbeat thread + graceful stop | `apps/local-agent/nexora_agent.py` |
| Autostart log path actually passed to the agent | `apps/local-agent/install_autostart.ps1` |
| Memory expiry filtering + purge endpoint | `app/modules/memory/search.py`, `service.py`, `app/api/v1/memory.py` |
| Memory export/import (sensitive excluded by default) | `app/api/v1/memory.py`, `schemas_memory.py` |
| Mobile shell backup/cleartext/RECORD_AUDIO, Java 17 pin | `apps/mobile-capacitor/android/...` |
| Mobile navigation + notification access | `apps/web/components/app-shell.tsx` |
| Explicit wake-word toggle (opt-in, visible indicator) | `apps/web/components/chat/voice-controls.tsx` |
| Proactive scan opt-in flag | `app/core/config.py`, `app/modules/workflows/scheduler.py` |

---

## 3. Verification performed

- Ruff: **pass**. Mypy: **pass (140 files)**.
- Targeted suites: memory, life, computer agent, local-agent core — **pass**.
- Full backend suite: see `docs/ULTIMATE_MASTER_FINAL_REPORT.md` for the final count.
- Frontend typecheck/tests/build: see final report.
- Negative tests added: shell chaining/extra args, path escape, upload too large,
  executable download flag, duplicate idempotency constraint, concurrent task claim,
  expired-memory invisibility + purge, double study-plan apply.

---

## 4. Residual risks (honest)

1. **OAuth providers:** real authorization-code exchange, PKCE verifier storage and
   refresh rotation exist only for GitHub. Other integrations are mocks and must not
   be presented as live.
2. **SSRF:** `base_url`/URL opening still accepts public URLs by scheme only; a
   determined attacker able to write provider settings could target internal
   addresses. Mitigation: owner-only settings + audit; full allowlist/private-IP
   blocking is not implemented.
3. **Rate limiting:** in-process only. A second API replica does not share counters.
4. **Live browser threats:** no real malicious-page injection run was performed;
   the guarantee is "content cannot approve/downgrade and JS execution is absent",
   not "all prompt injection is impossible".
5. **Mobile/desktop artifacts:** no signed installer/APK was produced; the shells
   load the remote app and inherit browser-side risks.
6. **Owner credentials:** rotation was deferred. Any previously exposed secret must
   be treated as compromised; remove the temporary password file.
7. **Audit retention:** the hash chain is append-only from the app's perspective, but
   no off-box/WORM copy exists.
8. **Dependency audits** are advisory in CI; a vulnerable transitive package could
   merge without failing the build.

---

## 5. Owner actions required

- Rotate credentials/API keys exposed before this mission; delete
  `C:\Users\USER\AppData\Local\Temp\opencode\nexora-new-password.txt` after use.
- Decide whether to enable the scheduler and proactive scan
  (`NEXORA_ENABLE_SCHEDULER`, `NEXORA_ENABLE_PROACTIVE_SCAN`); both default off.
- Provide OAuth app credentials if live non-GitHub integrations are required.
- Install Android SDK/JDK 21 (or keep the Java 17 pin) before attempting an APK.
- Treat the desktop build as unsigned until a certificate is available.
- Review `|| true` on dependency audits and make them blocking when ready.
