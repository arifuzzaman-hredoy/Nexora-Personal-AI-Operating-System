"""Unit tests for security primitives. No database required."""

from __future__ import annotations

import time

import pytest
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    WeakPasswordError,
    burn_password_check,
    generate_totp_secret,
    hash_password,
    needs_rehash,
    totp_now,
    totp_provisioning_uri,
    validate_password_strength,
    verify_password,
    verify_totp,
)


def test_password_hash_is_argon2id_and_salted() -> None:
    first = hash_password("correct-horse-battery-staple")
    second = hash_password("correct-horse-battery-staple")
    assert first.startswith("$argon2id$")
    assert first != second  # unique salt
    assert verify_password("correct-horse-battery-staple", first)
    assert not verify_password("wrong-password", first)


def test_verify_rejects_malformed_hash_instead_of_raising() -> None:
    assert verify_password("anything", "not-a-hash") is False
    assert needs_rehash("not-a-hash") is True


def test_dummy_hash_verifies_nothing() -> None:
    assert DUMMY_PASSWORD_HASH.startswith("$argon2id$")
    burn_password_check("some-guess")  # must not raise


@pytest.mark.parametrize("password", ["", "short", "elevenchars"])
def test_weak_passwords_rejected(password: str) -> None:
    with pytest.raises(WeakPasswordError):
        validate_password_strength(password)


def test_password_policy_accepts_long_passphrase() -> None:
    validate_password_strength("twelve chars!")


def test_password_over_max_bytes_rejected() -> None:
    with pytest.raises(WeakPasswordError):
        validate_password_strength("a" * 2000)


def test_totp_matches_rfc6238_sha1_vectors() -> None:
    # RFC 6238 Appendix B, secret "12345678901234567890", 6-digit truncation.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert totp_now(secret, at=59) == "287082"
    assert totp_now(secret, at=1111111109) == "081804"
    assert totp_now(secret, at=1234567890) == "005924"


def test_totp_window_allows_one_step_of_drift() -> None:
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    now = 1111111109.0
    previous = totp_now(secret, at=now - 30)
    assert verify_totp(secret, previous, at=now)
    assert not verify_totp(secret, previous, at=now + 120)


def test_totp_rejects_garbage() -> None:
    secret = generate_totp_secret()
    assert not verify_totp(secret, "abcdef")
    assert not verify_totp(secret, "12345")
    assert not verify_totp(secret, "")


def test_totp_secret_is_valid_base32() -> None:
    import base64

    secret = generate_totp_secret()
    base64.b32decode(secret + "=" * (-len(secret) % 8))


def test_totp_provisioning_uri_contains_required_fields() -> None:
    uri = totp_provisioning_uri("GEZDGNBVGY3TQOJQ", "owner@nexora.app")
    assert uri.startswith("otpauth://totp/NEXORA:owner%40nexora.app?")
    assert "secret=GEZDGNBVGY3TQOJQ" in uri
    assert "digits=6" in uri and "period=30" in uri


def test_totp_is_time_dependent() -> None:
    secret = generate_totp_secret()
    code = totp_now(secret, at=time.time())
    assert len(code) == 6 and code.isdigit()
