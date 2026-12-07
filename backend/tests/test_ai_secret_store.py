import base64

import pytest

from app.ai_platform.secrets import (
    AESGCMSecretStore,
    SecretDecryptionError,
)


def test_aes_gcm_secret_round_trip_and_random_nonce() -> None:
    """验证 AES-GCM 凭据可正确加解密，且每次加密使用不同随机 nonce。"""
    key = bytes(range(32))
    store = AESGCMSecretStore(keys={"key-1": key}, active_key_version="key-1")
    first = store.encrypt("provider-api-token", associated_data=b"org-1/provider-1")
    second = store.encrypt("provider-api-token", associated_data=b"org-1/provider-1")

    assert first != second
    assert store.decrypt(first, associated_data=b"org-1/provider-1") == "provider-api-token"


def test_aes_gcm_rejects_wrong_associated_data() -> None:
    """验证关联数据不匹配时，AES-GCM 凭据解密失败。"""
    store = AESGCMSecretStore(keys={"key-1": bytes(range(32))}, active_key_version="key-1")
    envelope = store.encrypt("secret", associated_data=b"tenant-a")

    with pytest.raises(SecretDecryptionError):
        store.decrypt(envelope, associated_data=b"tenant-b")


def test_aes_gcm_rejects_tampered_envelope() -> None:
    """验证密文信封被篡改后无法通过认证和解密。"""
    store = AESGCMSecretStore(keys={"key-1": bytes(range(32))}, active_key_version="key-1")
    envelope = store.encrypt("secret", associated_data=b"context")
    parts = envelope.split(".")
    parts[-1] = ("A" if parts[-1][0] != "A" else "B") + parts[-1][1:]

    with pytest.raises(SecretDecryptionError):
        store.decrypt(".".join(parts), associated_data=b"context")


def test_aes_gcm_requires_exactly_32_byte_keys() -> None:
    """验证 AES-GCM 密钥必须严格为 32 字节。"""
    with pytest.raises(ValueError, match="exactly 32 bytes"):
        AESGCMSecretStore(keys={"bad": b"too-short"}, active_key_version="bad")


def test_aes_gcm_requires_active_key() -> None:
    """验证配置的活动密钥版本不存在时，Secret Store 初始化失败。"""
    with pytest.raises(ValueError, match="not configured"):
        AESGCMSecretStore(keys={"other": bytes(range(32))}, active_key_version="missing")


def test_aes_gcm_reads_key_from_base64_configuration() -> None:
    """验证 Secret Store 能从 Base64 配置读取并使用加密密钥。"""
    encoded = base64.b64encode(bytes(range(32))).decode("ascii")
    store = AESGCMSecretStore.from_base64_key(encoded, key_version="key-1")

    envelope = store.encrypt("secret", associated_data=b"scope")
    assert store.decrypt(envelope, associated_data=b"scope") == "secret"


def test_aes_gcm_rejects_invalid_base64_key() -> None:
    """验证非法 Base64 密钥配置会被拒绝。"""
    with pytest.raises(ValueError, match="valid base64"):
        AESGCMSecretStore.from_base64_key("not-base64!", key_version="key-1")


def test_secret_store_reencrypts_with_active_key_and_retains_old_key_for_reads() -> None:
    """验证轮换时旧密钥仍可解密，重加密后使用新活动密钥。"""
    old_key = bytes(range(32))
    new_key = bytes(range(1, 33))
    old_store = AESGCMSecretStore(keys={"v1": old_key}, active_key_version="v1")
    envelope = old_store.encrypt("provider-secret", associated_data=b"provider-aad")
    rotated_store = AESGCMSecretStore(keys={"v1": old_key, "v2": new_key}, active_key_version="v2")

    rotated = rotated_store.reencrypt(envelope, associated_data=b"provider-aad")

    assert rotated != envelope
    assert rotated_store.key_version(rotated) == "v2"
    assert rotated_store.decrypt(rotated, associated_data=b"provider-aad") == "provider-secret"
    assert rotated_store.reencrypt(rotated, associated_data=b"provider-aad") == rotated


def test_secret_store_factory_loads_json_keyring() -> None:
    """验证部署配置可同时装载旧密钥和新活动密钥。"""
    import json

    from app.ai_platform.secrets import create_secret_store
    from app.core.config import Settings

    old_key = base64.b64encode(bytes(range(32))).decode("ascii")
    new_key = base64.b64encode(bytes(range(1, 33))).decode("ascii")
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
        ai_secret_encryption_keyring=json.dumps({"v1": old_key, "v2": new_key}),
        ai_secret_encryption_key_version="v2",
    )
    store = create_secret_store(settings)
    legacy = AESGCMSecretStore.from_base64_key(old_key, key_version="v1").encrypt(
        "legacy-secret", associated_data=b"scope"
    )
    rotated = store.reencrypt(legacy, associated_data=b"scope")
    assert store.key_version(rotated) == "v2"
    assert store.decrypt(rotated, associated_data=b"scope") == "legacy-secret"


def test_secret_store_factory_fails_closed_when_key_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证缺少凭据加密密钥时，Secret Store 工厂采取 fail-closed 策略。"""
    monkeypatch.delenv("AI_SECRET_ENCRYPTION_KEY", raising=False)
    monkeypatch.delenv("AI_SECRET_ENCRYPTION_KEYRING", raising=False)
    from app.ai_platform.secrets import SecretStoreError, create_secret_store
    from app.core.config import Settings

    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
    )
    with pytest.raises(SecretStoreError, match="not configured"):
        create_secret_store(settings)


def test_secret_store_factory_uses_deployment_key_configuration() -> None:
    """验证 Secret Store 工厂正确加载部署环境中的密钥配置。"""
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
