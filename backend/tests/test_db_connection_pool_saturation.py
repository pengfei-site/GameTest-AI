from __future__ import annotations

import asyncio
import os
import time

import pytest
from sqlalchemy import text
from sqlalchemy.exc import TimeoutError as SQLAlchemyPoolTimeout

from app.core.config import Settings
from app.infrastructure.db.session import create_engine


@pytest.mark.asyncio
async def test_postgres_connection_pool_saturation_times_out_and_recovers() -> None:
    """占满真实 SQLAlchemy/PostgreSQL 连接池，验证有界等待、超时和连接释放恢复。"""
    settings = Settings(
        app_env="test",
        database_url=os.environ.get(
            "DATABASE_URL",
            "postgresql+asyncpg://gametest:gametest@localhost:5432/gametest_ai",
        ),
        auth_jwt_secret=os.environ.get(
            "AUTH_JWT_SECRET",
            "test-only-secret-do-not-use-outside-ci-0123456789abcdef",
        ),
        db_pool_size=2,
        db_max_overflow=0,
        db_pool_timeout_seconds=1.0,
    )
    engine = create_engine(settings)
    first = None
    second = None
    try:
        first = await engine.connect()
        second = await engine.connect()
        assert engine.pool.checkedout() == 2

        started = time.monotonic()
        with pytest.raises(SQLAlchemyPoolTimeout):
            await asyncio.wait_for(engine.connect(), timeout=5)
        waited_seconds = time.monotonic() - started
        assert 0.8 <= waited_seconds < 5
        assert engine.pool.checkedout() == 2

        await first.close()
        first = None
        recovered = await asyncio.wait_for(engine.connect(), timeout=2)
        try:
            assert await recovered.scalar(text("SELECT 1")) == 1
            assert engine.pool.checkedout() == 2
        finally:
            await recovered.close()
    finally:
        if first is not None:
            await first.close()
        if second is not None:
            await second.close()
        await engine.dispose()
    assert engine.pool.checkedout() == 0
