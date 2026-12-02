import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_database_url_is_masked_in_settings_repr() -> None:
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://sensitive-user:sensitive-password@localhost/test_db",
    )

    assert "sensitive-password" not in repr(settings)
    assert "sensitive-user" not in repr(settings)


def test_pool_size_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="test",
            database_url="postgresql+asyncpg://test:test@localhost/test_db",
            db_pool_size=0,
        )
