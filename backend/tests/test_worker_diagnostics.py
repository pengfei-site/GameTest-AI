import logging
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.ai_platform.provider_adapters import ProviderUnavailableError
from app.ai_platform.worker import AITaskRuntime


@pytest.mark.asyncio
async def test_provider_diagnostics_are_in_worker_log_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Provider 失败日志应展示安全诊断字段，而不依赖未格式化的 LogRecord extra。"""
    organization_id = uuid4()
    task_id = uuid4()
    attempt_id = uuid4()

    class Session:
        async def __aenter__(self) -> "Session":
            return self

        async def __aexit__(self, *_args: object) -> None:
            return None

        async def get(self, _model: object, _task_id: object) -> SimpleNamespace:
            return SimpleNamespace(
                organization_id=organization_id,
                execution_snapshot={"safe": True},
            )

        async def rollback(self) -> None:
            return None

    class Worker:
        async def heartbeat(self, _attempt_id: object) -> bool:
            return True

        async def finish_attempt(self, *_args: object, **_kwargs: object) -> str:
            return "failed"

    class Executor:
        async def execute(self, **_kwargs: object) -> dict[str, object]:
            raise ProviderUnavailableError(
                diagnostic_stage="provider_http_timeout",
                exception_type="ReadTimeout",
            )

    runtime = AITaskRuntime(
        Worker(),  # type: ignore[arg-type]
        Executor(),  # type: ignore[arg-type]
        lambda: Session(),  # type: ignore[arg-type]
    )

    with caplog.at_level(logging.WARNING, logger="app.ai_platform.worker"):
        await runtime._process(task_id, attempt_id)

    assert "provider_http_timeout" in caplog.text
    assert "ReadTimeout" in caplog.text
    assert str(task_id) in caplog.text
    assert "api_key" not in caplog.text
