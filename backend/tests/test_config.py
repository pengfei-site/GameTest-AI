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
