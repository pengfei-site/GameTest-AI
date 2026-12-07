"""Shared pytest hooks for readable test execution output."""

import inspect

import pytest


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
    print(f"\\n[测试点] {_test_point(item)} | {item.nodeid}", flush=True)
