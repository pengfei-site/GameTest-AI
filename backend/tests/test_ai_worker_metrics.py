import asyncio
import os
import sys
from pathlib import Path
from uuid import uuid4


import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.ai_platform.metrics import render_ai_platform_metrics
from app.ai_platform.models import AIWorkerHeartbeat
from app.ai_platform.worker_heartbeat import run_worker_heartbeat
from app.core.config import Settings
from app.infrastructure.db.session import create_engine, create_session_factory
from app.main import create_app

from conftest import get_test_database_url


def _settings(*, metrics_token: str | None = None) -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
        ai_metrics_token=metrics_token,
    )


@pytest.mark.asyncio
async def test_metrics_endpoint_requires_a_configured_scrape_token() -> None:
    """验证内部 Prometheus 指标端点在未配置或 Token 不匹配时拒绝访问。"""
    app_without_token = create_app(_settings())
    async with AsyncClient(
        transport=ASGITransport(app=app_without_token), base_url="http://test"
    ) as client:
        response = await client.get("/internal/metrics/ai-platform")
        assert response.status_code == 404

    app_with_token = create_app(
        _settings(metrics_token="metrics-secret-for-internal-prometheus-32")
    )
    async with AsyncClient(
        transport=ASGITransport(app=app_with_token), base_url="http://test"
    ) as client:
        missing = await client.get("/internal/metrics/ai-platform")
        invalid = await client.get(
            "/internal/metrics/ai-platform",
            headers={"X-Metrics-Token": "wrong-token"},
        )
        assert missing.status_code == 403
        assert invalid.status_code == 403


@pytest.mark.asyncio
async def test_worker_process_heartbeat_is_persisted_and_exported() -> None:
    """验证 Worker 进程心跳独立于 Attempt 心跳持久化并进入 Prometheus 指标。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    worker_id = f"metrics-test-{uuid4().hex[:12]}"
    stop_event = asyncio.Event()
    heartbeat_task = asyncio.create_task(
        run_worker_heartbeat(
            factory,
            worker_id,
            stop_event,
            interval_seconds=0.05,
            process_id=12345,
        )
    )
    try:
        await asyncio.sleep(0.12)
        stop_event.set()
        await heartbeat_task

        async with factory() as session:
            worker = await session.get(AIWorkerHeartbeat, worker_id)
            assert worker is not None
            assert worker.status == "stopped"
            assert worker.process_id == 12345
            metrics = await render_ai_platform_metrics(session, worker_stale_seconds=30)
            assert f'gametest_ai_worker_up{{worker_id="{worker_id}"}} 0' in metrics
            assert "gametest_ai_oldest_queued_task_age_seconds" in metrics
            assert "gametest_ai_expired_attempt_leases" in metrics
    finally:
        stop_event.set()
        if not heartbeat_task.done():
            await heartbeat_task
        await engine.dispose()


@pytest.mark.asyncio
async def test_sigkill_leaves_worker_heartbeat_stale_and_exported_down() -> None:
    """验证 OS 强杀不会伪造 stopped，Prometheus 通过 stale 阈值判定 Worker down。"""
    worker_id = f"sigkill-test-{uuid4().hex[:12]}"
    script = f"""
import asyncio
import os
from app.ai_platform.worker_heartbeat import run_worker_heartbeat
from app.core.config import get_settings
from app.infrastructure.db.session import create_engine, create_session_factory

async def main():
    settings = get_settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    stop_event = asyncio.Event()
    heartbeat = asyncio.create_task(
        run_worker_heartbeat(
            factory,
            "{worker_id}",
            stop_event,
            interval_seconds=0.05,
            process_id=os.getpid(),
        )
    )
    await asyncio.sleep(0.15)
    print("heartbeat-ready", flush=True)
    await asyncio.Event().wait()

asyncio.run(main())
"""
    settings = _settings()
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        script,
        cwd=Path(__file__).resolve().parents[1],
        env={
            **os.environ,
            "PYTHONUNBUFFERED": "1",
            "DATABASE_URL": settings.database_url.get_secret_value(),
            "AUTH_JWT_SECRET": settings.auth_jwt_secret.get_secret_value(),
        },
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    engine = create_engine(_settings())
    factory = create_session_factory(engine)
    try:
        assert process.stdout is not None
        ready = await asyncio.wait_for(process.stdout.readline(), timeout=10)
        assert ready.strip() == b"heartbeat-ready"
        process.kill()
        await process.wait()
        await asyncio.sleep(1.1)

        async with factory() as session:
            worker = await session.get(AIWorkerHeartbeat, worker_id)
            assert worker is not None
            assert worker.status == "active"
            metrics = await render_ai_platform_metrics(session, worker_stale_seconds=1)
            assert f'gametest_ai_worker_up{{worker_id="{worker_id}"}} 0' in metrics
            await session.execute(
                delete(AIWorkerHeartbeat).where(AIWorkerHeartbeat.worker_id == worker_id)
            )
            await session.commit()
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
        await engine.dispose()
