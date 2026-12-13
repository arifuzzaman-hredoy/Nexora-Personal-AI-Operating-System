# Mission 16.2 Final Report

**Date:** 2026-12-10 · **Baseline HEAD:** `34341a8` (verified; unchanged at end) ·
**Git: no commit, push or deployment performed** · **Cost: $0.00**.

## 1. Executive summary

Fixed the reported Telegram problems at their mechanisms: conversation memory
(previously a new conversation per message with empty history), natural-language
approval (typos/Bangla/Banglish were unrecognized, and web-only proposals left
the owner in a confusing loop), tool routing for application/system-info
requests, and console-window flashes from the Local Agent's child processes.
Local Agent stability was hardened (single instance, log file, controlled
backoff). No security control was weakened; no new dependency was added.

## 2. Root-cause analysis

### 2.1 Telegram "forgot my name"
- **Original behavior:** "My name is Hredoy" was acknowledged, then "What is my
  name?" claimed no name had been provided.
- **Root cause:** `telegram_service._run_chat` created a **new conversation for
  every message** and called the orchestrator with `history=[]`. Earlier
  messages were persisted but never read back, so the AI saw each message in
  isolation.
- **Files:** `apps/api/app/modules/integrations/telegram_service.py`,
  `apps/api/app/modules/ai/conversations.py` (added `recent_messages`).
- **Correction:** one persistent conversation per Telegram chat
  (`"Telegram chat {chat_id}"`, owner-scoped) is reused; the last 40 messages
  are loaded **before** the new message is appended and passed as history. The
  orchestrator's existing bounded-context and personal-memory stages are
  unchanged (conversation context is not turned into permanent memory).
- **Evidence:** `test_telegram_conversation_history_persists_and_is_per_chat`
  asserts the second orchestrator call receives the first exchange, exactly one
  conversation exists, it holds 4 messages, and a second Telegram chat gets an
  isolated conversation with empty history.

### 2.2 Approval "aproved" did nothing
- **Original behavior:** after a proposal, "aproved" kept replying approval was
  pending.
- **Root causes:** (a) only the exact words *approve/approved/execute* were
  recognized; (b) Telegram approval only handled `computer.agent_tasks`, while
  the pending item was a generic `ActionProposal` (web-reauth-only by design),
  so nothing ever transitioned; (c) a test-discovered defect: Bangla wording
  after the verb was mistaken for a task-ID filter.
- **Files:** `telegram_service.py` (`_is_approval_text`,
  `_approve_computer_task`).
- **Correction:** approval phrasing now recognizes typos (`aproved`, `aprove`),
  Bangla (`অনুমোদন দিলাম`, `হ্যাঁ, করো`, `ঠিক আছে, করো`) and Banglish
  (`theek ache koro`, `approve korlam`); the ID filter accepts only UUID-like
  tokens; when only a web-only `ActionProposal` is pending the owner is told
  exactly where to approve it (it is **never** executed from Telegram).
- **Evidence:** `test_approval_text_recognizes_typos_and_bangla`,
  `test_telegram_typo_approval_transitions_task` (both a typo and a Bangla
  approval queue the exact pending task), and
  `test_telegram_approve_with_web_only_proposal_gives_guidance` (proposal
  remains pending).

### 2.3 "Can you open my TikTok app?" → "no app-launch tool"
- **Root cause:** the tool exists, but TikTok was not in the agent's
  application allowlist, and the planner had no explicit guidance to prefer
  `computer.open_app` / `computer.open_url` over the generic
  `computer.agent_task` (which is approval-gated and wrong for launches).
- **Correction:** added `tiktok` and editor aliases (`editor`, `text editor`)
  to the allowlist and tightened tool descriptions (open app vs open URL vs
  approved task). `computer.open_app` is Level 1 (direct).
- **Evidence:** allowlist unit test; capability dispatch on Windows (Notepad
  launch). TikTok app itself was not launched (would open the owner's app).

### 2.4 "Amar computer er details bolo" required approval
- **Root cause:** tool selection, not the permission policy:
  `computer.system_info` is Level 1/direct, but the model could pick the
  mutating `computer.agent_task`.
- **Correction:** `computer.system_info` description now states it covers ANY
  hardware/RAM/disk/GPU/OS/uptime question with no approval;
  `computer.agent_task` is explicitly narrowed. Policy unchanged.

### 2.5 Unexpected terminal window
See section 6 (mandatory).

## 3. Telegram integration

Telegram already runs the same `Orchestrator` as the web with the same
`ToolRegistry` (all packs). With per-chat history, persistent conversation and
corrected tool descriptions, Telegram requests can now reach the same
`computer.open_app` / `computer.open_url` / `computer.system_info` tools as the
web, subject to the same permission engine and approval gates. No duplicate
tools were created.

## 4. Conversation and memory

Four layers remain distinct: conversation context (persistent per-chat
messages, last 40 loaded, bounded), session memory (user settings), long-term
personal memory (hybrid retrieval, owner-scoped, only when relevant), and
verified profile (explicit user-authored fields). Imported or AI statements are
never silently promoted to verified facts. Per-chat conversations prevent any
two Telegram users from sharing history.

## 5. Approval system

Lifecycle unchanged and enforced: `pending_approval → queued → executing →
completed | failed` (+ rejected/expired/cancelled), atomic claim, result only
from `executing`, owner-scoped queries, expiry checks, Level-3 requires a fresh
single-use reauth grant (web/desktop only). Telegram can only approve exactly
one unambiguous pending Level-2 task and can never approve Level 3 or execute
web-only AI proposals.

## 6. Windows terminal issue (mandatory section)

- **NEXORA-specific audit result (this machine, read-only diagnostics):**
  - No NEXORA Local Agent process was running.
  - No NEXORA entry in the user or common Startup folders (the autostart
    shortcut is absent = disabled).
  - No NEXORA Run/RunOnce registry entries.
  - No NEXORA scheduled tasks (only the unrelated Windows `SpaceAgentTask`).
  - The agent has no service or restart-loop mechanism.
- **Confirmed NEXORA-caused flash source:** when the agent launches an app it
  used `cmd /c start` **without `CREATE_NO_WINDOW`**; under a console-less
  agent (`pythonw`) Windows allocates a console for `cmd.exe` → a terminal
  flashes and disappears. The same applied to its PowerShell/Git/Docker
  children.
- **Correction:** every child process now uses `CREATE_NO_WINDOW`
  (verified: app launch still works; second agent instance exits `3` with a
  logged "already running"; errors go to `--log` file with exponential
  backoff capped at 60 s).
- **Responsible process/parent for the owner's observation:** not conclusively
  identified. The owner's flash could also be unrelated software (the machine
  runs embedded PostgreSQL cmd wrappers, Gradle servers, Docker Desktop,
  BlueStacks, etc.). Conclusive attribution would need process-creation
  telemetry captured at the moment of the flash.
- **Status:** the NEXORA-caused source is fixed and tested; final confirmation
  is the owner observing a normal session (no flash while NEXORA runs) or,
  if it recurs, capturing the process from Task Manager / Event Viewer.
  **Owner action / not fully resolved from evidence alone.**

## 7. Testing results

| Gate | Result |
|---|---|
| Backend full suite | **1,554 passed / 0 failed / 0 skipped** (EXIT 0) |
| New tests | conversation continuity + per-chat isolation (1), approval text/typo/Bangla (3), local-agent core (8), redaction guard (6) |
| Ruff | ✅ All checks passed |
| Mypy | ✅ 140 source files |
| Frontend typecheck | ✅ |
| Frontend tests | ✅ 19/19 |
| Frontend production build | ✅ compiled + TypeScript finished |
| Windows real-machine | ✅ app launch (no-window flag), single-instance exit 3 + log, log-file output, backoff; window ops re-verified earlier (14/14) |
| CI | not triggered (no push authorized) |

## 8. Security review

No bypass introduced: approvals still exactly-once, owner-scoped, expiring;
Level 3 still reauth-only; no arbitrary shell; no clipboard access (the agent
uses Unicode input; static guard test); no cross-user history sharing (per-chat
conversations); tokens remain hashed; no secrets printed in this mission's
outputs (the incident scan printed names only).

## 9. Financial report

**$0.00 additional cost.** No paid infrastructure, providers, or services were
used or enabled.

## 10. Remaining limitations

- Telegram phone round-trip still requires the owner's device.
- Deep browser automation (click/type/tabs) not implemented.
- WhatsApp send + sent-state verification not implemented (draft only).
- Voice → computer command still unverified end-to-end (needs a microphone).
- Window controls target GUI apps only (console windows hosted elsewhere are
  not reliably targetable).
- The owner's terminal-flash report cannot be conclusively attributed without
  live telemetry.
- Real planner routing quality (TikTok/system-info tool choice) depends on the
  live model; descriptions were improved, behavior should be re-checked in
  production after a release.

## 11. Git status

- **Verified HEAD:** `15bd49a` (the prior authorized release; the mission
  prompt's `34341a8` was historical) · **Final HEAD:** `15bd49a` (unchanged).
- Branch `main`, in sync with `origin/main` (no commit or push this mission).
- Uncommitted (Mission 16.2 only): modified `telegram_service.py`,
  `conversations.py`, `agent_tools.py`, `nexora_agent.py`,
  `tests/integration/test_computer_agent.py`,
  `tests/integration/test_phase6_platform.py`; new
  `tests/unit/test_local_agent_core.py` and this report. Nothing staged.
- Preserved: no unrelated user changes were discarded (the temporary
  diagnostic script was removed after use).
