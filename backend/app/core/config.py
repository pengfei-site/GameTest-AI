import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=None,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_name: str = "GameTest AI API"
    database_url: SecretStr
    database_migration_role: str | None = Field(
        default=None, min_length=1, max_length=63, pattern=r"^[a-z_][a-z0-9_]*$"
    )
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    log_level: str = "INFO"
    auth_jwt_secret: SecretStr
    auth_jwt_issuer: str = "gametest-ai"
    auth_jwt_audience: str = "gametest-ai-api"
    auth_access_token_ttl_minutes: int = Field(default=30, ge=1, le=1440)
    auth_refresh_token_ttl_days: int = Field(default=7, ge=1, le=90)
    auth_cookie_secure: bool | None = None
    file_storage_local_root: Path = Path("./var/files")
    file_deleted_retention_days: int = Field(default=7, ge=1, le=3650)
    test_case_export_max_cases: int = Field(default=1000, ge=1)
    test_case_export_max_file_bytes: int = Field(default=20 * 1024 * 1024, ge=1)
    ai_secret_encryption_key: SecretStr | None = None
    ai_secret_encryption_keyring: SecretStr | None = None
    ai_secret_encryption_key_version: str = Field(default="v1", min_length=1, max_length=32)
    ai_configuration_audit_writes_enabled: bool = False
    ai_configuration_provider_writes_enabled: bool = False
    ai_configuration_model_writes_enabled: bool = False
    ai_configuration_prompt_writes_enabled: bool = False
    ai_worker_id: str | None = Field(default=None, min_length=1, max_length=120)
    ai_worker_poll_interval_seconds: float = Field(default=1.0, gt=0, le=60)
    ai_worker_heartbeat_interval_seconds: float = Field(default=25.0, gt=0, le=60)
    ai_worker_lease_seconds: int = Field(default=90, ge=30, le=600)
    ai_worker_max_attempts: int = Field(default=5, ge=1, le=20)
    ai_outbox_poll_interval_seconds: float = Field(default=1.0, gt=0, le=60)
    ai_worker_process_heartbeat_interval_seconds: float = Field(default=10.0, gt=1, le=60)
    ai_worker_process_heartbeat_stale_seconds: int = Field(default=45, ge=5, le=600)
    ai_metrics_token: SecretStr | None = Field(default=None, min_length=32)


@lru_cache
def get_settings() -> Settings:
    # No implicit .env fallback: callers must select a private file explicitly.
    # Dev scripts set APP_SETTINGS_FILE=.env.dev; Compose injects E2E variables.
    env_file = os.environ.get("APP_SETTINGS_FILE") or None
    return Settings(_env_file=env_file)  # type: ignore[call-arg]  # Values are supplied by configured environment sources.
