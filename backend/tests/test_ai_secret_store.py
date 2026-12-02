import base64

import pytest

from app.ai_platform.secrets import (
    AESGCMSecretStore,
    SecretDecryptionError,
)


def test_aes_gcm_secret_round_trip_and_random_nonce() -> None:
    key = bytes(range(32))
    store = AESGCMSecretStore(keys={"key-1": key}, active_key_version="key-1")
    first = store.encrypt("provider-api-token", associated_data=b"org-1/provider-1")
    second = store.encrypt("provider-api-token", associated_data=b"org-1/provider-1")

    assert first != second
    assert store.decrypt(first, associated_data=b"org-1/provider-1") == "provider-api-token"


def test_aes_gcm_rejects_wrong_associated_data() -> None:
    store = AESGCMSecretStore(keys={"key-1": bytes(range(32))}, active_key_version="key-1")
    envelope = store.encrypt("secret", associated_data=b"tenant-a")

    with pytest.raises(SecretDecryptionError):
        store.decrypt(envelope, associated_data=b"tenant-b")


def test_aes_gcm_rejects_tampered_envelope() -> None:
    store = AESGCMSecretStore(keys={"key-1": bytes(range(32))}, active_key_version="key-1")
    envelope = store.encrypt("secret", associated_data=b"context")
    parts = envelope.split(".")
    parts[-1] = ("A" if parts[-1][0] != "A" else "B") + parts[-1][1:]

    with pytest.raises(SecretDecryptionError):
        store.decrypt(".".join(parts), associated_data=b"context")


def test_aes_gcm_requires_exactly_32_byte_keys() -> None:
    with pytest.raises(ValueError, match="exactly 32 bytes"):
        AESGCMSecretStore(keys={"bad": b"too-short"}, active_key_version="bad")


def test_aes_gcm_requires_active_key() -> None:
    with pytest.raises(ValueError, match="not configured"):
        AESGCMSecretStore(keys={"other": bytes(range(32))}, active_key_version="missing")


def test_aes_gcm_reads_key_from_base64_configuration() -> None:
    encoded = base64.b64encode(bytes(range(32))).decode("ascii")
    store = AESGCMSecretStore.from_base64_key(encoded, key_version="key-1")

    envelope = store.encrypt("secret", associated_data=b"scope")
    assert store.decrypt(envelope, associated_data=b"scope") == "secret"


def test_aes_gcm_rejects_invalid_base64_key() -> None:
    with pytest.raises(ValueError, match="valid base64"):
        AESGCMSecretStore.from_base64_key("not-base64!", key_version="key-1")


def test_secret_store_factory_fails_closed_when_key_is_missing() -> None:
    from app.ai_platform.secrets import SecretStoreError, create_secret_store
    from app.core.config import Settings

    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
    )
    with pytest.raises(SecretStoreError, match="not configured"):
        create_secret_store(settings)


def test_secret_store_factory_uses_deployment_key_configuration() -> None:
    from app.ai_platform.secrets import create_secret_store
    from app.core.config import Settings

    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
        ai_secret_encryption_key=base64.b64encode(bytes(range(32))).decode("ascii"),
    )
    store = create_secret_store(settings)
    envelope = store.encrypt("secret", associated_data=b"scope")
    assert store.decrypt(envelope, associated_data=b"scope") == "secret"
