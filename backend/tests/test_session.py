from typing import Annotated

import pytest
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.infrastructure.db.session import create_engine, get_session
from app.main import create_app

from db_config import get_test_database_url

TABLE_NAME = "pr01_session_rollback_probe"


@pytest.mark.asyncio
async def test_session_rolls_back_when_request_fails() -> None:
    """验证请求处理中发生异常时，数据库 Session 会回滚未提交的数据。"""
    settings = Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
    )
    engine = create_engine(settings)
    try:
        async with engine.begin() as connection:
            await connection.execute(text(f"DROP TABLE IF EXISTS {TABLE_NAME}"))
            await connection.execute(
                text(f"CREATE TABLE {TABLE_NAME} (id integer PRIMARY KEY, marker text NOT NULL)")
            )

        app = create_app(settings)

        @app.post("/_test/rollback")
        async def insert_then_fail(
            session: Annotated[AsyncSession, Depends(get_session)],
        ) -> dict[str, str]:
            await session.execute(
                text(f"INSERT INTO {TABLE_NAME} (id, marker) VALUES (1, 'must-rollback')")
            )
            raise RuntimeError("intentional rollback test")

        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://test",
            ) as client:
                response = await client.post("/_test/rollback")

        assert response.status_code == 500
        assert response.json()["error"]["code"] == "INTERNAL_SERVER_ERROR"

        async with engine.connect() as connection:
            result = await connection.execute(text(f"SELECT count(*) FROM {TABLE_NAME}"))
            assert result.scalar_one() == 0
    finally:
        async with engine.begin() as connection:
            await connection.execute(text(f"DROP TABLE IF EXISTS {TABLE_NAME}"))
        await engine.dispose()
