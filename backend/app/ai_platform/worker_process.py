from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import signal
from uuid import UUID, uuid4

import httpx

from app.ai_platform.execution import RequirementAnalysisTaskExecutor
from app.ai_platform.provider_adapters import ProviderAdapterRegistry
from app.ai_platform.secrets import create_secret_store
from app.ai_platform.worker import (
    AITaskRuntime,
    AITaskWorker,
    OutboxDispatcher,
    OutboxDispatcherRuntime,
    PostgresNotifyListener,
    PostgresNotifyPublisher,
)
from app.ai_platform.worker_heartbeat import run_worker_heartbeat
from app.core.config import get_settings
from app.infrastructure.db import models as _models  # noqa: F401
from app.infrastructure.db.session import create_engine, create_session_factory
from app.test_cases.execution import TestCaseTaskExecutor
from app.test_cases.result_writer import TestCaseTaskResultWriterRouter
from app.test_points.execution import TestPointTaskExecutor


async def run_worker_process() -> None:
    settings = get_settings()
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for shutdown_signal in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(shutdown_signal, stop_event.set)
        except NotImplementedError:
            pass

    try:
        secret_store = create_secret_store(settings)
        result_writer = TestCaseTaskResultWriterRouter()
        worker_id = settings.ai_worker_id or f"ai-worker-{uuid4().hex[:12]}"
        scoped_organization = os.getenv("AI_WORKER_ORGANIZATION_ID")
        organization_id = UUID(scoped_organization) if scoped_organization else None
        worker = AITaskWorker(
            session_factory,
            worker_id=worker_id,
            lease_seconds=settings.ai_worker_lease_seconds,
            max_attempts=settings.ai_worker_max_attempts,
            result_writer=result_writer,
            organization_id=organization_id,
        )
        provider_timeout = httpx.Timeout(
            connect=settings.ai_provider_connect_timeout_seconds,
            read=settings.ai_provider_read_timeout_seconds,
            write=settings.ai_provider_write_timeout_seconds,
            pool=settings.ai_provider_pool_timeout_seconds,
        )
        provider_registry = ProviderAdapterRegistry(timeout=provider_timeout)
        executor = RequirementAnalysisTaskExecutor(
            session_factory, secret_store, provider_registry
        )
        test_point_executor = TestPointTaskExecutor(
            session_factory, secret_store, provider_registry
        )
        test_case_executor = TestCaseTaskExecutor(
            session_factory, secret_store, provider_registry
        )
        targeted_task_id = os.getenv("AI_WORKER_TASK_ID")
        task_id_filter = UUID(targeted_task_id) if targeted_task_id else None
        runtime = AITaskRuntime(
            worker,
            executor,
            session_factory,
            poll_interval_seconds=settings.ai_worker_poll_interval_seconds,
            heartbeat_interval_seconds=settings.ai_worker_heartbeat_interval_seconds,
            task_type="requirement_analysis",
            task_id=task_id_filter,
        )
        test_point_runtime = AITaskRuntime(
            worker,
            test_point_executor,
            session_factory,
            poll_interval_seconds=settings.ai_worker_poll_interval_seconds,
            heartbeat_interval_seconds=settings.ai_worker_heartbeat_interval_seconds,
            task_type="test_point_generation",
        )
        test_case_runtime = AITaskRuntime(
            worker,
            test_case_executor,
            session_factory,
            poll_interval_seconds=settings.ai_worker_poll_interval_seconds,
            heartbeat_interval_seconds=settings.ai_worker_heartbeat_interval_seconds,
            task_type="test_case_generation",
        )
        dispatcher = OutboxDispatcher(
            session_factory,
            PostgresNotifyPublisher(session_factory),
            result_writer=result_writer,
            organization_id=organization_id,
        )
        dispatcher_runtime = OutboxDispatcherRuntime(
            dispatcher,
            poll_interval_seconds=settings.ai_outbox_poll_interval_seconds,
        )
        wake_event = asyncio.Event()
        listener_hash = hashlib.sha256(worker_id.encode("utf-8")).hexdigest()[:16]
        notification_listener = PostgresNotifyListener(
            settings.database_url.get_secret_value(),
            application_name=f"gametest-ai-listener-{listener_hash}",
        )
        logging.getLogger(__name__).info("AI worker process started")
        heartbeat_stop_event = asyncio.Event()

        runtimes_by_task_type = {
            "requirement_analysis": runtime,
            "test_point_generation": test_point_runtime,
            "test_case_generation": test_case_runtime,
        }
        selected_task_type = os.getenv("AI_WORKER_TASK_TYPE")
        if selected_task_type is not None and selected_task_type not in runtimes_by_task_type:
            raise ValueError("AI_WORKER_TASK_TYPE is not a supported task type")
        selected_runtimes = (
            [runtimes_by_task_type[selected_task_type]]
            if selected_task_type is not None
            else list(runtimes_by_task_type.values())
        )

        async def run_worker_components() -> None:
            try:
                await asyncio.gather(
                    *(
                        worker_runtime.run(stop_event, wake_event)
                        for worker_runtime in selected_runtimes
                    ),
                    dispatcher_runtime.run(stop_event),
                    notification_listener.run(stop_event, wake_event),
                )
            finally:
                heartbeat_stop_event.set()

        await asyncio.gather(
            run_worker_components(),
            run_worker_heartbeat(
                session_factory,
                worker_id,
                heartbeat_stop_event,
                interval_seconds=settings.ai_worker_process_heartbeat_interval_seconds,
                process_id=os.getpid(),
            ),
        )
    finally:
        await engine.dispose()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_worker_process())


if __name__ == "__main__":
    main()
