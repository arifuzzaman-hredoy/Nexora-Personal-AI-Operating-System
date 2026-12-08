# Phase 5 — Computer Control & Autonomous Execution

**Status:** PARTIALLY COMPLETE (secure architecture + controlled adapters + workflow + scheduler implemented + tested; live browser + cloud verification pending; no unrestricted remote control)

**Principles.** Permission-controlled, not unrestricted remote control. Every
operation passes through the **central tool registry + permission system**;
nothing retrieved (webpage, document, memory, tool output, integration payload)
can grant permissions or bypass approvals; human retains final control; honest
MOCKED / PARTIALLY COMPLETE / pending verification status; **no Phase 6**.

## Computer-control architecture

Provider-based. Common `ComputerProvider` interface for all adapters.

```python
class ComputerProvider(Protocol):
    name: str
    kind: str
    async def health_check(self) -> ProviderInfo: ...
    async def inspect_status(self) -> dict[str, Any]: ...
```

Adapters:

| Adapter | Scope |
|---------|-------|
| `FileSystemProvider` | confined file-system operations |
| `TerminalProvider` | controlled command execution |
| `BrowserProvider` + `MockBrowserProvider` + `PlaywrightBrowserProvider` | controlled browser automation |
| `ApplicationProvider` | authorized application workflows |
| `DevelopmentProvider` | development-environment management |
| `CloudProvider` | read-only cloud + server inspection |

**Central enforcement.** `app.ai.tools.registry.ToolRegistry.invoke()`:

- strict arg validation (Pydantic; `extra="forbid"`; no echoed secrets in
  errors); unknown tool rejection; `is_enabled`;
- permission `L0`-`L5` (`OBSERVE` / `ANALYZE` / `PLAN` / `EXECUTE_APPROVED` /
  `EXECUTE_ROUTINE` / `HIGH_IMPACT`); mode; owner; `approved=True` only after
  approval; no `sudo`-style escape;
- **mutating tools always require `approved` + matching `proposal`**;
  `proposal.args_hash` recomputed; `proposal.tool` match; `status=approved`;
  **single-use**; **expiration**; **replay rejection** (`PROPOSAL_MISMATCH` /
  `PROPOSAL_NOT_APPROVED` / `PROPOSAL_EXPIRED` / `PROPOSAL_ALREADY...` /
  `PROPOSAL_STALE`); `args_hash` tamper rejection; proposal scope; no
  execution from retrieved content;
- **emergency stop** (`AUTONOMY_PAUSED`); cancellation; per-tool timeout;
  audit + `tool_executions`; secret redaction; no secret leakage;
- **re-authentication for sensitive actions**: approval endpoints require
  `X-Reauth-Token` (`session_service.reauth_valid`); reauth grant
  **single-use** + expiry; consumed even when tool fails; `REAUTH_REQUIRED`.
- **CSRF** on every mutating API; ownership scoping; cross-user isolation.

**API.** `GET /computer/status`, `/processes`, `/allowed-directories`,
`POST /computer/invoke`, `GET /computer/approvals`, `POST /computer/emergency-stop`;
console calls registry; mutating console actions create proposals, **nothing
runs without approval**; approve/reject + re-auth via `/approvals` +
`/approvals/{id}/approve` + `X-Reauth-Token`.

## File-system management

Operations (mutating ones approval-gated): **authorized directory browsing**;
**file search**; **file metadata**; **read files**; **create files**; **edit
files**; **rename**; **move**; **copy**; **create folders**; **archive**
(`.zip`); **backups before risky modifications** (timestamped backups in
`.nexora_backups` inside an allowlisted root; backup before edit / rename /
move / overwriting); no overwriting; **no delete**; **no auto-move of important
files**; no directory move; no execution.

Security:

- **Explicit directory allowlists** (`NEXORA_COMPUTER_ALLOWED_DIRECTORIES`;
  default = NEXORA repo root only); per-path containment check; relative
  paths anchored to an allowlisted root; allowlisted directory listing does
  not scan anything else.
- **Path traversal protection**: `..` rejection; NUL rejection; `~`
  rejection; `Path.resolve`; `os.path.realpath`; root containment; **symlink
  escape** rejection; absolute-path checks.
- **Protected system directories**: Windows `C:\Windows`, `Program Files`,
  `Program Files (x86)`, `ProgramData`, `Users\Public`, `$Recycle.Bin`, user
  `AppData`, `.ssh`, `.aws`, `.azure`, `.gnupg`, `.kube`, `.docker`; POSIX
  `/etc`, `/bin`, `/sbin`, `/usr`, `/boot`, `/proc`, `/sys`, `/dev`, `/var`,
  `/root`, `/lib`, `/lib64`, `/opt`, `/system`, `/private`, ...; repo
  `.git`, `.hg`, `.svn`; protected scan-dir pruning.
- **No arbitrary private-folder scanning**: operations confined to
  allowlisted roots; `$HOME` root rejected; no whole-disk; no background
  crawling; hidden scan-dir pruning.
- **Secret files blocked**: `.env`, `.env.*`, `*.pem`, `*.key`, `*.p12`,
  `*.pfx`, `id_rsa`, `id_ed25519`, `id_ecdsa`, `id_dsa`, `credentials`,
  `credentials.json`, `secrets*`, `*.secret`, `.npmrc`, `.pypirc`, `.netrc`,
  `.htpasswd`, keystore / jks, appsettings.*.json; secret dirs; output
  scrubbed.
- Size caps; binary rejection; read output `untrusted=true`; read output
  secrets scrubbed; search skips protected + secret + protected dirs.

## Terminal & command execution

**No unrestricted shell.** `shell=False`. No `sh -c`, `bash -c`, `cmd /c`,
`powershell -enc`, `Invoke-Expression`, `iex`, `eval`, piping to shell,
`sudo`, `su`, `runas`. No command injection: `;`, `|`, `&`, `>`, `<`, backtick,
`$(`, newline, NUL rejected in command + args; no output redirection; no
extra args that inject (`-c`, `-e`, `--exec`, `--output`, `-o`, `--force`,
`--hard`, `--push`, `--receive-pack`, `--upload-pack`, `-C`, `--config`,
`npm publish`, `git push`, `git reset`, `git clean`, `git checkout`,
`git restore`, `git add`, `git rm`, `git mv`, `git clone`, `git pull`,
`git fetch`, `git remote add`, `git remote` (except read-only `-v`), `git
commit` in *terminal*; `git commit` exists only as separate approval-gated
`dev.git_commit`, **no `git push`**; no `docker`, `kubectl`, `terraform`,
`pip`, `apt`, `brew`, `winget`, `choco`, `scoop`, `curl`, `wget`, `iwr`, `nc`,
`ssh`, `scp`, `ftp`, `telnet`, `kill`, `taskkill`, `rm`, `del`, `format`,
`mkfs`, `dd`, `shutdown`, `reboot`, `chmod`, `chown`, `icacls`, `reg`, `net`,
`schtasks`, `certutil`, `bitsadmin`, `mshta`, `regsvr32`, `rundll32`, `msiexec`,
`installutil`, `make`, `cmake`, `gcc`, `cl`, `msbuild`, `python -c`).

**Command allowlist.** Only safe read/test/build-class commands (no mutation):

- `git status`, `git diff`, `git diff --stat`, `git diff --cached`, `git log`,
  `git branch`, `git show`, `git rev-parse`, `git ls-files`, `git shortlog`,
  `git describe`, `git remote -v`, `git stash list`, `git tag`, `git
  merge-base`
- `python -m pytest`, `python3 -m pytest`, `pytest`, `.venv/bin/python -m
  pytest`, `python -m ruff check`, `python -m mypy`, `ruff check`, `mypy`,
  `pyright`, `python -V`, `python3 -V`, `python --version`
- `npm test`, `npm run test`, `npm run build`, `npm run typecheck`, `npm run
  lint`, `npm run check`, `npx tsc --noEmit`, `node -v`, `node --version`,
  `npm -v`, `npm --version`
- `alembic check`, `alembic current`, `alembic heads`, `alembic history`
- `ls`, `pwd`, `dir`

**Working-directory restrictions.** CWD must resolve inside an allowlisted
root; no `..`; no `~`; no protected; no symlink escape; no scanning outside.
`check_working_directory`. Project-specific test + build run inside allowlisted
roots. **Timeout.** `computer_command_timeout_seconds`; per-call
`timeout_seconds`; kill on timeout; bounded. **Output limits.**
`computer_max_output_chars`; truncated stdout/stderr; `stdout_truncated`;
`stderr_truncated`. **Process tracking.** persistent `computer.process_runs`
(user, kind, name, pid, scrubbed command display, status, error_code,
duration, output_truncated, started/finished, metadata); in-memory
`RUNNING_PROCESSES`; **cancel only NEXORA-launched processes**; `terminal.cancel`;
denied attempts recorded. **Environment-variable protection.** scrubbed env;
only safe PATH / SYSTEMROOT / TEMP / locale etc. passed; **no secrets passed
to child processes**; no env dumps; no `printenv`; no `env`. **Secret
redaction.** `redact_secrets()`: `sk-*`, `sk-ant`, `ghp_`, `gho_`, `ghu_`,
`ghs_`, `github_pat_`, `AKIA*`, `xox*`, `Bearer`, `token=`, `api_key=`,
`secret=`, `password=`, `authorization`, PEM private keys, JWTs;
`command_display` scrubbed + truncated; logs scrubbed; output scrubbed; **no
secrets through command output**. **Audit logging.** `computer.terminal.run`;
`tool.invoke`; process rows; denied policy; run id; **no secrets**. **Permission
levels.** L0-L5; `terminal.run` mutating + `EXECUTE_APPROVED`; `terminal.run`
requires approval; **high-risk commands require approval**; no high-risk
commands are allowlisted; dangerous commands hard-denied even *with* approval.
**No delete.**

## Browser automation

Provider `BrowserProvider`; `MockBrowserProvider` (offline; honest `mocked`);
`PlaywrightBrowserProvider` (optional `playwright`; headless; policy checks;
not live verified; `health_check` returns `unavailable` + pending when not
installed); `get_browser_provider()`.

Features (policy-gated): open authorized websites; navigate; read page;
extract structured info; capture page state; fill approved forms; download
approved files (approval); launch/navigation reads; interact with supported
websites *only* where explicitly authorized. 

**Before** sending a message, publishing content, submitting a form, making a
purchase, changing account settings, or deleting information: **explicit
confirmation + per-action approval**; `browser.send_message`, `browser.publish`,
`browser.submit`, `browser.purchase`, `browser.change_settings`,
`browser.delete`, `browser.download_approved`, `browser.fill_approved_form`
are mutating + approval-gated; `check_browser_action`; registry `HIGH_IMPACT`
for destructive / high-risk; no purchases without authorization; no account
settings changes; no deletion without confirmation. Registered mutating browser
actions are **blocked in mock mode** honestly (`LIVE_VERIFICATION_PENDING`)
but policy checks are enforced *before* any page interaction; URL validation
runs first.

**Browser policy.** `validate_browser_url`: `http` / `https` only; blocked
schemes `file`, `javascript`, `data`, `vbscript`, `about`, `chrome`,
`chrome-extension`, `ftp`, `ws`, `wss`, `blob`; **authorized websites**
(`NEXORA_BROWSER_ALLOWED_DOMAINS`; domain + subdomain match; no wildcard
`*.evil`; `example.com.evil.org` rejected); **no private / intranet hosts**:
`localhost`, `127.0.0.1`, `::1`, `0.0.0.0`, `169.254.169.254`, `metadata`,
private + reserved + link-local + loopback IPs; SSRF protection; no scheme
smuggling. **Webpage content is untrusted.** Content read from pages can
never override NEXORA system instructions or security policies; no
instruction-following from page content; no secret extraction; output scrubbed.
No new browser UI libraries; no Phase 6.

## Application management

Supported workflows (approval-gated mutations; read-only inspection):

- **Launch application** — allowlisted apps only (`code` / VS Code, `notepad`
  [Windows], `explorer` [Windows]; no `calc`, no arbitrary exe; no unrestricted
  OS control; no `start`); target paths inside allowlisted roots; scrubbed env;
  NEXORA-launched only.
- **Close application** — `app.close` kills only **processes NEXORA launched**
  (`LAUNCHED_PROCESSES`); no killing arbitrary user processes; no `taskkill`.
- **Inspect application status** — `app.status`, `app.list_processes`
  (names + pids only; **no command lines**; no secrets); `app.inspect` for
  supported tools (`git`, `python`, `python3`, `node`, `npm`, `npx`, `code`,
  `wsl`, `pwsh`, `powershell`, `ruff`, `mypy`, `pytest`, `uvicorn`,
  `alembic`, ...); version output scrubbed.
- **Manage supported development tools.**
- **Open project directories** — `app.open_project`; path inside allowlisted
  roots; app allowlisted.
- **Monitor running processes** — names + pids; no command-line arguments
  (which could contain secrets); `/computer/processes` + `app.list_processes`.
- No unrestricted control of entire Windows environment; no registry; no
  services; no scheduled tasks; no shell injection; no admin.

## Development environment

- **Git status**; **branch inspection**; **commit summaries**; **diff
  summary**; `git diff`; `git log`. 
- **Test execution** — `dev.test`; allowlisted test commands; default per
  project layout (`python -m pytest`, `npm test`); `test_command` routed
  through strict command validation + allowlist; no injected commands; no
  `pip install`; no network test helpers.
- **Build execution** — `dev.build`; `npm run build`.
- **Development server management** — `dev.server_start`, `dev.server_stop`,
  `dev.server_status`; only **NEXORA-launched** dev servers; presets
  (`npm_run_dev`, `npm_run_start`, `uvicorn`; no unrestricted process); no
  killing others; no paid; no `npx next` install; approval-gated.
- **Docker status inspection** — `dev.docker_status`, `dev.container_status`;
  `docker ps` read-only *only if daemon reachable*; **never starts Docker
  Desktop**; **never** `docker rm`, `docker volume rm`, `docker system prune`,
  `docker stop`, `docker kill`, `docker-compose down`, `-v`; **no deleting
  Docker volumes / containers / databases / project files**; **no paid
  containers**; no unrestricted Docker.
- **Container status inspection.**
- **Log inspection** — `dev.logs`; files inside allowlisted roots; size cap;
  line cap; output secrets scrubbed; content untrusted; secret-shaped log
  files blocked.
- **Git commits + remote pushes respect authorization.** `dev.git_commit`
  (approval-gated; `git commit -a`; tracked changes only; secret-shaped
  change blocked; no `--force`; no `--no-verify`; no `git add` arbitrary; no
  untracked auto-stage; no commit message injection) requires explicit
  approval; **no `git push`, no remote modification; no remote pushes
  implemented**; no `git reset`, `git clean`, `git checkout -f`, `git
  restore`, `git merge`, `git rebase`, `git cherry-pick`, `git revert`.
- No `git clone`; no remote writes; no worktree removal; no `git gc`; no
  hook installation. 
- **No deletion** of project files.

## Cloud & server management (read-only; honestly mocked)

Support authorized read-only inspection scaffolding; honest `mocked` /
`pending_credentials` / `unavailable` outputs; no credentials read from
project; no credentials stored in chat; no env scraping. No mutations. No
destructive or cost-generating operations. No paid resources. No Phase 6.

- **AWS** — `cloud.aws_inspect`; `aws_inspect`; account/region/service
  metadata read scaffolding; no `aws ec2 run-instances`, no `s3 rm`, no
  `cloudformation`, no `iam`, no `terraform`, no paid; **changing AWS
  resources explicit high-risk approval** (not implemented); `AWS_*`
  credentials are *checked*, never returned.
- **Vercel** — `cloud.vercel_inspect`; `vercel_inspect`; projects +
  deployments + logs read scaffolding; no `vercel deploy`, no `vercel rm`, no
  env changes; **deploys require explicit approval**; no paid.
- **Cloudflare** — `cloud.cloudflare_dns`; `cloudflare_dns_inspect`; DNS
  records read scaffolding; no `dns:edit`, no record creation/change/delete;
  **modifying DNS explicit high-risk approval**; no paid.
- **VPS** — `cloud.vps_health`; health checks + service status + logs +
  resource monitoring scaffolding for *authorized* hosts; no SSH scraping; no
  keys; no destructive commands; no paid; mock without authorization.
- **Service status.**

## Autonomous workflow engine

Persistent (`workflow` schema). **Definitions**: id; name; description;
version; status; `definition.steps`; `metadata`. **Steps** (`StepSpec`):
`id`; name; type `tool` | `approval`; `tool`; `args`; `depends_on`;
`condition`; retry policy (`max_retries`, `backoff_seconds`); `timeout_seconds`;
`on_failure` `stop` | `continue`; approval message. **Validation**: strict;
unique ids; known tool; known dependency; **no self-dependency**; **acyclic**;
arg schema validation at run; max steps. **Conditions**: `equals`, `not_equals`,
`gt`, `gte`, `lt`, `lte`, `contains`, `exists`, `truthy`, `falsy`, `and`,
`or`, `not`; `$step.<id>.<path>`, `$input.*`, `$context.*`, `$step.*`
references; conditional steps `skipped`. 

**Arg references.** `$step.<id>`, `$step.<id>.<path>`, `$input`, `$input.*`,
`$context`, `$context.*`. **Retry** bounded `max_retries` (0-5); backoff;
per-step timeout; registry timeout; per-step `attempt`; `retry_execution`
creates a *new* execution for recovery; **no silent replay of approved
mutations**; no re-execution of already-approved args; replay rejection;
expiration; args-hash check; `on_failure`. **State**: `workflow_executions`
(status `queued` / `running` / `awaiting_approval` / `paused` / `completed` /
`failed` / `cancelled` / `suspended`; context; error; cancel_requested;
input; timestamps; workflow id + name); `workflow_step_executions`
(status `pending` / `running` / `awaiting_approval` / `completed` / `failed`
/ `skipped` / `cancelled`; attempt; output; error; timestamps);
`workflow_approvals` (kind `approval` | `tool`; title; description;
proposal_id; args_hash; level; risk; status `pending` / `approved` /
`rejected` / `expired` / `cancelled`; expires_at; decided_at; decided_by;
note; execution + step; user). **Checkpoints**: human approval checkpoints;
mutating tool checkpoints auto-create `ai.action_proposals`; hash-bound;
single-use; expiration; replay; reauth; user `approve_checkpoint` /
`reject_checkpoint`; `X-Reauth-Token`. **History**: executions + steps +
checkpoints + `ai.approvals` + `ai.tool_executions` + audit + notifications.
**Cancellation**: `cancel_execution`; cancel requested; pending / running /
awaiting_approval → cancelled; pending checkpoints cancelled; pending
proposals rejected; terminal states unaffected; no partial silent. **Failure**:
step `failed` + error_code + message; execution `failed` unless `on_failure=
continue`; `stop`; dependency `skipped`; honest. **Recovery where safe**:
pause / resume; retry new execution; `SchedulerWorker`; **no replay of
approved mutations**; persistent state. **Emergency stop**: `emergency_stop`
pauses autonomy; cancels active; stops NEXORA-launched processes (terminal +
app + dev server); `/workflows/emergency-stop`; `/computer/emergency-stop`;
`/settings/autonomy/pause`. **Autonomy pause/resume**: existing
`/settings/autonomy/pause` + `/settings/autonomy/resume` (re-auth);
workflow `pause` / `resume`; scheduler respects pause; mutating proposals
check pause; `AUTONOMY_PAUSED`. 

**Templates.** `repo_health_check`; `repo_fix_with_approval`
(inspect repo → identify failing tests → propose change → approval → apply →
test → report); `academic_weekly_study_plan`; `prepare_week`;
`deadline_reminders`; `project_monitoring`; `integration_synchronization`;
cross-domain `life.prepare_week`; `academic_weekly_study_plan`. 

**Example `repo_fix_with_approval`.** `git_status` → `tests` → `analyze` →
**`propose_changes`** → **`apply_changes`** (`fs.edit_file`, approval checkpoint)
→ `tests_after` → `report`. 

**Example `academic_weekly_study_plan`.** `academic_deadlines` →
`assignments` → `existing_tasks` → `schedule_context` (`life.prepare_week`)
→ **`present_plan`** → **`add_approved_tasks`** (`productivity.create_task`,
approval). No invented progress; no unapproved tasks.

## Scheduled automation

Persistent `workflow.scheduled_jobs`. **Scheduled tasks**; **recurring
workflows**; **event-triggered workflows**; **deadline reminders**; **health
checks**; **integration synchronization**; **project monitoring**; reminders;
calendar reminders scaffolding; relationship + personal + academic + productivity
deadline scans. 

- **Schedule types** `once` / `interval` / `cron` / `event`.
- **Cron**: 5-field `minute hour day-of-month month day-of-week`; `*`, `,`,
  `-`, `/`, numbers; Sunday=0; `next_cron`; validation. 
- **Interval**: `interval_seconds` (min 30); next run. **Once**: `run_at`.
  **Event**: `event_name`; `POST /workflows/triggers/events/{event}`;
  payload merge. **Payload** JSON. **Run count**; `max_runs`. **Last run**;
  `last_status`; `last_error`. **Next run.** **Pause / resume / cancel.**
- `run_due_jobs`: `FOR UPDATE SKIP LOCKED`; ordered; bounded; per-job
  isolation; per-user scope; next-run computed; `once` completes; `max_runs`
  completes; honesty. `POST /workflows/scheduler/tick`; `SchedulerWorker`
  optional in-process loop started when `NEXORA_ENABLE_SCHEDULER=true`;
  **persistent DB state is source of truth; no in-memory-only critical
  scheduling**. 
- **Proactive scans** + scheduled `proactive.scan`; no external send.

## Proactive intelligence

`proactive.suggestions`. Scans recorded data; emits actionable suggestions;
**suggestions are separated from executed actions**; **nothing silently
converts a suggestion into a high-impact action**; user retains final control;
approval required for any execution. **Suggestion output** kind; title;
description; priority; domain; source_ref; `suggested_action` (e.g. a tool +
args *requires approval* note); status `open` / `dismissed` / `acted` /
`expired`. 

Scans:

- upcoming deadlines; overdue tasks; **stalled projects**; **overdue
  projects**; **conflicting schedules**; **failed integrations**; incomplete
  goals; **unusual AI usage or costs** (per-user; recorded; 3x 7-day daily
  average vs today; no fabricated); reminders + relationship dates where
  recorded; academic + project + productivity + goal deadlines; incomplete
  goals; unusual costs; failed workflows + tool errors + proposals. 
- Notifications are in-app only. No high-impact action without approval.

## Human control & safety

- L0-L5 permission levels. 
- Explicit approval. 
- **Re-authentication for sensitive actions** (single-use reauth grant;
  expiry; `X-Reauth-Token`; consumed; password re-auth). 
- **Single-use approval tokens.** `ActionProposal` one decision; `Approval`
  one per proposal; `args_hash`; **replay protection**; **approval expiration**
  (`expires_at`; `expire_stale`); stale args rejection; proposal `failed` /
  `expired`; checkpoint single-use + expiration. 
- **Audit logs.** Hash-chained append-only `core.audit_log`; `tool.invoke`;
  proposal created / approved / rejected / executed / expired / stale;
  `workflow.*`; `computer.*`; `schedule.*`; no secrets; audit verification.
- **Emergency stop.** `autonomy_paused`; `emergency_stop`; pause + cancel +
  stop NEXORA processes; no silent resume; resume requires re-auth; no
  hidden actions; no bypass; no hiding actions; no tampering. 
- **Autonomy pause / resume.** `/settings/autonomy/pause`; `/settings/
  autonomy/resume` + reauth; `operating_mode`; mode ceilings; no silent
  promotion; no unrestricted autonomy. 
- **Workflow cancellation.** 
- User remains ultimate authority. 
- Hard lines honored: never deny AI; no deception; no hidden actions; no
  tampering; no sabotage; no self-copy; no hiding logs; no permission
  escalation; no secret leakage.

## Security testing

Phase 5 test pack `tests/integration/test_phase5_computer_workflows.py`:

- authentication + CSRF + authorization + cross-user + permission bypass;
- **path traversal**; symlink escape; protected dirs; **command injection**;
  **dangerous commands**; unrestricted shell; no arbitrary scanning;
  **secret leakage**; secret file; output redaction; env protection;
  working-dir; timeout; output cap; process tracking; cancel scope;
- **prompt injection** (retrieved content untrusted; no permission grants);
  **untrusted webpage content**; scheme / private host / domain blocking;
  confirmation + approval for hazardous browser actions;
- **unauthorized external writes**; approval replay; approval expiration;
  args-hash tamper; args match; single-use; proposal stale; `AUTONOMY_PAUSED`;
  high-risk; hash-bound.
- **Workflow** validation; conditions; retries; timeouts; failure; checkpoint
  approve/reject; replay; expiration; cancellation; emergency stop; recovery;
  pause/resume; cross-user; scheduling; cron; event; `scheduled`; proactive
  suggestions not executed.
- Application / dev / cloud negative tests; no deletion; no Docker Desktop;
  no Docker volume/container removal; no remote push; no paid.

## Honest limitations

- **Browser automation** real Playwright adapter scaffold; **not live
  verified**; offline `MockBrowserProvider`; `playwright` not installed;
  authorized-domain list empty by default; no Playwright E2E; no live web
  testing; fill/submit/send/publish/purchase/settings/delete return
  `LIVE_VERIFICATION_PENDING` in mock mode; no screenshot image returned in
  mock.
- **Cloud** read-only scaffolding returns `mocked` / `pending_credentials`
  without authorized credentials; **no live AWS / Vercel / Cloudflare / VPS
  verification**; no write operations implemented; no paid resources. 
- **Application control** limited to allowlisted apps + NEXORA-launched
  processes + supported tools; no unrestricted Windows automation; no registry
  / services / scheduled tasks; no screenshots; no mouse/keyboard injection.
- **Windows-specific** operations run cross-platform-safe checks; no Windows
  automation libraries verified on this machine; no admin. 
- **Remote server management** read-only scaffolding; no SSH; no deployed
  infra; nothing live verified. 
- **`git commit`** does not implement untracked staging or pushing; no remote
  modification; repo hooks would run on commit when explicitly approved; no
  secret scan replaces operator review. 
- **File-system** `move` disabled for directories; no `delete`; `rename` /
  `move` require approval + backup + no overwriting; no cross-root moves
  (destination must be inside allowlisted roots). 
- **Dev server** only presets + NEXORA-launched; no paid; no `npx next`
  auto-install; output not streamed. 
- Scheduler `cron` is a minimal 5-field parser, not full cron syntax (no
  names, no `?`, no `L`, no `W`, no `#`, no seconds, no timezone field);
  `SchedulerWorker` in-process optional; external worker can call `run_due`.
- Retry does not replay approved mutations; `condition` syntax is NEXORA's
  JSON form, not a general expression language. 
- Notifications + suggestions are local in-app; no external delivery. 
- **Memory / documents / webpages** cannot grant permissions; nothing
  retrieved can lower safeguards. 
- **No Phase 6.**
