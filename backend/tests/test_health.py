from typing import Annotated
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from fastapi import Query
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_liveness_endpoint() -> None:
    """验证存活探针返回成功状态和合法的请求追踪 ID。"""
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert UUID(response.headers["X-Request-ID"])


@pytest.mark.asyncio
async def test_http_errors_use_common_envelope() -> None:
    """验证 HTTP 404 错误使用统一错误响应结构并携带请求 ID。"""
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/route-that-does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]
    assert response.json()["error"]["retryable"] is False
    assert response.json()["meta"]["request_id"] == response.headers["X-Request-ID"]


@pytest.mark.asyncio
async def test_request_validation_uses_common_error_envelope() -> None:
    """验证请求参数校验失败时返回统一错误响应结构。"""
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
    )
    app = create_app(settings)

    @app.get("/_test/validated")
    async def validated(value: Annotated[int, Query(ge=1)]) -> dict[str, int]:
        return {"value": value}

    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/_test/validated", params={"value": 0})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert response.json()["error"]["details"]
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]


@pytest.mark.asyncio
async def test_readiness_endpoint_returns_success_when_database_query_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证就绪探针会执行数据库查询并在成功时返回就绪状态。"""

    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
    )
    connection = MagicMock()
    connection.execute = AsyncMock()
    connection_context = MagicMock()
    connection_context.__aenter__ = AsyncMock(return_value=connection)
    connection_context.__aexit__ = AsyncMock(return_value=None)
    engine = MagicMock()
    engine.connect.return_value = connection_context
    engine.dispose = AsyncMock()
    monkeypatch.setattr("app.main.create_engine", lambda _: engine)
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
    connection.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_readiness_endpoint_returns_service_unavailable_when_database_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证数据库查询失败时就绪探针返回 503。"""
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
    )
    connection = MagicMock()
    connection.execute = AsyncMock(
        side_effect=OperationalError("SELECT 1", {}, Exception("database unavailable"))
    )
    connection_context = MagicMock()
    connection_context.__aenter__ = AsyncMock(return_value=connection)
    connection_context.__aexit__ = AsyncMock(return_value=None)
    engine = MagicMock()
    engine.connect.return_value = connection_context
    engine.dispose = AsyncMock()
    monkeypatch.setattr("app.main.create_engine", lambda active_settings: engine)
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}


@pytest.mark.asyncio
async def test_requirement_analysis_contract_status_reports_gate_enabled() -> None:
    """验证只读契约状态接口准确报告当前 Gate 状态。"""
    settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost/test_db",
        auth_jwt_secret="test-secret",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.get("/health/requirement-analysis-contract")

    assert response.status_code == 200
    assert response.json() == {
        "contract_version": "requirement-analysis-1.0",
        "enabled": True,
    }
