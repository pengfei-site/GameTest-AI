from __future__ import annotations

import base64
import binascii
import secrets
from collections.abc import Mapping
from typing import Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import Settings


class SecretStoreError(Exception):
    """Base error for secret storage operations."""


class SecretDecryptionError(SecretStoreError):
    """Raised when a secret envelope cannot be authenticated or decrypted."""


class SecretStore(Protocol):
    def encrypt(self, plaintext: str, *, associated_data: bytes) -> str: ...

    def decrypt(self, envelope: str, *, associated_data: bytes) -> str: ...


class AESGCMSecretStore:
    """Versioned AES-256-GCM envelope encryption backed by deployment-provided keys."""

    _VERSION = "v1"
    _NONCE_BYTES = 12
    _KEY_BYTES = 32

    def __init__(
        self,
        *,
        keys: Mapping[str, bytes],
        active_key_version: str,
    ) -> None:
        if active_key_version not in keys:
            raise ValueError("Active AI secret encryption key is not configured")
        if not keys:
            raise ValueError("At least one AI secret encryption key is required")
        validated: dict[str, bytes] = {}
        for version, key in keys.items():
            if not version or len(version) > 32:
                raise ValueError("Invalid AI secret encryption key version")
            if len(key) != self._KEY_BYTES:
                raise ValueError("AI secret encryption keys must be exactly 32 bytes")
            validated[version] = bytes(key)
        self._keys = validated
        self._active_key_version = active_key_version

    @classmethod
    def from_base64_key(cls, encoded_key: str, *, key_version: str) -> AESGCMSecretStore:
        try:
            key = base64.b64decode(encoded_key, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("AI secret encryption key must be valid base64") from exc
        return cls(keys={key_version: key}, active_key_version=key_version)

    def encrypt(self, plaintext: str, *, associated_data: bytes) -> str:
        nonce = secrets.token_bytes(self._NONCE_BYTES)
        ciphertext = AESGCM(self._keys[self._active_key_version]).encrypt(
            nonce, plaintext.encode("utf-8"), associated_data
        )
        encoded_nonce = base64.urlsafe_b64encode(nonce).decode("ascii").rstrip("=")
        encoded_ciphertext = base64.urlsafe_b64encode(ciphertext).decode("ascii").rstrip("=")
        return ".".join(
            (self._VERSION, self._active_key_version, encoded_nonce, encoded_ciphertext)
        )

    def decrypt(self, envelope: str, *, associated_data: bytes) -> str:
        try:
            version, key_version, encoded_nonce, encoded_ciphertext = envelope.split(".")
            if version != self._VERSION:
                raise ValueError
            key = self._keys[key_version]
            nonce = base64.urlsafe_b64decode(encoded_nonce + "=" * (-len(encoded_nonce) % 4))
            ciphertext = base64.urlsafe_b64decode(
                encoded_ciphertext + "=" * (-len(encoded_ciphertext) % 4)
            )
            if len(nonce) != self._NONCE_BYTES:
                raise ValueError
            plaintext = AESGCM(key).decrypt(nonce, ciphertext, associated_data)
            return plaintext.decode("utf-8")
        except (KeyError, ValueError, UnicodeDecodeError, InvalidTag, binascii.Error) as exc:
            raise SecretDecryptionError("Stored AI secret could not be decrypted") from exc


def create_secret_store(settings: Settings) -> AESGCMSecretStore:
    configured_key = settings.ai_secret_encryption_key
    if configured_key is None:
        raise SecretStoreError("AI secret encryption key is not configured")
    try:
        return AESGCMSecretStore.from_base64_key(
            configured_key.get_secret_value(),
            key_version=settings.ai_secret_encryption_key_version,
        )
    except ValueError as exc:
        raise SecretStoreError("AI secret encryption configuration is invalid") from exc
