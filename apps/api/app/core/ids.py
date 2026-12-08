"""UUIDv7 helpers (RFC 9562) and small ID utilities.

Time-ordered UUIDs keep B-tree indexes healthy without exposing sequence
counts. Implemented locally to avoid a dependency for ~20 lines.
"""

from __future__ import annotations

import secrets
import time
import uuid
from datetime import UTC, datetime


def uuid7(timestamp_ms: int | None = None) -> uuid.UUID:
    """Generate a UUIDv7.

    Layout: 48-bit unix millis | version 7 | 12 random bits | variant | 62 random bits.
    """
    if timestamp_ms is None:
        timestamp_ms = time.time_ns() // 1_000_000
    if not 0 <= timestamp_ms < 1 << 48:
        raise ValueError("timestamp_ms out of range for UUIDv7")

    rand_a = secrets.randbits(12)
    rand_b = secrets.randbits(62)

    value = timestamp_ms << 80
    value |= 0x7 << 76
    value |= rand_a << 64
    value |= 0b10 << 62
    value |= rand_b
    return uuid.UUID(int=value)


def uuid7_at(moment: datetime) -> uuid.UUID:
    """Generate a UUIDv7 for a specific instant (used in tests and backfills)."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return uuid7(int(moment.timestamp() * 1000))


def request_id() -> str:
    """Short, sortable request identifier for logs and error envelopes."""
    return f"req_{uuid7().hex[:26]}"


def opaque_token(nbytes: int = 32) -> str:
    """URL-safe token with no padding; used for sessions, CSRF, and re-auth."""
    return secrets.token_urlsafe(nbytes)


def token_fingerprint(token: str) -> str:
    """SHA-256 hex of a bearer token. Only fingerprints are stored."""
    import hashlib

    return hashlib.sha256(token.encode("utf-8")).hexdigest()
