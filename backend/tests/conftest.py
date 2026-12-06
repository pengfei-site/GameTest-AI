"""Shared pytest hooks for readable test execution output."""

import inspect
import os

from sqlalchemy.engine import make_url

import pytest

 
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


def _test_point(item: pytest.Item) -> str:
    """Return an explicit test description or a readable name-based fallback."""
    test_function = getattr(item, "obj", None)
    description = inspect.getdoc(test_function) if callable(test_function) else None
    if description:
        return " ".join(description.split())

    test_name = getattr(item, "originalname", item.name)
    description = test_name.removeprefix("test_").replace("_", " ").strip()
    return description[:1].upper() + description[1:] if description else item.nodeid


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    """Print the test point before fixtures and the test body are executed."""
    print(f"\n[测试点] {_test_point(item)} | {item.nodeid}", flush=True)
