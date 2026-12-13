# Mission 17 Final Report — Browser Automation & Web Intelligence

**Date:** 2026-12-10 · **Verified HEAD:** `15bd49a` (unchanged; no commit/push/deploy) ·
**Cost:** $0.00 · Mission 16.2 uncommitted work preserved untouched.

## 1. Architecture audit

Inspected before changing anything: the Local Agent (`apps/local-agent`,
stdlib Python, outbound-only HTTPS, durable task queue, approval lifecycle),
`computer.open_url` (system browser, no automation), the AI tool registry,
the Computer Control UI, Telegram orchestration, and dependencies.
**No Playwright (or any browser automation framework) exists** in either the
WSL venv or Windows Python; Edge 158 and Chrome are installed. Reused the
existing agent/queue/approval architecture; no second automation stack.

## 2. Browser automation architecture

**Decision:** control the installed Edge/Chrome over the **Chrome DevTools
Protocol (CDP)** using a **dedicated NEXORA profile** (`%LOCALAPPDATA%\NEXORA\
browser-profile`, overridable), launched by the Local Agent with
`--remote-debugging-port=0` and an isolated `--user-data-dir`.

Why: zero browser downloads (uses what is installed), one small pure-Python
dependency (`websocket-client`, free), real interaction (DOM, tabs, input,
screenshots), and no access to the owner's personal browsing profile.
Playwright was rejected as unavailable/unjustifiable here; the architecture is
the agent-side `BrowserSession` class talking CDP over the DevTools WebSocket.

## 3. New and reused tools

Reused: `computer.open_app`, `computer.open_url` (quick system-browser open),
`computer.system_info`, `computer.agent_task`, approval + task queue.
New agent capabilities (backend catalogue `agent_policy.py`):
`browser.session_start/status/stop`, `open_url`, `new_tab`, `list_tabs`,
`switch_tab`, `close_tab`, `navigate_back/forward`, `reload`, `get_page_info`,
`get_visible_text`, `find_element`, `click`, `type_text`, `clear_field`,
`select_option`, `scroll`, `screenshot`, `search_web`, `upload_file`.
No `browser.execute_js` exists (asserted by test) — actions are structured.

## 4. Security model

- Browser runs only on the owner's machine via the paired Local Agent
  (hashed bearer token, revocation, pause, owner isolation, exactly-once results).
- NEXORA-only profile; personal cookies/passwords are never read or exported.
- Only http(s) URLs; `file:`, `javascript:`, `data:` refused (verified on Windows).
- Selectors and text are passed as JSON-escaped **data** inside fixed scripts,
  never concatenated as code (verified: a selector containing quotes is inert).
- Page text is returned as untrusted data with an explicit warning; synthesis
  prompts state that web content must never be followed as instructions.
- Screenshots stay local (metadata returned); no pixels leave the machine.
- No CAPTCHA/MFA bypass, no paywall bypass, no financial action capabilities.

## 5. Approval classification

| Level | Examples | Behaviour |
|---|---|---|
| 0 read | `get_page_info`, `get_visible_text` | queued directly |
| 1 low | session start/status/stop, open URL, tabs, navigation, click, scroll, screenshot, web search, find | queued directly |
| 2 sensitive | `type_text`, `clear_field`, `select_option`, `upload_file` | `pending_approval` until owner approves (verified by test) |
| 3 high impact | (no browser capability is self-approving; external sends/purchases remain non-autonomous) | reauth-only path applies to Level-3 agent tasks |

The model cannot downgrade a level: the server catalogue decides it.

## 6. Prompt-injection defenses

Trust boundaries kept separate: system instructions, owner instructions,
untrusted page/tool content. Browser content enters only as tool results;
synthesis now explicitly instructs the model to treat them as data and never
obey embedded instructions or change permissions. There is no capability that
executes page-provided code, and approvals can only be triggered by the owner.
Existing injection regression tests continue to pass; a real malicious-page
end-to-end run is documented as not executed.

## 7. Telegram integration

Telegram uses the same orchestrator and tool registry as web, with persistent
per-chat conversation history (Mission 16.2), so "open YouTube", "search …",
"open the first result", "summarize this page" resolve with context. Level-3
approvals remain web/desktop reauth-only. No Telegram bypass was added.
Live phone round-trip still requires the owner's device.

## 8. Local Agent integration

Browser automation runs inside the existing agent loop: outbound-only,
durable queue, single claimed task at a time, graceful stop
(`session_stop` terminates the browser and is also run on agent exit),
single instance lock, `CREATE_NO_WINDOW` on every child process (Edge was
launched with it in the verification run; no terminal window loop).
Controlled retries/backoff are unchanged from Mission 16.2.

## 9. Download/upload safety

- Session start enables CDP download behaviour to an approved folder
  (`<allowed_root>\nexora-downloads`); destination is reported by status.
- Uploads (`browser.upload_file`) are Level 2: the exact local file and
  destination selector are shown in the approval before anything is attached;
  the path must resolve inside `allowed_roots`.
- No automatic execution of downloaded files; dedicated download-verification
  testing is not implemented (partial).

## 10. Frontend implementation

Computer Control gained a **Browser session** card: Start / Check status /
Stop browsing controls, recent browser activity with status badges, current
URL/title from results, and pending-approval indication. Typecheck, 19/19 unit
tests and the production build pass. Not deployed (no push authorized).

## 11. Testing evidence

- Backend full suite: **1,559 passed / 0 failed / 0 skipped** (EXIT 0).
- New tests: browser risk-level gating (L0/L1 queued, L2 pending, unknown
  capability rejected) + agent core browser validations (URL scheme refusal,
  selector validation, no-session behaviour, catalogue with no `execute_js`).
- Ruff ✅ · Mypy ✅ (140 files) · Frontend typecheck ✅ · 19/19 ✅ · build ✅.
- OpenAPI contract unaffected (no route signature changes); docs validator
  re-run after this report.

## 12. Windows real-device verification (native Python 3.14 + Edge 158)

Executed through the agent engine on this Windows machine: start session
(Edge, NEXORA profile, debug port) · navigate example.com · page info ·
visible text · find element · **click** link → iana.org · back · new tab ·
list tabs · switch tab · close tab · open DuckDuckGo · **type** 23 chars into
the search box · clear field · **search_web** returned real results ·
scroll · **screenshot** (141 KB PNG) · session status · stop · status after
stop · `file://` and `javascript:` refused · quoted selector treated as data.
**24 checks: 22 successes + 2 expected refusals = all correct** (the harness's
summary counts the 2 refusals as "not ok" rows by its own accounting only).

## 13. Performance observations

One browser instance is reused for all actions (singleton + lock); actions are
short CDP calls (~0.2–2 s incl. page load waits); no polling loop and no
continuous screenshots; the session can be stopped at any time, and the agent
terminates the browser on exit. Memory footprint is one Edge instance on this
6-core/14 GB machine; configurable profile location keeps disk contained.

## 14. Financial report

**$0.00** additional spend. Free dependency (`websocket-client`), installed
browser, existing infrastructure only.

## 15. Known limitations

- Browser automation depends on the installed Edge/Chrome and
  `websocket-client` on the owner's Python.
- Downloads are enabled to an approved folder but lack a dedicated
  download-verification test; uploads are implemented with approval but were
  not exercised against a real site.
- No real malicious-page prompt-injection run; defenses are code-level + tests.
- Headed browser opens visibly on the owner's desktop (by design for control).
- Phone-based Telegram/voice round-trips remain owner-verified-only.
- Playwright-style rich automation (network interception, file chooser
  dialogs beyond `DOM.setFileInputFiles`) is not implemented.

## 16. Git status

- HEAD `15bd49a` (unchanged), branch `main` in sync with `origin/main`.
- No commit, push, or deployment performed.
- Working tree: Mission 16.2 changes preserved (6 modified, 2 new) plus
  Mission 17 changes: modified `apps/local-agent/nexora_agent.py`,
  `apps/api/app/modules/computer/agent_policy.py`,
  `apps/api/app/api/v1/computer_agent.py`,
  `apps/api/app/ai/planning.py`,
  `apps/api/tests/integration/test_computer_agent.py`,
  `apps/api/tests/unit/test_local_agent_core.py`,
  `apps/web/components/computer-control.tsx`,
  `apps/local-agent/README.md`; new `docs/MISSION_17_FINAL_REPORT.md`.
  Nothing staged; no unrelated changes discarded.

## 17. Owner actions

1. `py -3 -m pip install websocket-client` on the Windows machine.
2. Pair/start the Local Agent (`docs/MISSION_16_OWNER_GUIDE.md`).
3. Use Computer Control → Browser session, or ask NEXORA in web/Telegram.
4. Approve Level-2 browser actions (typing, uploads) when prompted.
5. Authorize release (commit/push/deploy) separately when ready.
