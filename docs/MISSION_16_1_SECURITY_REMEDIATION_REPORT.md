# Mission 16.1 Security Remediation Report

**Date:** 2026-12-10 · No secret values appear in this document.

## 1. Incident investigation

**What happened.** During Mission 16 Windows verification, a temporary test
harness (`scripts/_tmp_win16_verify.py`, deleted after use, never committed)
printed clipboard contents while trying to verify typed text in Notepad.

**Which component accessed the clipboard.** The harness helper
`clipboard_matches()` ran `powershell.exe Get-Clipboard -Raw` after sending
`Ctrl+A` / `Ctrl+C` to Notepad, then returned the raw string to the generic
`check()` printer, which printed it as JSON.

**Why clipboard content was printed.** The keystrokes did not reliably reach
Notepad (the pre-ctypes PowerShell input engine had a foreground race), so the
clipboard still held content copied earlier by an unrelated operation: the
local `.env` file contents. The helper returned the raw clipboard text for
debugging instead of only comparing it to the expected literal, and the
printer echoed it. The printed excerpt was truncated (~260 chars) and showed
the `.env` header plus `CLOUDINARY_*` entries.

**Whether it entered persistent logs or artifacts.**

| Artifact | Result |
|---|---|
| Harness `results.json` (contained the full clipboard string) | Written under the temp verification dir, which was **deleted** at cleanup; confirmed absent |
| Opencode shell output storage (`%USERPROFILE%\.local\share\opencode\shell`, 2,314 files) | Marker-name scan: **0 plaintext matches** |
| Temp opencode dir, repository working tree | Marker-name scan: **0 plaintext matches** |
| CI logs / commits / screenshots / test reports | None — nothing was committed or pushed, and screenshots never contained clipboard text |

The scan searched for the marker *names* only and never printed file
contents. The live session transcript displayed the truncated excerpt once.

**Which credential names may have been exposed** (names only; see §5 for the
rotation checklist). Definitely displayed in the excerpt:
`CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`.
Because the clipboard may have held the whole file, the rotation checklist
conservatively covers every variable present in `.env` (40 names), with the
displayed ones prioritized.

## 2. Root-cause fix

1. **No clipboard in the product path.** The agent now delivers text with
   Win32 `SendInput` + `KEYEVENTF_UNICODE` (verified on Windows for ASCII and
   Bangla). It never reads or writes the clipboard.
2. **Redaction hardened.** `app.core.logging.redact` now also masks inline
   `NAME=value` assignments for secret-bearing names (PASSWORD, SECRET, TOKEN,
   API_KEY, MASTER_KEY, PRIVATE_KEY, CLIENT_SECRET) and credentials embedded in
   connection URLs (`scheme://user:password@host`), preserving variable names
   for incident review while removing values.
3. **Harness removed.** The offending temporary harness was deleted; neither
   it nor its output is part of the repository.

## 3. Regression tests

`apps/api/tests/unit/test_redaction_guard.py` (6 tests):

- env assignment masked, variable name kept;
- multi-line `.env` blob: every secret value masked, non-secret config kept;
- connection-URL credentials masked;
- credential-shaped values fully redacted;
- dict-key redaction preserved;
- **static guard:** the shipped Local Agent source contains no clipboard API
  (`clipboard`, `Get-Clipboard`, `Set-Clipboard`).

## 4. Code review findings (Mission 16 changes)

| Finding | Severity | Resolution |
|---|---|---|
| `INPUT` union lacked `MOUSEINPUT` → wrong `cbSize`, `SendInput` partially rejected | High (feature broken) | **Fixed** in Mission 16; `SendInput` argtypes/restype added in 16.1 |
| PowerShell window/input engine raced between processes and could hang | High | **Fixed** in Mission 16 (in-process Win32 ctypes) |
| Autostart script advertised a log file it never wrote | Low | **Fixed** (status now states pythonw has no console; watch status in NEXORA web) |
| Harness printed raw clipboard | Critical (secret exposure) | **Fixed**: harness deleted, redaction hardened, static clipboard guard test |
| L3 approval | Reviewed | Correct: expiry checked first, fresh single-use grant required, grant consumed only on success, replay rejected (test) |
| Task authorization / ownership | Reviewed | Correct: owner paths filter `user_id`; agent paths filter `device_id`; revocation enforced |
| Audit logging | Reviewed | Pairing, creation, approvals, denials, results recorded |
| Screenshot privacy | Reviewed | Local-only, confined path, metadata returned; no pixels leave the machine |
| Migration compatibility | Reviewed | Mission 16 added no migration; `0008` already applied and unchanged |

No other confirmed defects were found in the Mission 16 diff.

## 5. Credential rotation requirement (owner-authorized, not performed)

Rotate any value that appeared in the excerpt; conservatively review the whole
`.env` list. Names only, grouped:

- **Definitely displayed:** `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`,
  `CLOUDINARY_API_SECRET`.
- **AI providers:** `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`,
  `COMPATIBLE_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`.
- **Platform/deploy:** `GITHUB_TOKEN`, `CLOUDFLARE_API_TOKEN`, `VERCEL_TOKEN`,
  `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `NEON_DATABASE_URL`,
  `DATABASE_URL`, `POSTGRES_PASSWORD`, `NEXORA_MASTER_KEY`.
- **Non-secret config (no rotation needed):** `NEXORA_ENV`, `LOG_LEVEL`,
  `APP_NAME`, `API_PORT`, `WEB_PORT`, `ALLOWED_ORIGINS`, `SESSION_*`,
  `POSTGRES_USER`, `POSTGRES_DB`, `AI_*`, `ENABLE_*`, `DEPLOYMENT_SCOPE`,
  `TELEGRAM_CHAT_ID`, `TELEGRAM_WEBHOOK_URL`, `DATABASE_PRIMARY`,
  `COMPATIBLE_BASE_URL`.

Caveat: rotating `NEXORA_MASTER_KEY` would make existing encrypted columns
unreadable unless data is re-encrypted; treat it as a planned migration, not a
quick rotation. `DATABASE_URL`/`NEON_DATABASE_URL` change with the provider
password reset. Full procedure: `docs/SECURITY_AUDIT.md` and
`docs/OWNER_ACTIONS.md`.

No credential was rotated, read, or written to a report during this mission.
