# MISSION 22 — PROACTIVE AI & LOCAL AGENT HARDENING

**Status:** PARTIAL (security/reliability hardening COMPLETE; scheduling enhancements PARTIAL)
**Date:** 2026-12-10
**No commit, push or deploy.**

---

## 1. Objective

Make proactive/background behaviour opt-in and safe, and remove the highest-severity
reliability/security defects in the Windows Local Agent and its task queue.

---

## 2. Audit findings

| Finding | Severity | Status |
|---|---|---|
| `terminal.run` validated a prefix then ran with `shell=True` | High — command injection | **Fixed** |
| Crashed agent left tasks `executing` forever; cancel rejected them | High — queue deadlock | **Fixed** |
| Concurrent idempotent task creation could enqueue duplicates | Medium — duplicate side effects | **Fixed (DB constraint)** |
| No heartbeat while a long task runs → device appears offline | Medium | **Fixed (daemon thread)** |
| Autostart passed no `--log`; `pythonw` discarded output | Medium — no diagnostics | **Fixed** |
| Proactive scan only ran manually | Product gap | **Fixed (opt-in flag)** |
| No per-job timezone; no retry policy for scheduled jobs | Product gap | Not implemented |
| `agent_policy` had no download-listing capability | Product/security gap | **Fixed (metadata-only)** |
| Recently exposed credentials | Owner action | Deferred by owner |

---

## 3. What was implemented

### 3.1 Exact-argv terminal execution (high severity)

`apps/local-agent/nexora_agent.py`:
- `TERMINAL_ALLOWLIST` is parsed once into `TERMINAL_ARGV` with `shlex.split`;
- `terminal_run` normalizes, parses, and requires an **exact tuple match**;
- execution uses `subprocess.run(argv, shell=False, …)`;
- `;`, `&&`, `|`, redirection, `-c` overrides and any extra argument are refused.

Adversarial unit tests cover shell chaining and extra flags. The capability remains
L2 (approval) and the approval preview shows the exact command.

### 3.2 Stale task recovery and cancellation

`apps/api/app/api/v1/computer_agent.py`:
- `STALE_EXECUTING = 15 minutes`;
- on poll, tasks claimed but not reported are marked `failed` with
  `TASK_STALE` and audited (`computer.task.reclaimed`);
- they are **not** re-queued: re-running an unknown action could duplicate a side
  effect;
- `cancel` now accepts `pending_approval`, `queued` and `executing`.

### 3.3 Idempotency under concurrency

- `UniqueConstraint(user_id, idempotency_key)` on `agent_tasks`;
- migration `0009` removes pre-existing duplicate keys (keeps the oldest row, nulls
  the others) before adding the constraint;
- API catches `IntegrityError`, rolls back, and returns the winning row;
- task creation has a 60/min per-session rate limit.

The regression test asserts the DB constraint itself rejects a duplicate row rather
than relying on a timing-sensitive race.

### 3.4 Heartbeat and shutdown

- `HeartbeatThread` sends the existing heartbeat every ≥30 s while the synchronous
  main loop executes a long task;
- started after config load, stopped in `finally`;
- browser session and single-instance lock are still released on exit.

### 3.5 Autostart diagnostics

`install_autostart.ps1` now passes `--log "%LOCALAPPDATA%\NEXORA\agent.log"` to the
shortcut and prints the log path in `-Status`. Under `pythonw` output is no longer
discarded.

### 3.6 Proactive opt-in

`app/core/config.py` adds `NEXORA_ENABLE_PROACTIVE_SCAN` (default **false**).
When both scheduler and scan flags are enabled, the worker runs `proactive.scan` for
each owner; it creates suggestions/notifications only and never executes an action.
No scan runs by default and there is no hidden background activity.

### 3.7 Download/upload validation

- uploads must resolve inside allowed roots, must exist, and are capped at 100 MB;
- `browser.list_downloads` reports name/size/mtime plus an `executable` flag for
  risky extensions (`.exe`, `.ps1`, `.bat`, …); it never opens files;
- downloads go only to `<allowed_root>/nexora-downloads`.

---

## 4. Tests

- `tests/unit/test_local_agent_core.py`: terminal injection, upload confinement/size,
  executable download flag, single-instance lock, protected processes, path
  confinement, browser URL/selector validation, catalogue.
- `tests/integration/test_computer_agent.py`: pairing, revocation, authz, L1
  execution, atomic claim, idempotency constraint, L2/L3 approval + reauth, cancel
  (now executing), expiry, pause, unknown capability, cross-owner, Telegram approval
  rules, browser risk levels.
- Ruff/Mypy clean; full-suite result in the final report.

---

## 5. Limitations

1. Scheduling still has no per-job timezone or retry/backoff policy; a failed run is
   recorded, not retried.
2. Proactive scan is a leaf feature; there is no digest/email/web-push delivery.
3. Stale reclaim is poll-triggered (no independent watchdog), so it runs when the
   agent next polls.
4. No agent log rotation/levels and no task-level retry by design.
5. Heartbeat is a daemon thread, not a separate process; a hard freeze still relies
   on stale reclaim.
6. Live malicious-page/command tests were not executed; validation is code-level.

---

## 6. Files

- `apps/api/app/api/v1/computer_agent.py`
- `apps/api/app/modules/computer/models.py`
- `apps/api/app/modules/computer/agent_policy.py`
- `apps/api/alembic/versions/0009_agent_task_idempotency.py`
- `apps/api/app/core/config.py`
- `apps/api/app/modules/workflows/scheduler.py`
- `apps/local-agent/nexora_agent.py`
- `apps/local-agent/install_autostart.ps1`
- `apps/local-agent/README.md`
- `apps/api/tests/unit/test_local_agent_core.py`
- `apps/api/tests/integration/test_computer_agent.py`
