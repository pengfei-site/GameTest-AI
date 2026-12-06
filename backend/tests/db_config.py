"""Shared configuration for PostgreSQL integration tests."""

import os

from sqlalchemy.engine import make_url


def get_test_database_url() -> str:
    """Return an explicitly configured, isolated PostgreSQL test database URL."""
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        raise RuntimeError(
            "TEST_DATABASE_URL must point to a dedicated PostgreSQL test database."
        )

    parsed_url = make_url(database_url)
    if parsed_url.drivername != "postgresql+asyncpg" or not (
        parsed_url.database and parsed_url.database.endswith("_test")
    ):
        raise RuntimeError(
            "TEST_DATABASE_URL must use postgresql+asyncpg and a database name ending in '_test'."
        )
    return database_url
