"""Integration tests: health, session lifecycle, login security."""

from __future__ import annotations

import pytest
from app.core.security import totp_now
from httpx import AsyncClient

pytestmark = pytest.mark.integration

OWNER_EMAIL = "owner@nexora.app"
OWNER_PASSWORD = "correct-horse-battery-staple"


async def test_health_reports_database_and_pgvector(client: AsyncClient) -> None:
    response = await client.get("/api/v1/system/health")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["dependencies"]["database"]["status"] == "ok"
    assert body["dependencies"]["pgvector"]["status"] == "ok"
    assert body["dependencies"]["pgvector"]["detail"].startswith("v")


async def test_system_info_is_public_but_minimal(client: AsyncClient) -> None:
    response = await client.get("/api/v1/system/info")
    assert response.status_code == 200
    body = response.json()
    assert body["app_name"] == "NEXORA"
    assert "features" in body


async def test_unauthenticated_session_is_rejected(client: AsyncClient) -> None:
    response = await client.get("/api/v1/auth/session")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
    assert response.json()["error"]["request_id"].startswith("req_")


async def test_bootstrap_creates_owner_and_session(
    client: AsyncClient, owner: dict[str, object]
) -> None:
    assert client.cookies.get("nexora_session")
    response = await client.get("/api/v1/auth/session")
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["email"] == OWNER_EMAIL
    assert body["user"]["role"] == "owner"
    assert body["mode"] == "manual"
    assert body["autonomy_paused"] is False
    assert body["csrf_token"] == owner["csrf"]


async def test_second_bootstrap_is_rejected(client: AsyncClient, owner: dict) -> None:
    response = await client.post(
        "/api/v1/auth/bootstrap",
        json={"email": "other@nexora.app", "password": OWNER_PASSWORD},
    )
    assert response.status_code == 409


async def test_login_with_correct_password(
    client: AsyncClient, owner: dict
) -> None:
    client.cookies.clear()
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert response.status_code == 200, response.text
    assert response.json()["user"]["email"] == OWNER_EMAIL


async def test_login_with_wrong_password_is_generic(
    client: AsyncClient, owner: dict
) -> None:
    client.cookies.clear()
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": OWNER_EMAIL, "password": "definitely-wrong-passphrase"},
    )
    assert response.status_code == 401
    error = response.json()["error"]
    assert error["code"] == "UNAUTHENTICATED"
    # Same message for unknown users: no account enumeration.
    assert error["message"] == "Invalid email or password"
    assert client.cookies.get("nexora_session") is None


async def test_login_lockout_after_repeated_failures(
    client: AsyncClient, owner: dict
) -> None:
    from app.core.rate_limit import limiter

    client.cookies.clear()
    for _ in range(4):
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": OWNER_EMAIL, "password": "wrong-password-123"},
        )
        assert response.status_code == 401
        assert response.json()["error"]["details"]["attempts_remaining"] >= 0

    # Keep rate limiting out of the way: this test is about account lockout.
    limiter.reset()
    fifth = await client.post(
        "/api/v1/auth/login",
        json={"email": OWNER_EMAIL, "password": "wrong-password-123"},
    )
    assert fifth.status_code == 401
    assert "locked_until" in fifth.json()["error"]["details"]

    # Even the correct password is refused while locked.
    locked = await client.post(
        "/api/v1/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert locked.status_code == 401
    assert "locked_until" in locked.json()["error"]["details"]


async def test_login_rate_limit(client: AsyncClient, owner: dict) -> None:
    client.cookies.clear()
    statuses = []
    for _ in range(6):
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@nexora.app", "password": "irrelevant-passphrase"},
        )
        statuses.append(response.status_code)
    assert 429 in statuses
    rate_limited = [r for r in statuses if r == 429]
    assert rate_limited


async def test_csrf_is_required_for_mutations(client: AsyncClient, owner: dict) -> None:
    response = await client.post("/api/v1/auth/logout")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_FAILED"

    # Wrong token is also rejected.
    response = await client.post(
        "/api/v1/auth/logout", headers={"X-CSRF-Token": "not-the-right-token"}
    )
    assert response.status_code == 403


async def test_logout_revokes_session(client: AsyncClient, owner: dict) -> None:
    response = await client.post("/api/v1/auth/logout", headers=owner["headers"])
    assert response.status_code == 204

    follow_up = await client.get("/api/v1/auth/session")
    assert follow_up.status_code == 401


async def test_password_change_revokes_other_sessions(
    client: AsyncClient, owner: dict
) -> None:
    from app.main import app
    from httpx import ASGITransport

    # Second device logs in.
    second = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    async with second:
        login = await second.post(
            "/api/v1/auth/login",
            json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
        )
        assert login.status_code == 200
        assert login.json()["csrf_token"]

        change = await client.post(
            "/api/v1/auth/password",
            headers=owner["headers"],
            json={
                "current_password": OWNER_PASSWORD,
                "new_password": "a-brand-new-passphrase-2026",
            },
        )
        assert change.status_code == 204, change.text

        assert (await second.get("/api/v1/auth/session")).status_code == 401
        assert (await client.get("/api/v1/auth/session")).status_code == 200

        # Old password no longer works.
        client.cookies.clear()
        relogin = await client.post(
            "/api/v1/auth/login",
            json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
        )
        assert relogin.status_code == 401


async def test_totp_enrollment_and_login_enforcement(
    client: AsyncClient, owner: dict
) -> None:
    setup = await client.post("/api/v1/auth/totp/setup", headers=owner["headers"])
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert setup.json()["otpauth_url"].startswith("otpauth://totp/")

    enable = await client.post(
        "/api/v1/auth/totp/enable",
        headers=owner["headers"],
        json={"code": totp_now(secret)},
    )
    assert enable.status_code == 200
    assert enable.json()["enabled"] is True

    client.cookies.clear()
    without_code = await client.post(
        "/api/v1/auth/login",
        json={"email": OWNER_EMAIL, "password": OWNER_PASSWORD},
    )
    assert without_code.status_code == 401
    assert without_code.json()["error"]["code"] == "INVALID_TOTP"

    with_code = await client.post(
        "/api/v1/auth/login",
        json={
            "email": OWNER_EMAIL,
            "password": OWNER_PASSWORD,
            "totp_code": totp_now(secret),
        },
    )
    assert with_code.status_code == 200, with_code.text


async def test_reauth_grant_required_to_resume_autonomy(
    client: AsyncClient, owner: dict
) -> None:
    paused = await client.post(
        "/api/v1/settings/autonomy/pause", headers=owner["headers"]
    )
    assert paused.status_code == 200
    assert paused.json()["autonomy_paused"] is True

    denied = await client.post(
        "/api/v1/settings/autonomy/resume", headers=owner["headers"]
    )
    assert denied.status_code == 401
    assert denied.json()["error"]["code"] == "REAUTH_REQUIRED"

    reauth = await client.post(
        "/api/v1/auth/reauth",
        headers=owner["headers"],
        json={"password": OWNER_PASSWORD},
    )
    assert reauth.status_code == 200, reauth.text
    token = reauth.json()["reauth_token"]

    resumed = await client.post(
        "/api/v1/settings/autonomy/resume",
        headers={**owner["headers"], "X-Reauth-Token": token},
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["autonomy_paused"] is False

    # A re-auth grant is single-use.
    again = await client.post(
        "/api/v1/settings/autonomy/resume",
        headers={**owner["headers"], "X-Reauth-Token": token},
    )
    assert again.status_code == 401


async def test_session_listing_marks_current(client: AsyncClient, owner: dict) -> None:
    response = await client.get("/api/v1/auth/sessions")
    assert response.status_code == 200
    sessions = response.json()
    assert len(sessions) == 1
    assert sessions[0]["current"] is True
