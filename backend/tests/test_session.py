import asyncio
from typing import Annotated

from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.infrastructure.db.session import create_engine, get_session
from app.main import create_app

TABLE_NAME = "pr01_session_rollback_probe"


def test_session_rolls_back_when_request_fails() -> None:
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://gametest:gametest@localhost:5432/gametest_ai",
    )

    async def prepare_table() -> None:
        engine = create_engine(settings)
        try:
            async with engine.begin() as connection:
                await connection.execute(text(f"DROP TABLE IF EXISTS {TABLE_NAME}"))
                await connection.execute(
                    text(
                        f"CREATE TABLE {TABLE_NAME} "
                        "(id integer PRIMARY KEY, marker text NOT NULL)"
                    )
                )
        finally:
            await engine.dispose()

    async def count_rows() -> int:
        engine = create_engine(settings)
        try:
            async with engine.connect() as connection:
                result = await connection.execute(
                    text(f"SELECT count(*) FROM {TABLE_NAME}")
                )
                return int(result.scalar_one())
        finally:
            await engine.dispose()

    async def drop_table() -> None:
        engine = create_engine(settings)
        try:
            async with engine.begin() as connection:
                await connection.execute(text(f"DROP TABLE IF EXISTS {TABLE_NAME}"))
        finally:
            await engine.dispose()

    asyncio.run(prepare_table())
    app = create_app(settings)

    @app.post("/_test/rollback")
    async def insert_then_fail(
        session: Annotated[AsyncSession, Depends(get_session)],
    ) -> dict[str, str]:
        await session.execute(
            text(f"INSERT INTO {TABLE_NAME} (id, marker) VALUES (1, 'must-rollback')")
        )
        raise RuntimeError("intentional rollback test")

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post("/_test/rollback")

        assert response.status_code == 500
        assert response.json()["error"]["code"] == "INTERNAL_SERVER_ERROR"
        assert asyncio.run(count_rows()) == 0
    finally:
        asyncio.run(drop_table())
