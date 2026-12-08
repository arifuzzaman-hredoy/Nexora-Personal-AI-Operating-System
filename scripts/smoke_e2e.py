"""Phase 2+3 end-to-end smoke: real uvicorn + real Next.js + real Postgres.

Runs against the documented ports (web 3000 -> proxy -> api 8000) and asserts
the Phase 2/3 exit criteria that unit/integration tests cannot cover: the browser
origin, the session cookie, the proxy, SSR pages, CSRF, and a full 2FA login.
Run from `apps/api` with the venv active (so `app.core.security` is importable),
or from the repository root with `apps/api` on `PYTHONPATH`.
"""

from __future__ import annotations

import json
import sys

import httpx

from app.core.security import totp_now

BASE = "http://127.0.0.1:3000"
EMAIL = "owner@nexora.app"
PASSWORD = "correct-horse-battery-staple"

failures = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global failures
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  {detail}" if detail else ""))
    if not ok:
        failures += 1


def parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw.replace("\r\n", "\n").split("\n\n"):
        if not block.strip():
            continue
        event: str | None = None
        data: dict = {}
        for line in block.splitlines():
            if line.startswith("event: "):
                event = line[len("event: ") :]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: ") :])
        if event is not None:
            events.append((event, data))
    return events


def find(events: list[tuple[str, dict]], name: str) -> dict:
    for event_name, data in events:
        if event_name == name:
            return data
    return {}


with httpx.Client(base_url=BASE, timeout=30.0, follow_redirects=False) as c:
    # --- unauthenticated surface -------------------------------------------
    r = c.get("/api/v1/auth/setup-status")
    check("setup-status", r.status_code == 200 and r.json() == {"setup_completed": False}, r.text)

    r = c.get("/login")
    check("login-page-first-run", r.status_code == 200 and "Create owner" in r.text, f"status={r.status_code}")

    r = c.get("/dashboard")
    check(
        "anonymous-dashboard-redirects",
        r.status_code in (307, 308) and r.headers.get("location") == "/login",
        f"status={r.status_code} location={r.headers.get('location')}",
    )

    r = c.get("/api/v1/system/ping")
    check("proxy-ping", r.status_code == 200 and r.json()["app"] == "NEXORA", r.text)

    r = c.get("/api/v1/system/health")
    deps = r.json().get("dependencies", {})
    check(
        "health-via-proxy",
        r.status_code == 200 and deps.get("pgvector", {}).get("status") == "ok",
        f"db={deps.get('database', {}).get('detail')} pgvector={deps.get('pgvector', {}).get('detail')}",
    )

    r = c.get("/login")
    headers = {k.lower(): v for k, v in r.headers.items()}
    check(
        "security-headers",
        headers.get("x-frame-options") == "DENY" and headers.get("x-content-type-options") == "nosniff",
        f"xfo={headers.get('x-frame-options')}",
    )

    # --- first-run bootstrap ----------------------------------------------
    r = c.post("/api/v1/auth/bootstrap", json={"email": EMAIL, "password": PASSWORD})
    body = r.json()
    cookie = r.cookies.get("nexora_session")
    set_cookie = r.headers.get("set-cookie", "")
    check(
        "bootstrap-owner",
        r.status_code == 201 and body["user"]["role"] == "owner",
        f"status={r.status_code} role={body.get('user', {}).get('role')} mode={body.get('mode')}",
    )
    check(
        "session-cookie-flags",
        bool(cookie)
        and "httponly" in set_cookie.lower()
        and "samesite=lax" in set_cookie.lower()
        and "path=/" in set_cookie.lower(),
        set_cookie.split(";", 1)[1] if ";" in set_cookie else set_cookie,
    )
    csrf = body["csrf_token"]
    auth = {"X-CSRF-Token": csrf}
    check("csrf-token-issued", len(csrf) >= 32, f"length={len(csrf)}")

    r = c.post(
        "/api/v1/auth/bootstrap",
        json={"email": "other@nexora.app", "password": "another-passphrase-2026"},
    )
    check("bootstrap-locked-after-first-run", r.status_code == 409, f"status={r.status_code}")

    # --- authenticated reads ----------------------------------------------
    r = c.get("/api/v1/auth/session")
    check("session-read", r.status_code == 200 and r.json()["user"]["email"] == EMAIL, f"status={r.status_code}")

    r = c.get("/dashboard")
    check(
        "dashboard-renders",
        r.status_code == 200 and "System health" in r.text and "pgvector" in r.text,
        f"status={r.status_code}",
    )

    r = c.get("/settings")
    check(
        "settings-renders",
        r.status_code == 200 and "Change password" in r.text and "Sessions" in r.text,
        f"status={r.status_code}",
    )

    # --- CSRF enforcement --------------------------------------------------
    r = c.patch("/api/v1/settings", json={"theme": "light"})
    check("csrf-rejects-mutation", r.status_code == 403, f"status={r.status_code}")

    r = c.patch(
        "/api/v1/settings",
        json={"theme": "dark", "timezone": "Asia/Dhaka", "operating_mode": "assisted"},
        headers=auth,
    )
    data = r.json()
    check(
        "settings-patch",
        r.status_code == 200 and data["theme"] == "dark" and data["timezone"] == "Asia/Dhaka",
        f"status={r.status_code} theme={data.get('theme')} tz={data.get('timezone')} mode={data.get('operating_mode')}",
    )

    r = c.get("/api/v1/settings")
    check(
        "settings-roundtrip",
        r.json()["theme"] == "dark" and r.json()["operating_mode"] == "assisted",
        f"theme={r.json().get('theme')} mode={r.json().get('operating_mode')}",
    )

    r = c.post("/api/v1/settings/autonomy/pause", headers=auth)
    paused = r.json().get("autonomy_paused")
    check("autonomy-pause", r.status_code == 200 and paused is True, f"paused={paused}")

    r = c.post("/api/v1/settings/autonomy/resume", headers=auth)
    check(
        "resume-requires-reauth",
        r.status_code == 401 and r.json().get("error", {}).get("code") == "REAUTH_REQUIRED",
        f"status={r.status_code} code={r.json().get('error', {}).get('code')}",
    )

    r = c.post("/api/v1/auth/reauth", json={"password": PASSWORD}, headers=auth)
    grant = r.json().get("reauth_token", "") if r.status_code == 200 else ""
    check("reauth", r.status_code == 200 and bool(grant), f"status={r.status_code}")

    r = c.post(
        "/api/v1/settings/autonomy/resume",
        headers={**auth, "X-Reauth-Token": grant},
    )
    check(
        "autonomy-resume",
        r.status_code == 200 and r.json().get("autonomy_paused") is False,
        f"status={r.status_code} paused={r.json().get('autonomy_paused')}",
    )

    r = c.post(
        "/api/v1/settings/autonomy/resume",
        headers={**auth, "X-Reauth-Token": grant},
    )
    check("reauth-grant-is-single-use", r.status_code == 401, f"status={r.status_code}")

    # --- Phase 3: AI pipeline ---------------------------------------------
    def chat(message: str) -> tuple[bool, list[tuple[str, dict]]]:
        response = c.post("/api/v1/chat/stream", json={"message": message}, headers=auth)
        ok = response.status_code == 200 and response.headers.get(
            "content-type", ""
        ).startswith("text/event-stream")
        return ok, parse_sse(response.text)

    ok, events = chat("/health")
    done = find(events, "done")
    cited = {item.get("tool") for item in done.get("citations", [])}
    check(
        "chat-direct-health",
        ok and done.get("status") == "completed" and "system.health" in cited,
        f"status={done.get('status')} cited={cited}",
    )

    ok, events = chat("show me my preferences")
    done = find(events, "done")
    cited = {item.get("tool") for item in done.get("citations", [])}
    check(
        "chat-read-tool",
        ok and done.get("status") == "completed" and "settings.get" in cited,
        f"status={done.get('status')} cited={cited}",
    )

    ok, events = chat("tell me something useful")
    done = find(events, "done")
    check(
        "chat-stream-completes",
        ok and done.get("status") == "completed" and done.get("model") == "fake:nexora-fake-1",
        f"status={done.get('status')} model={done.get('model')}",
    )
    check(
        "chat-fake-provider-warning",
        "fake_provider" in done.get("warnings", []),
        f"warnings={done.get('warnings')}",
    )
    conversation_id = done.get("conversation_id")
    r = c.get(f"/api/v1/conversations/{conversation_id}/messages")
    roles = [row.get("role") for row in r.json()] if r.status_code == 200 else []
    check("chat-persistence", roles == ["user", "assistant"], f"status={r.status_code} roles={roles}")

    ok, events = chat("change my theme to light")
    proposal = find(events, "proposal")
    done = find(events, "done")
    check(
        "mutating-creates-proposal",
        ok
        and done.get("status") == "awaiting_approval"
        and proposal.get("tool") == "settings.update_preferences",
        f"status={done.get('status')} tool={proposal.get('tool')}",
    )
    check("proposal-hash-bound", len(proposal.get("args_hash", "")) == 64, "")
    r = c.get("/api/v1/settings")
    check("proposal-not-executed", r.json().get("theme") == "dark", f"theme={r.json().get('theme')}")

    r = c.post(f"/api/v1/approvals/{proposal.get('id')}/approve", json={}, headers=auth)
    check(
        "approval-requires-reauth",
        r.status_code == 401 and r.json().get("error", {}).get("code") == "REAUTH_REQUIRED",
        f"status={r.status_code}",
    )

    r = c.post("/api/v1/auth/reauth", json={"password": PASSWORD}, headers=auth)
    grant = r.json().get("reauth_token", "") if r.status_code == 200 else ""
    r = c.post(
        f"/api/v1/approvals/{proposal.get('id')}/approve",
        json={},
        headers={**auth, "X-Reauth-Token": grant},
    )
    check(
        "approval-executes",
        r.status_code == 200 and r.json().get("status") == "executed",
        f"status={r.status_code} body={r.text[:120]}",
    )
    r = c.get("/api/v1/settings")
    check("approved-action-applied", r.json().get("theme") == "light", f"theme={r.json().get('theme')}")

    r = c.post("/api/v1/auth/reauth", json={"password": PASSWORD}, headers=auth)
    grant = r.json().get("reauth_token", "") if r.status_code == 200 else ""
    r = c.post(
        f"/api/v1/approvals/{proposal.get('id')}/approve",
        json={},
        headers={**auth, "X-Reauth-Token": grant},
    )
    check("approval-not-replayable", r.status_code == 409, f"status={r.status_code}")

    r = c.get("/api/v1/ai/usage")
    usage = r.json() if r.status_code == 200 else {}
    check(
        "usage-accounting",
        r.status_code == 200
        and usage.get("today", {}).get("calls", 0) >= 2
        and usage.get("today", {}).get("cost_usd", 0) > 0,
        f"status={r.status_code} today={usage.get('today')}",
    )
    r = c.get("/api/v1/ai/tools")
    tools = {row.get("name") for row in r.json()} if r.status_code == 200 else set()
    check(
        "tool-catalogue",
        {"system.health", "settings.get", "settings.update_preferences", "conversation.rename"}
        <= tools,
        f"tools={sorted(tools)}",
    )
    r = c.get("/api/v1/ai/models")
    models = r.json() if r.status_code == 200 else []
    check(
        "model-registry",
        r.status_code == 200 and any(m.get("model_id") == "nexora-fake-1" for m in models),
        f"status={r.status_code}",
    )
    r = c.get("/api/v1/ai/providers")
    providers = {row.get("name"): row for row in r.json()} if r.status_code == 200 else {}
    check(
        "provider-config-no-secrets",
        r.status_code == 200
        and providers.get("fake", {}).get("configured") is True
        and "api_key" not in r.text,
        f"status={r.status_code}",
    )

    # --- TOTP enrollment ---------------------------------------------------
    r = c.post("/api/v1/auth/totp/setup", headers=auth)
    setup = r.json() if r.status_code == 200 else {}
    secret = setup.get("secret", "")
    check(
        "totp-setup",
        r.status_code == 200 and setup.get("otpauth_url", "").startswith("otpauth://totp/"),
        f"status={r.status_code}",
    )

    r = c.post("/api/v1/auth/totp/enable", json={"code": totp_now(secret)}, headers=auth)
    check("totp-enable", r.status_code == 200 and r.json().get("enabled") is True, f"status={r.status_code} {r.text[:120]}")

    # --- logout and 2FA-enforced login -------------------------------------
    r = c.post("/api/v1/auth/logout", headers=auth)
    check("logout", r.status_code == 204, f"status={r.status_code}")
    r = c.get("/api/v1/auth/session")
    check("session-revoked", r.status_code == 401, f"status={r.status_code}")

    r = c.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    check("login-requires-totp", r.status_code == 401, f"status={r.status_code}")

    r = c.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD, "totp_code": "000000"})
    check("login-rejects-bad-totp", r.status_code == 401, f"status={r.status_code}")

    r = c.post(
        "/api/v1/auth/login",
        json={"email": EMAIL, "password": PASSWORD, "totp_code": totp_now(secret)},
    )
    good = r.json() if r.status_code == 200 else {}
    check("login-with-totp", r.status_code == 200 and good.get("user", {}).get("email") == EMAIL, f"status={r.status_code}")

    r = c.get("/api/v1/auth/session")
    check("session-after-2fa-login", r.status_code == 200, f"status={r.status_code}")

    # --- session inventory and global revocation ---------------------------
    r = c.get("/api/v1/auth/sessions")
    sessions = r.json() if r.status_code == 200 else []
    check("sessions-list", r.status_code == 200 and len(sessions) == 1, f"count={len(sessions)}")

    r = c.post("/api/v1/auth/logout-all", headers={"X-CSRF-Token": good.get("csrf_token", "")})
    check("logout-all", r.status_code == 204, f"status={r.status_code}")
    r = c.get("/api/v1/auth/session")
    check("session-revoked-after-logout-all", r.status_code == 401, f"status={r.status_code}")

print()
print("SMOKE RESULT:", "ALL CHECKS PASSED" if failures == 0 else f"{failures} FAILURE(S)")
sys.exit(1 if failures else 0)
