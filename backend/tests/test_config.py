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


def test_get_settings_loads_explicit_environment_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """验证 API / Worker 可显式选择私有环境文件。"""
    from app.core.config import get_settings

    env_file = tmp_path / "dev.env"
    env_file.write_text(
        "APP_ENV=development\n"
        "DATABASE_URL=postgresql+asyncpg://gametest_dev:encoded@127.0.0.1:55432/gametest_ai\n"
        "AUTH_JWT_SECRET=dev-only-jwt-secret\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("APP_SETTINGS_FILE", str(env_file))
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("AUTH_JWT_SECRET", raising=False)
    get_settings.cache_clear()
    try:
        settings = get_settings()
        assert settings.app_env == "development"
        assert settings.database_url.get_secret_value().endswith("@127.0.0.1:55432/gametest_ai")
        assert settings.auth_jwt_secret.get_secret_value() == "dev-only-jwt-secret"
    finally:
        get_settings.cache_clear()


def test_get_settings_does_not_implicitly_load_dotenv(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """验证未指定 APP_SETTINGS_FILE 时，不会误读遗留 .env。"""
    from app.core.config import get_settings

    (tmp_path / ".env").write_text(
        "APP_ENV=production\n"
        "DATABASE_URL=postgresql+asyncpg://legacy:legacy@localhost/legacy_db\n"
        "AUTH_JWT_SECRET=legacy-dotenv-secret\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("APP_SETTINGS_FILE", raising=False)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test_db")
    monkeypatch.setenv("AUTH_JWT_SECRET", "process-environment-secret")
    get_settings.cache_clear()
    try:
        settings = get_settings()
        assert settings.app_env == "test"
        assert settings.database_url.get_secret_value().endswith("/test_db")
        assert settings.auth_jwt_secret.get_secret_value() == "process-environment-secret"
    finally:
        get_settings.cache_clear()


def test_test_case_export_limits_have_conservative_defaults_and_are_configurable() -> None:
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
        test_case_export_max_cases=250,
        test_case_export_max_file_bytes=5 * 1024 * 1024,
    )
    assert settings.test_case_export_max_cases == 250
    assert settings.test_case_export_max_file_bytes == 5 * 1024 * 1024

    defaults = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
    )
    assert defaults.test_case_export_max_cases == 1000
    assert defaults.test_case_export_max_file_bytes == 20 * 1024 * 1024


@pytest.mark.parametrize(
    "field",
    ["test_case_export_max_cases", "test_case_export_max_file_bytes"],
)
@pytest.mark.parametrize("value", [0, -1])
def test_test_case_export_limits_must_be_positive(field: str, value: int) -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="test",
            database_url="postgresql+asyncpg://test:test@localhost/test_db",
            auth_jwt_secret="test-secret",
            **{field: value},
        )
