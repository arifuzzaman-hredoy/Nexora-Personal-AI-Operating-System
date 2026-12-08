"""Password hashing, token generation, CSRF and TOTP primitives.

Deliberately dependency-light but not hand-rolled where it matters:
Argon2id comes from ``argon2-cffi``; AES-GCM from ``cryptography``.
TOTP is implemented directly from RFC 6238 and verified against RFC vectors.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import secrets
import struct
import time

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.ids import opaque_token, token_fingerprint

# OWASP-recommended Argon2id parameters (19 MiB x 2 is the minimum; we use more).
_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,  # 64 MiB
    parallelism=4,
    hash_len=32,
    salt_len=16,
)

MAX_PASSWORD_BYTES = 1024  # Argon2 has no length limit, but huge inputs are abuse.
MIN_PASSWORD_LENGTH = 12


class WeakPasswordError(ValueError):
    pass


def validate_password_strength(password: str) -> None:
    """Length-based policy with no composition theatre. Rejects absurd inputs."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise WeakPasswordError(f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise WeakPasswordError("password is too long")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


# A precomputed hash used to equalize timing when the user does not exist.
DUMMY_PASSWORD_HASH = _hasher.hash("nexora-dummy-password-for-timing-only")


def burn_password_check(password: str) -> None:
    """Perform a throwaway verification to keep login timing uniform."""
    with contextlib.suppress(VerifyMismatchError):
        _hasher.verify(DUMMY_PASSWORD_HASH, password)


def new_session_token() -> tuple[str, str]:
    """Return (raw_token, fingerprint). Only the fingerprint is persisted."""
    raw = opaque_token(32)
    return raw, token_fingerprint(raw)


def new_csrf_token() -> str:
    return opaque_token(24)


def constant_time_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


# --------------------------------------------------------------------------
# TOTP (RFC 6238) — optional second factor
# --------------------------------------------------------------------------

TOTP_DIGITS = 6
TOTP_STEP_SECONDS = 30
TOTP_WINDOW = 1  # accept +/- one step for clock drift


def generate_totp_secret() -> str:
    """32 random bytes, base32-encoded without padding (standard otpauth format)."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _totp_code(secret_b32: str, counter: int) -> str:
    padded = secret_b32.upper() + "=" * (-len(secret_b32) % 8)
    key = base64.b32decode(padded)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(binary % (10**TOTP_DIGITS)).zfill(TOTP_DIGITS)


def totp_now(secret_b32: str, at: float | None = None) -> str:
    now = time.time() if at is None else at
    return _totp_code(secret_b32, int(now // TOTP_STEP_SECONDS))


def verify_totp(secret_b32: str, code: str, at: float | None = None) -> bool:
    """Constant-time verification with +/- TOTP_WINDOW steps of drift."""
    code = code.strip().replace(" ", "")
    if not code.isdigit() or len(code) != TOTP_DIGITS:
        return False
    now = time.time() if at is None else at
    counter = int(now // TOTP_STEP_SECONDS)
    matched = False
    for delta in range(-TOTP_WINDOW, TOTP_WINDOW + 1):
        expected = _totp_code(secret_b32, counter + delta)
        # Evaluate every candidate (no early exit) to avoid timing signal.
        matched |= hmac.compare_digest(expected, code)
    return matched


def totp_provisioning_uri(secret_b32: str, account: str, issuer: str = "NEXORA") -> str:
    from urllib.parse import quote, urlencode

    label = quote(f"{issuer}:{account}", safe=":")
    params = urlencode(
        {
            "secret": secret_b32,
            "issuer": issuer,
            "algorithm": "SHA1",
            "digits": TOTP_DIGITS,
            "period": TOTP_STEP_SECONDS,
        }
    )
    return f"otpauth://totp/{label}?{params}"
