from logging.config import fileConfig
from typing import Any

from sqlalchemy import Connection, pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.core.config import get_settings
from app.infrastructure.db import models as _models  # noqa: F401
from app.infrastructure.db.base import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _migration_role_statement(role: str) -> str:
    # Settings validates this as a lowercase PostgreSQL identifier.
    return f'SET ROLE "{role}"'


def run_migrations_offline() -> None:
    settings = get_settings()
    url = settings.database_url.get_secret_value()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        if settings.database_migration_role:
            context.execute(_migration_role_statement(settings.database_migration_role))
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    settings = get_settings()
    configuration: dict[str, Any] = context.config.get_section(
        context.config.config_ini_section, {}
    )
    configuration["sqlalchemy.url"] = settings.database_url.get_secret_value()
    connectable = async_engine_from_config(
        configuration, prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    async with connectable.connect() as connection:
        migration_role = settings.database_migration_role
        if migration_role:
            # Commit SET ROLE separately so Alembic can own and commit its
            # migration transaction without inheriting an outer transaction.
            await connection.exec_driver_sql(_migration_role_statement(migration_role))
            await connection.commit()
        try:
            await connection.run_sync(do_run_migrations)
        finally:
            if migration_role:
                if connection.in_transaction():
                    await connection.rollback()
                await connection.exec_driver_sql("RESET ROLE")
                await connection.commit()
    await connectable.dispose()


def run_migrations_online() -> None:
    import asyncio

    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
