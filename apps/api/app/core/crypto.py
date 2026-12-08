"""Symmetric encryption for secrets at rest (AES-256-GCM) and key derivation.

Master key: 32 random bytes supplied via NEXORA_MASTER_KEY (base64 in .env).
Per-purpose subkeys are derived with HKDF-SHA256 so that a compromise of one
purpose's key material does not expose another's.

Ciphertext layout:  ``0x01 || nonce(12) || ciphertext || tag(16)``
The leading version byte allows future key/cipher rotation.
"""

from __future__ import annotations

import base64
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

CURRENT_VERSION = 1
NONCE_BYTES = 12


class SecretBoxError(ValueError):
    """Raised when ciphertext cannot be decrypted (tampered or wrong key)."""


class SecretBox:
    """Purpose-bound AES-256-GCM encryption helper."""

    def __init__(self, master_key: bytes, purpose: str) -> None:
        if len(master_key) != 32:
            raise ValueError("master key must be 32 bytes")
        self._aead = AESGCM(self._derive(master_key, purpose))

    @staticmethod
    def _derive(master_key: bytes, purpose: str) -> bytes:
        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=None,
            info=f"nexora:{purpose}".encode(),
        )
        return hkdf.derive(master_key)

    @classmethod
    def from_base64(cls, master_key_b64: str, purpose: str) -> SecretBox:
        return cls(base64.b64decode(master_key_b64, validate=True), purpose)

    def encrypt(self, plaintext: bytes, associated_data: bytes | None = None) -> bytes:
        nonce = os.urandom(NONCE_BYTES)
        ciphertext = self._aead.encrypt(nonce, plaintext, associated_data)
        return bytes([CURRENT_VERSION]) + nonce + ciphertext

    def decrypt(self, payload: bytes, associated_data: bytes | None = None) -> bytes:
        if len(payload) < 1 + NONCE_BYTES + 16:
            raise SecretBoxError("ciphertext is truncated")
        version = payload[0]
        nonce = payload[1 : 1 + NONCE_BYTES]
        ciphertext = payload[1 + NONCE_BYTES :]
        if version != CURRENT_VERSION:
            raise SecretBoxError(f"unsupported ciphertext version {version}")
        try:
            return self._aead.decrypt(nonce, ciphertext, associated_data)
        except InvalidTag as exc:
            raise SecretBoxError("ciphertext failed authentication") from exc

    def encrypt_text(self, value: str, associated_data: bytes | None = None) -> bytes:
        return self.encrypt(value.encode("utf-8"), associated_data)

    def decrypt_text(self, payload: bytes, associated_data: bytes | None = None) -> str:
        return self.decrypt(payload, associated_data).decode("utf-8")


def mask_secret(value: str, keep: int = 4) -> str:
    """Return a display-safe hint: ``••••abcd``. Never returns the full value."""
    if not value:
        return ""
    suffix = value[-keep:] if len(value) > keep else ""
    return f"••••{suffix}"


def hmac_fingerprint(secret: str | bytes, value: str) -> str:
    """Keyed fingerprint for data we must correlate but not store in the clear.

    Used for IP addresses: lets us detect repeated sources without retaining
    the address itself.
    """
    import hashlib
    import hmac as _hmac

    key = secret.encode("utf-8") if isinstance(secret, str) else secret
    return _hmac.new(key, value.encode("utf-8"), hashlib.sha256).hexdigest()
