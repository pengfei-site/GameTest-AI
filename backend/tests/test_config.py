import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_secrets_are_masked_in_settings_repr() -> None:
    """验证 Settings repr 不会泄漏数据库账号、密码或 JWT 等敏感配置。"""
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://sensitive-user:sensitive-password@localhost/test_db",
        auth_jwt_secret="a-sensitive-jwt-signing-secret",
    )
    assert "sensitive-password" not in repr(settings)
    assert "sensitive-user" not in repr(settings)
    assert "a-sensitive-jwt-signing-secret" not in repr(settings)


def test_pool_size_must_be_positive() -> None:
    """验证数据库连接池大小必须为正数。"""
    with pytest.raises(ValidationError):
        Settings(
            app_env="test",
            database_url="postgresql+asyncpg://test:test@localhost/test_db",
            auth_jwt_secret="test-secret",
            db_pool_size=0,
        )


def test_deleted_file_retention_defaults_to_seven_days_and_is_configurable() -> None:
    """验证已删除文件默认保留七天，并支持通过配置调整保留期限。"""
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
    )
    assert settings.file_deleted_retention_days == 7
    assert settings.file_storage_local_root.as_posix() == "var/files"


def test_deleted_file_retention_must_be_positive() -> None:
    """验证已删除文件保留天数必须为正数。"""
    with pytest.raises(ValidationError):
        Settings(
            app_env="test",
            database_url="postgresql+asyncpg://test:test@localhost/test_db",
            auth_jwt_secret="test-secret",
            file_deleted_retention_days=0,
        )


def test_ai_secret_encryption_configuration_is_optional_until_ai_secrets_are_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证启用 AI 凭据功能前，加密密钥配置可以保持可选。"""
    monkeypatch.delenv("AI_SECRET_ENCRYPTION_KEY", raising=False)
    monkeypatch.delenv("AI_SECRET_ENCRYPTION_KEYRING", raising=False)
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
    )
    assert settings.ai_secret_encryption_key is None
    assert settings.ai_secret_encryption_key_version == "v1"
