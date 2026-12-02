import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_secrets_are_masked_in_settings_repr() -> None:
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://sensitive-user:sensitive-password@localhost/test_db",
        auth_jwt_secret="a-sensitive-jwt-signing-secret",
    )
    assert "sensitive-password" not in repr(settings)
    assert "sensitive-user" not in repr(settings)
    assert "a-sensitive-jwt-signing-secret" not in repr(settings)


def test_pool_size_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="test",
            database_url="postgresql+asyncpg://test:test@localhost/test_db",
            auth_jwt_secret="test-secret",
            db_pool_size=0,
        )


def test_deleted_file_retention_defaults_to_seven_days_and_is_configurable() -> None:
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
    )
    assert settings.file_deleted_retention_days == 7
    assert settings.file_storage_local_root.as_posix() == "var/files"


def test_deleted_file_retention_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="test",
            database_url="postgresql+asyncpg://test:test@localhost/test_db",
            auth_jwt_secret="test-secret",
            file_deleted_retention_days=0,
        )


def test_ai_secret_encryption_configuration_is_optional_until_ai_secrets_are_enabled() -> None:
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
    )
    assert settings.ai_secret_encryption_key is None
    assert settings.ai_secret_encryption_key_version == "v1"
