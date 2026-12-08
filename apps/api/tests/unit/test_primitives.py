"""Unit tests for encryption, UUIDv7, authz rules, rate limiting, and redaction."""

from __future__ import annotations

import uuid

import pytest
from app.core.authz import Level, OperatingMode, PermissionContext, Role, assert_owner
from app.core.crypto import SecretBox, SecretBoxError, hmac_fingerprint, mask_secret
from app.core.errors import PermissionDenied, RateLimited
from app.core.ids import token_fingerprint, uuid7, uuid7_at
from app.core.logging import redact
from app.core.rate_limit import SlidingWindowLimiter

MASTER_KEY = b"0123456789abcdef0123456789abcdef"


# ---------------------------------------------------------------------------
# Encryption
# ---------------------------------------------------------------------------


def test_encrypt_decrypt_roundtrip() -> None:
    box = SecretBox(MASTER_KEY, "ai_provider")
    payload = box.encrypt_text("sk-secret-value")
    assert payload[0] == 1  # version byte
    assert b"sk-secret-value" not in payload
    assert box.decrypt_text(payload) == "sk-secret-value"


def test_ciphertext_is_unique_per_call() -> None:
    box = SecretBox(MASTER_KEY, "ai_provider")
    assert box.encrypt_text("same") != box.encrypt_text("same")


def test_tampered_ciphertext_rejected() -> None:
    box = SecretBox(MASTER_KEY, "ai_provider")
    payload = bytearray(box.encrypt_text("value"))
    payload[-1] ^= 0xFF
    with pytest.raises(SecretBoxError):
        box.decrypt_text(bytes(payload))


def test_wrong_purpose_key_cannot_decrypt() -> None:
    payload = SecretBox(MASTER_KEY, "totp").encrypt_text("secret")
    with pytest.raises(SecretBoxError):
        SecretBox(MASTER_KEY, "ai_provider").decrypt_text(payload)


def test_associated_data_is_authenticated() -> None:
    box = SecretBox(MASTER_KEY, "totp")
    payload = box.encrypt_text("secret", associated_data=b"user-1")
    assert box.decrypt_text(payload, associated_data=b"user-1") == "secret"
    with pytest.raises(SecretBoxError):
        box.decrypt_text(payload, associated_data=b"user-2")


def test_truncated_payload_rejected() -> None:
    box = SecretBox(MASTER_KEY, "totp")
    with pytest.raises(SecretBoxError):
        box.decrypt_text(b"\x01short")


def test_master_key_length_enforced() -> None:
    with pytest.raises(ValueError):
        SecretBox(b"tooshort", "totp")


def test_mask_secret_never_returns_full_value() -> None:
    assert mask_secret("supersecretvalue") == "••••alue"
    assert mask_secret("") == ""


def test_hmac_fingerprint_is_keyed_and_stable() -> None:
    first = hmac_fingerprint("key-a", "127.0.0.1")
    assert first == hmac_fingerprint("key-a", "127.0.0.1")
    assert first != hmac_fingerprint("key-b", "127.0.0.1")
    assert "127.0.0.1" not in first


# ---------------------------------------------------------------------------
# IDs
# ---------------------------------------------------------------------------


def test_uuid7_shape_and_ordering() -> None:
    early = uuid7(1_700_000_000_000)
    late = uuid7(1_700_000_001_000)
    assert early.version == 7
    assert early.variant == uuid.RFC_4122
    assert str(early) < str(late)


def test_uuid7_at_is_time_based() -> None:
    from datetime import UTC, datetime

    moment = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    generated = uuid7_at(moment)
    assert generated.version == 7
    assert generated.int >> 80 == int(moment.timestamp() * 1000)


def test_token_fingerprint_is_irreversible() -> None:
    token = "my-raw-session-token"
    fingerprint = token_fingerprint(token)
    assert fingerprint != token
    assert len(fingerprint) == 64
    assert fingerprint == token_fingerprint(token)


# ---------------------------------------------------------------------------
# Authorization
# ---------------------------------------------------------------------------


def _ctx(
    mode: OperatingMode = OperatingMode.MANUAL, scopes: frozenset[str] = frozenset()
) -> PermissionContext:
    return PermissionContext(user_id="u1", role=Role.OWNER, mode=mode, scopes=scopes)


def test_manual_mode_allows_observe_analyze_plan_only() -> None:
    ctx = _ctx(OperatingMode.MANUAL)
    assert ctx.allows(Level.OBSERVE)
    assert ctx.allows(Level.ANALYZE)
    assert ctx.allows(Level.PLAN)
    assert not ctx.allows(Level.EXECUTE_APPROVED)
    assert not ctx.allows(Level.EXECUTE_ROUTINE)
    assert not ctx.allows(Level.HIGH_IMPACT)


def test_approved_execution_requires_an_approval_token() -> None:
    ctx = _ctx(OperatingMode.MANUAL)
    assert not ctx.allows(Level.EXECUTE_APPROVED)
    assert ctx.allows(Level.EXECUTE_APPROVED, approved=True)


def test_autonomous_mode_still_never_allows_unapproved_execution() -> None:
    ctx = _ctx(OperatingMode.AUTONOMOUS)
    # Routine execution requires an explicit standing grant, not just the mode.
    assert not ctx.allows(Level.EXECUTE_ROUTINE)
    assert ctx.allows(Level.EXECUTE_ROUTINE, routine_grant=True)
    assert ctx.allows(Level.EXECUTE_APPROVED, approved=True)
    # L5 is never granted by the mode; it has its own confirmation path.
    assert not ctx.allows(Level.HIGH_IMPACT, approved=True)


def test_scopes_are_required() -> None:
    ctx = _ctx(OperatingMode.ASSISTED, scopes=frozenset({"memory.read.academic"}))
    assert ctx.allows(Level.OBSERVE, frozenset({"memory.read.academic"}))
    assert not ctx.allows(Level.OBSERVE, frozenset({"memory.read.health"}))


def test_require_raises_permission_denied() -> None:
    with pytest.raises(PermissionDenied):
        _ctx(OperatingMode.MANUAL).require(Level.EXECUTE_APPROVED)


def test_viewer_role_is_denied_everything() -> None:
    ctx = PermissionContext(user_id="u2", role=Role.VIEWER, mode=OperatingMode.AUTONOMOUS)
    assert not ctx.allows(Level.OBSERVE)


def test_assert_owner_rejects_unknown_and_viewer() -> None:
    assert assert_owner("owner") is Role.OWNER
    for bad in ("viewer", "admin", "root", ""):
        with pytest.raises(PermissionDenied):
            assert_owner(bad)


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------


async def test_rate_limiter_blocks_after_limit() -> None:
    limiter = SlidingWindowLimiter()
    for _ in range(3):
        await limiter.check("k", limit=3)
    with pytest.raises(RateLimited) as exc:
        await limiter.check("k", limit=3)
    assert exc.value.retry_after >= 1


async def test_rate_limiter_is_per_key() -> None:
    limiter = SlidingWindowLimiter()
    for _ in range(3):
        await limiter.check("a", limit=3)
    await limiter.check("b", limit=3)  # unaffected by "a"


async def test_rate_limiter_reset() -> None:
    limiter = SlidingWindowLimiter()
    for _ in range(2):
        await limiter.check("k", limit=2)
    limiter.reset()
    await limiter.check("k", limit=2)


# ---------------------------------------------------------------------------
# Log redaction
# ---------------------------------------------------------------------------


def test_redact_removes_nested_secrets() -> None:
    payload = {
        "user": {"email": "a@b.c", "password": "hunter2"},
        "api_key": "abc",
        "nested": [{"session_token": "xyz"}, {"ok": "value"}],
        "authorization": "Bearer abc",
    }
    cleaned = redact(payload)
    assert cleaned["user"]["password"] == "[REDACTED]"
    assert cleaned["api_key"] == "[REDACTED]"
    assert cleaned["nested"][0]["session_token"] == "[REDACTED]"
    assert cleaned["nested"][1]["ok"] == "value"
    assert cleaned["authorization"] == "[REDACTED]"
    assert cleaned["user"]["email"] == "a@b.c"


def test_redact_credential_shaped_values_even_with_safe_keys() -> None:
    cleaned = redact({"note": "key is sk-abcdefghijklmnopqrstuvwx"})
    assert cleaned["note"] == "[REDACTED]"


def test_redact_respects_depth_limit() -> None:
    deep: dict = {}
    cursor = deep
    for _ in range(10):
        cursor["next"] = {}
        cursor = cursor["next"]
    cleaned = redact(deep)
    assert "[TRUNCATED]" in str(cleaned)
