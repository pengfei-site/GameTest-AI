import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from app.ai_platform.models import (
    AIModelConfig,
    AIProviderCatalog,
    AIProviderConfig,
    AITask,
    AITaskAttempt,
    AITaskEvent,
    IdempotencyRecord,
    OutboxEvent,
    PromptTemplate,
    PromptVersion,
)
from app.ai_platform.task_service import AITaskService, canonical_request_hash
from app.ai_platform.worker import AITaskWorker, OutboxDispatcher
from app.api.ai_tasks import _relaunch_context, _task
from app.core.config import Settings
from app.identity.models import Membership, Organization, Role, User
from app.identity.service import hash_password
from app.infrastructure.db.session import create_engine, create_session_factory
from app.main import create_app
from app.projects.models import Project
from db_config import get_test_database_url


@pytest.mark.asyncio
async def test_task_result_resource_resolves_test_case_generation_batch() -> None:
    organization_id = uuid4()
    project_id = uuid4()
    task_id = uuid4()
    batch_id = uuid4()
    batch = SimpleNamespace(id=batch_id)

    class FakeSession:
        async def scalar(self, _statement):
            return batch

    task = SimpleNamespace(
        id=task_id,
        organization_id=organization_id,
        project_id=project_id,
        task_type="test_case_generation",
        status="succeeded",
        business_type="test_case_generation",
        business_id=batch_id,
        model_config_id=None,
        prompt_version_id=None,
        progress_current=1,
        progress_total=1,
        execution_snapshot={},
        error_code=None,
        error_message=None,
        created_by=None,
        created_at=datetime.now(UTC),
        started_at=None,
        finished_at=datetime.now(UTC),
    )

    result = await _task(task, FakeSession())

    assert result["result_resource"] == {
        "type": "test_case_generation_batch",
        "id": str(batch_id),
        "href": f"/test-cases?projectId={project_id}&batchId={batch_id}",
    }
    assert result["relaunch"] is None

    class MissingBatchSession:
        async def scalar(self, _statement):
            return None

    missing = await _task(task, MissingBatchSession())
    assert missing["result_resource"] is None


def _settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
    )


def test_relaunch_context_is_limited_to_supported_terminal_tasks() -> None:
    """验证重新发起上下文只对具备真实业务资源的可重试终态任务开放。"""
    requirement_task = SimpleNamespace(
        status="failed",
        task_type="requirement_analysis",
        business_type="requirement_analysis",
        execution_snapshot={},
    )
    assert _relaunch_context(requirement_task, True) == {"type": "requirement_analysis"}
    assert _relaunch_context(requirement_task, False) is None

    test_point_task = SimpleNamespace(
        status="partial",
        task_type="test_point_generation",
        business_type="test_point_generation",
        execution_snapshot={
            "generation_profile": "default",
            "options": {
                "include_boundary_cases": True,
                "include_negative_cases": False,
            },
        },
    )
    assert _relaunch_context(test_point_task, True) == {
        "type": "test_point_generation",
        "generation_profile": "default",
        "options": {
            "include_boundary_cases": True,
            "include_negative_cases": False,
        },
    }

    for status in ("queued", "running", "succeeded", "cancel_requested"):
        active_or_successful = SimpleNamespace(
            status=status,
            task_type="requirement_analysis",
            business_type="requirement_analysis",
            execution_snapshot={},
        )
        assert _relaunch_context(active_or_successful, True) is None

    missing_snapshot = SimpleNamespace(
        status="failed",
        task_type="test_point_generation",
        business_type="test_point_generation",
        execution_snapshot={"options": {}},
    )
    assert _relaunch_context(missing_snapshot, True) is None


def test_canonical_request_hash_is_order_independent() -> None:
    """验证幂等请求哈希不受对象字段顺序影响，但会区分不同请求内容。"""
    assert canonical_request_hash({"a": 1, "b": 2}) == canonical_request_hash({"b": 2, "a": 1})
    assert canonical_request_hash({"a": 1}) != canonical_request_hash({"a": 2})


@pytest.mark.asyncio
async def test_task_creation_idempotency_and_append_only_event_sequence() -> None:
    """验证任务幂等性、事件追加、Outbox 中断恢复上限及多 Dispatcher 并发领取互斥。"""
    engine = create_engine(_settings())
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:12]
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"ai-task-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="AI Task Test",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(name="AI Task Test", slug=f"ai-task-{suffix}")
            session.add_all([user, organization])
            await session.flush()
            catalog = (
                await session.execute(
                    select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
                )
            ).scalar_one()
            provider = AIProviderConfig(
                organization_id=organization.id,
                provider_catalog_id=catalog.id,
                display_name="Test Provider",
                base_url="https://example.invalid/v1",
                credential_secret_ref="test-envelope-not-a-real-secret",
                created_by=user.id,
            )
            session.add(provider)
            await session.flush()
            model = AIModelConfig(
                organization_id=organization.id,
                provider_config_id=provider.id,
                model_code="test-model",
                display_name="Test Model",
            )
            template = PromptTemplate(
                organization_id=organization.id,
                code=f"task-test-{suffix}",
                name="Task Test Prompt",
                business_type="requirement_analysis",
            )
            session.add_all([model, template])
            await session.flush()
            prompt = PromptVersion(
                organization_id=organization.id,
                prompt_template_id=template.id,
                version_no=1,
                template_text="Analyze: {{ input }}",
                variables_schema={"type": "object"},
                output_schema={"type": "object"},
                created_by=user.id,
            )
            session.add(prompt)
            await session.commit()
            organization_id, user_id = organization.id, user.id
            model_id, prompt_id = model.id, prompt.id

        request_payload = {"document_version_id": str(uuid4()), "mode": "strict"}
        request_hash = canonical_request_hash(request_payload)
        async with factory() as session:
            service = AITaskService(session)
            task = await service.create_task(
                organization_id=organization_id,
                project_id=None,
                actor_user_id=user_id,
                task_type="requirement_analysis",
                idempotency_key="same-request-key",
                endpoint_key="requirements.analyze",
                request_hash=request_hash,
                business_type="requirement_analysis",
                business_id=uuid4(),
                model_config_id=model_id,
                prompt_version_id=prompt_id,
                execution_snapshot={"model_code": "test-model", "prompt_version": 1},
            )
            task_id = task.id

        async with factory() as session:
            repeated = await AITaskService(session).create_task(
                organization_id=organization_id,
                project_id=None,
                actor_user_id=user_id,
                task_type="requirement_analysis",
                idempotency_key="same-request-key",
                endpoint_key="requirements.analyze",
                request_hash=request_hash,
                business_type="requirement_analysis",
                business_id=uuid4(),
                model_config_id=model_id,
                prompt_version_id=prompt_id,
                execution_snapshot={"model_code": "test-model", "prompt_version": 1},
            )
            assert repeated.id == task_id

        async with factory() as session:
            with pytest.raises(HTTPException) as exc_info:
                await AITaskService(session).create_task(
                    organization_id=organization_id,
                    project_id=None,
                    actor_user_id=user_id,
                    task_type="requirement_analysis",
                    idempotency_key="same-request-key",
                    endpoint_key="requirements.analyze",
                    request_hash=canonical_request_hash({"different": True}),
                    business_type="requirement_analysis",
                    business_id=uuid4(),
                    model_config_id=model_id,
                    prompt_version_id=prompt_id,
                    execution_snapshot={},
                )
            assert exc_info.value.status_code == 409

        async with factory() as session:
            service = AITaskService(session)
            await service.transition(task_id, "running", event_type="task.started")
            await service.transition(task_id, "succeeded", event_type="task.succeeded")

        async with factory() as session:
            second_task = await AITaskService(session).create_task(
                organization_id=organization_id,
                project_id=None,
                actor_user_id=user_id,
                task_type="requirement_analysis",
                idempotency_key="worker-task-key",
                endpoint_key="requirements.analyze",
                request_hash=canonical_request_hash({"worker": True}),
                business_type="requirement_analysis",
                business_id=uuid4(),
                model_config_id=model_id,
                prompt_version_id=prompt_id,
                execution_snapshot={"model_code": "test-model", "prompt_version": 1},
            )
            second_task_id = second_task.id

        worker = AITaskWorker(factory, worker_id="ci-worker", lease_seconds=120)
        claimed = await worker.claim_one(task_id=second_task_id)
        assert claimed is not None
        claimed_task_id, attempt_id = claimed
        assert claimed_task_id == second_task_id
        assert await worker.heartbeat(attempt_id) is True
        assert await worker.finish_attempt(attempt_id, outcome="succeeded") == "succeeded"

        async with factory() as session:
            retry_task = await AITaskService(session).create_task(
                organization_id=organization_id,
                project_id=None,
                actor_user_id=user_id,
                task_type="requirement_analysis",
                idempotency_key="retry-task-key",
                endpoint_key="requirements.analyze",
                request_hash=canonical_request_hash({"retry": True}),
                business_type="requirement_analysis",
                business_id=uuid4(),
                model_config_id=model_id,
                prompt_version_id=prompt_id,
                execution_snapshot={"model_code": "test-model", "prompt_version": 1},
            )
            retry_task_id = retry_task.id

        retry_claim = await worker.claim_one(task_id=retry_task_id)
        assert retry_claim is not None
        retry_claimed_task_id, retry_attempt_id = retry_claim
        assert retry_claimed_task_id == retry_task_id
        assert (
            await worker.finish_attempt(
                retry_attempt_id,
                outcome="failed",
                retryable=True,
                error_code="TEMPORARY_PROVIDER_ERROR",
            )
            == "queued"
        )
        assert await worker.claim_one(task_id=retry_task_id) is None

        class RecordingPublisher:
            def __init__(self) -> None:
                self.task_ids: list[UUID] = []

            async def publish(self, published_task_id: UUID) -> None:
                self.task_ids.append(published_task_id)

        publisher = RecordingPublisher()
        dispatcher = OutboxDispatcher(factory, publisher, organization_id=organization_id)
        assert await dispatcher.dispatch_once(batch_size=10) == 3
        assert set(publisher.task_ids) == {task_id, second_task_id, retry_task_id}

        async with factory() as session:
            events = list(
                (
                    await session.execute(
                        select(AITaskEvent)
                        .where(AITaskEvent.task_id == task_id)
                        .order_by(AITaskEvent.sequence_no)
                    )
                ).scalars()
            )
            assert [event.sequence_no for event in events] == [1, 2, 3]
            assert [event.payload.get("to_status") for event in events[1:]] == [
                "running",
                "succeeded",
            ]
            outbox = list(
                (
                    await session.execute(select(OutboxEvent).where(OutboxEvent.task_id == task_id))
                ).scalars()
            )
            idem = list(
                (
                    await session.execute(
                        select(IdempotencyRecord).where(IdempotencyRecord.resource_id == task_id)
                    )
                ).scalars()
            )
            assert len(outbox) == 1
            assert len(idem) == 1

        async with factory() as session:
            interrupted_task = await AITaskService(session).create_task(
                organization_id=organization_id,
                project_id=None,
                actor_user_id=user_id,
                task_type="requirement_analysis",
                idempotency_key="outbox-process-interruption-key",
                endpoint_key="requirements.analyze",
                request_hash=canonical_request_hash({"outbox_process_interruption": True}),
                business_type="requirement_analysis",
                business_id=uuid4(),
                model_config_id=model_id,
                prompt_version_id=prompt_id,
                execution_snapshot={"model_code": "test-model", "prompt_version": 1},
            )
            interrupted_task_id = interrupted_task.id

        class CrashingPublisher:
            async def publish(self, _published_task_id: UUID) -> None:
                raise SystemExit("模拟 Dispatcher 在领取后、确认投递前退出")

        interrupted_dispatcher = OutboxDispatcher(
            factory,
            CrashingPublisher(),
            lease_seconds=1,
            max_attempts=2,
            organization_id=organization_id,
        )
        with pytest.raises(SystemExit):
            await interrupted_dispatcher.dispatch_once(batch_size=1)

        async with factory() as session:
            await session.execute(
                update(OutboxEvent)
                .where(OutboxEvent.task_id == interrupted_task_id)
                .values(lease_until=datetime.now(UTC) - timedelta(seconds=1))
            )
            await session.commit()

        with pytest.raises(SystemExit):
            await interrupted_dispatcher.dispatch_once(batch_size=1)

        async with factory() as session:
            await session.execute(
                update(OutboxEvent)
                .where(OutboxEvent.task_id == interrupted_task_id)
                .values(lease_until=datetime.now(UTC) - timedelta(seconds=1))
            )
            await session.commit()

        assert await interrupted_dispatcher.dispatch_once(batch_size=1) == 0

        async with factory() as session:
            interrupted_outbox = await session.scalar(
                select(OutboxEvent).where(OutboxEvent.task_id == interrupted_task_id)
            )
            interrupted_task = await session.get(AITask, interrupted_task_id)
            interrupted_events = list(
                (
                    await session.execute(
                        select(AITaskEvent)
                        .where(AITaskEvent.task_id == interrupted_task_id)
                        .order_by(AITaskEvent.sequence_no)
                    )
                ).scalars()
            )
            assert interrupted_outbox is not None
            assert interrupted_outbox.status == "failed"
            assert interrupted_outbox.attempt_count == 2
            assert interrupted_outbox.lease_until is None
            assert interrupted_outbox.last_error == "MAX_ATTEMPTS_EXCEEDED"
            assert interrupted_task is not None
            assert interrupted_task.status == "failed"
            assert interrupted_task.error_code == "OUTBOX_DELIVERY_FAILED"
            assert [event.event_type for event in interrupted_events] == [
                "task.queued",
                "task.dispatch_failed",
            ]

        async with factory() as session:
            concurrent_dispatch_task = await AITaskService(session).create_task(
                organization_id=organization_id,
                project_id=None,
                actor_user_id=user_id,
                task_type="requirement_analysis",
                idempotency_key="concurrent-outbox-dispatch-key",
                endpoint_key="requirements.analyze",
                request_hash=canonical_request_hash({"concurrent_outbox_dispatch": True}),
                business_type="requirement_analysis",
                business_id=uuid4(),
                model_config_id=model_id,
                prompt_version_id=prompt_id,
                execution_snapshot={"model_code": "test-model"},
            )
            concurrent_dispatch_task_id = concurrent_dispatch_task.id

        class BlockingPublisher:
            def __init__(self) -> None:
                self.entered = asyncio.Event()
                self.release = asyncio.Event()
                self.published_task_ids: list[UUID] = []

            async def publish(self, published_task_id: UUID) -> None:
                self.published_task_ids.append(published_task_id)
                self.entered.set()
                await self.release.wait()

        blocking_publisher = BlockingPublisher()
        first_dispatcher = OutboxDispatcher(
            factory,
            blocking_publisher,
            lease_seconds=30,
            organization_id=organization_id,
        )
        second_dispatcher = OutboxDispatcher(
            factory,
            blocking_publisher,
            lease_seconds=30,
            organization_id=organization_id,
        )

        async with factory() as lock_session:
            async with lock_session.begin():
                locked_event = await lock_session.scalar(
                    select(OutboxEvent)
                    .where(OutboxEvent.task_id == concurrent_dispatch_task_id)
                    .with_for_update()
                )
                assert locked_event is not None
                assert await second_dispatcher.dispatch_once(batch_size=1) == 0

        first_dispatch = asyncio.create_task(first_dispatcher.dispatch_once(batch_size=1))
        try:
            await asyncio.wait_for(blocking_publisher.entered.wait(), timeout=5)
            second_claimed = await second_dispatcher.dispatch_once(batch_size=1)
            assert second_claimed == 0
        finally:
            blocking_publisher.release.set()

        assert await first_dispatch == 1
        assert blocking_publisher.published_task_ids == [concurrent_dispatch_task_id]
        async with factory() as session:
            concurrent_outbox = await session.scalar(
                select(OutboxEvent).where(OutboxEvent.task_id == concurrent_dispatch_task_id)
            )
            assert concurrent_outbox is not None
            assert concurrent_outbox.status == "dispatched"
            assert concurrent_outbox.attempt_count == 1
            assert concurrent_outbox.lease_until is None

        concurrent_business_id = uuid4()
        concurrent_hash = canonical_request_hash({"concurrent_idempotency": True})

        async def create_concurrent_task() -> UUID:
            async with factory() as concurrent_session:
                item = await AITaskService(concurrent_session).create_task(
                    organization_id=organization_id,
                    project_id=None,
                    actor_user_id=user_id,
                    task_type="requirement_analysis",
                    idempotency_key="concurrent-idempotency-key",
                    endpoint_key="requirements.analyze",
                    request_hash=concurrent_hash,
                    business_type="requirement_analysis",
                    business_id=concurrent_business_id,
                    model_config_id=model_id,
                    prompt_version_id=prompt_id,
                    execution_snapshot={"model_code": "test-model"},
                )
                return item.id

        concurrent_ids = await asyncio.gather(create_concurrent_task(), create_concurrent_task())
        assert concurrent_ids[0] == concurrent_ids[1]
        async with factory() as session:
            cancelled = await AITaskService(session).request_cancel(concurrent_ids[0])
            assert cancelled.status == "cancelled"

        async with factory() as session:
            crash_task = await AITaskService(session).create_task(
                organization_id=organization_id,
                project_id=None,
                actor_user_id=user_id,
                task_type="test_point_generation",
                idempotency_key="worker-os-crash-key",
                endpoint_key="test_points.generate",
                request_hash=canonical_request_hash({"worker_os_crash": True}),
                business_type="test_point_generation",
                business_id=uuid4(),
                model_config_id=model_id,
                prompt_version_id=prompt_id,
                execution_snapshot={"model_code": "test-model"},
            )
            crash_task_id = crash_task.id

        crash_worker_id = f"os-crash-worker-{suffix}"
        child_script = f"""
import asyncio
from uuid import UUID
from app.ai_platform.worker import AITaskWorker
from app.core.config import get_settings
from app.infrastructure.db import models as _models
from app.infrastructure.db.session import create_engine, create_session_factory

async def main():
    settings = get_settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    worker = AITaskWorker(
        factory,
        worker_id="{crash_worker_id}",
        lease_seconds=30,
        max_attempts=2,
    )
    claimed = await worker.claim_one(task_id=UUID("{crash_task_id}"))
    if claimed is None:
        raise RuntimeError("Expected the OS crash test task to be claimed")
    print(f"{{claimed[0]}}|{{claimed[1]}}", flush=True)
    await asyncio.Event().wait()

asyncio.run(main())
"""
        child_settings = _settings()
        child = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            child_script,
            cwd=Path(__file__).resolve().parents[1],
            env={
                **os.environ,
                "PYTHONUNBUFFERED": "1",
                "DATABASE_URL": child_settings.database_url.get_secret_value(),
                "AUTH_JWT_SECRET": child_settings.auth_jwt_secret.get_secret_value(),
            },
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            assert child.stdout is not None
            claimed_line = await asyncio.wait_for(child.stdout.readline(), timeout=10)
            if not claimed_line:
                assert child.stderr is not None
                child_error = (await child.stderr.read()).decode()
                raise AssertionError(f"Worker child exited before claim: {child_error}")
            claimed_task_id_text, attempt_id_text = claimed_line.decode().strip().split("|")
            assert UUID(claimed_task_id_text) == crash_task_id
            child.kill()
            await child.wait()
        finally:
            if child.returncode is None:
                child.kill()
                await child.wait()

        crashed_attempt_id = UUID(attempt_id_text)
        async with factory() as session:
            await session.execute(
                update(AITaskAttempt)
                .where(AITaskAttempt.id == crashed_attempt_id)
                .values(
                    heartbeat_at=datetime.now(UTC) - timedelta(seconds=60),
                    lease_until=datetime.now(UTC) - timedelta(seconds=1),
                )
            )
            await session.commit()

        recovery_worker = AITaskWorker(factory, worker_id="recovery-worker", max_attempts=2)
        assert await recovery_worker.recover_expired_leases(task_id=crash_task_id) == 1
        async with factory() as session:
            recovered_task = await session.get(AITask, crash_task_id)
            crashed_attempt = await session.get(AITaskAttempt, crashed_attempt_id)
            crash_events = list(
                (
                    await session.execute(
                        select(AITaskEvent)
                        .where(AITaskEvent.task_id == crash_task_id)
                        .order_by(AITaskEvent.sequence_no)
                    )
                ).scalars()
            )
            retry_outbox = await session.scalar(
                select(OutboxEvent).where(
                    OutboxEvent.task_id == crash_task_id,
                    OutboxEvent.event_type == "task.retry.1",
                )
            )
            assert recovered_task is not None and recovered_task.status == "queued"
            # Worker lease recovery must never rewrite the immutable execution snapshot.
            assert recovered_task.execution_snapshot == {"model_code": "test-model"}
            assert crashed_attempt is not None
            assert crashed_attempt.status == "failed"
            assert crashed_attempt.error_code == "WORKER_LEASE_EXPIRED"
            assert crash_events[-1].event_type == "task.lease_expired"
            assert retry_outbox is not None and retry_outbox.status == "pending"

        # A broken business ResultWriter must be isolated to its own expired task.
        class FailingResultWriter:
            async def apply(self, *_args, **_kwargs) -> None:
                raise RuntimeError("simulated missing business projection")

        async with factory() as session:
            broken_projection_task = await AITaskService(session).create_task(
                organization_id=organization_id,
                project_id=None,
                actor_user_id=user_id,
                task_type="requirement_analysis",
                idempotency_key="lease-recovery-result-writer-isolation",
                endpoint_key="requirements.analyze",
                request_hash=canonical_request_hash(
                    {"lease_recovery_result_writer_isolation": True}
                ),
                business_type="requirement_analysis",
                business_id=uuid4(),
                model_config_id=model_id,
                prompt_version_id=prompt_id,
                execution_snapshot={"model_code": "test-model"},
            )
            broken_projection_task_id = broken_projection_task.id

        failing_writer_worker = AITaskWorker(
            factory,
            worker_id=f"result-writer-isolation-{suffix}",
            max_attempts=1,
            result_writer=FailingResultWriter(),
        )
        broken_claim = await failing_writer_worker.claim_one(task_id=broken_projection_task_id)
        assert broken_claim is not None
        _, broken_attempt_id = broken_claim
        async with factory() as session:
            await session.execute(
                update(AITaskAttempt)
                .where(AITaskAttempt.id == broken_attempt_id)
                .values(lease_until=datetime.now(UTC) - timedelta(seconds=1))
            )
            await session.commit()

        assert (
            await failing_writer_worker.recover_expired_leases(task_id=broken_projection_task_id)
            == 1
        )
        async with factory() as session:
            isolated_task = await session.get(AITask, broken_projection_task_id)
            isolated_attempt = await session.get(AITaskAttempt, broken_attempt_id)
            isolated_event = await session.scalar(
                select(AITaskEvent).where(
                    AITaskEvent.task_id == broken_projection_task_id,
                    AITaskEvent.event_type == "task.lease_expired",
                )
            )
            assert isolated_task is not None
            assert isolated_task.status == "failed"
            assert isolated_task.error_code == "RESULT_PERSISTENCE_FAILED"
            assert isolated_attempt is not None
            assert isolated_attempt.status == "failed"
            assert isolated_attempt.error_code == "WORKER_LEASE_EXPIRED"
            assert isolated_event is not None
            assert isolated_event.payload["result_write_failed"] is True

        async with factory() as session:
            race_task = await AITaskService(session).create_task(
                organization_id=organization_id,
                project_id=None,
                actor_user_id=user_id,
                task_type="requirement_analysis",
                idempotency_key="multi-worker-same-task-race",
                endpoint_key="requirements.analyze",
                request_hash=canonical_request_hash({"multi_worker_same_task": True}),
                business_type="requirement_analysis",
                business_id=uuid4(),
                model_config_id=model_id,
                prompt_version_id=prompt_id,
                execution_snapshot={"model_code": "test-model"},
            )
            race_task_id = race_task.id

        competing_workers = [
            AITaskWorker(factory, worker_id=f"claim-racer-{index}-{suffix}") for index in range(8)
        ]
        competing_claims = await asyncio.gather(
            *(worker.claim_one(task_id=race_task_id) for worker in competing_workers)
        )
        successful_claims = [claim for claim in competing_claims if claim is not None]
        assert len(successful_claims) == 1

        parallel_task_ids: list[UUID] = []
        async with factory() as session:
            for index in range(8):
                parallel_task = await AITaskService(session).create_task(
                    organization_id=organization_id,
                    project_id=None,
                    actor_user_id=user_id,
                    task_type="requirement_analysis",
                    idempotency_key=f"multi-worker-parallel-{index}",
                    endpoint_key="requirements.analyze",
                    request_hash=canonical_request_hash({"multi_worker_parallel": index}),
                    business_type="requirement_analysis",
                    business_id=uuid4(),
                    model_config_id=model_id,
                    prompt_version_id=prompt_id,
                    execution_snapshot={"model_code": "test-model"},
                )
                parallel_task_ids.append(parallel_task.id)

        parallel_workers = [
            AITaskWorker(factory, worker_id=f"parallel-worker-{index}-{suffix}")
            for index in range(8)
        ]
        parallel_claims = await asyncio.gather(
            *(
                worker.claim_one(task_id=task_id)
                for worker, task_id in zip(parallel_workers, parallel_task_ids, strict=True)
            )
        )
        assert all(claim is not None for claim in parallel_claims)
        assert {claim[0] for claim in parallel_claims if claim is not None} == set(
            parallel_task_ids
        )
        async with factory() as session:
            parallel_attempts = list(
                (
                    await session.scalars(
                        select(AITaskAttempt).where(AITaskAttempt.task_id.in_(parallel_task_ids))
                    )
                ).all()
            )
            assert len(parallel_attempts) == 8
            assert {attempt.task_id for attempt in parallel_attempts} == set(parallel_task_ids)

        async with factory() as session:
            await session.execute(
                update(OutboxEvent)
                .where(OutboxEvent.status == "pending")
                .values(
                    status="dispatched",
                    dispatched_at=datetime.now(UTC),
                    lease_until=None,
                )
            )
            await session.commit()

        async with factory() as session:
            duplicate_delivery_task = await AITaskService(session).create_task(
                organization_id=organization_id,
                project_id=None,
                actor_user_id=user_id,
                task_type="requirement_analysis",
                idempotency_key="duplicate-outbox-delivery-key",
                endpoint_key="requirements.analyze",
                request_hash=canonical_request_hash({"duplicate_delivery": True}),
                business_type="requirement_analysis",
                business_id=uuid4(),
                model_config_id=model_id,
                prompt_version_id=prompt_id,
                execution_snapshot={"model_code": "test-model"},
            )
            duplicate_delivery_task_id = duplicate_delivery_task.id

        duplicate_worker = AITaskWorker(factory, worker_id=f"duplicate-worker-{suffix}")

        class PublishThenCrashOnce:
            def __init__(self) -> None:
                self.calls = 0
                self.claims: list[tuple[UUID, UUID] | None] = []

            async def publish(self, published_task_id: UUID) -> None:
                self.calls += 1
                self.claims.append(await duplicate_worker.claim_one(task_id=published_task_id))
                if self.calls == 1:
                    raise SystemExit("simulated dispatcher crash after notification publish")

        duplicate_publisher = PublishThenCrashOnce()
        duplicate_dispatcher = OutboxDispatcher(
            factory,
            duplicate_publisher,
            lease_seconds=1,
            max_attempts=2,
            organization_id=organization_id,
        )
        with pytest.raises(SystemExit):
            await duplicate_dispatcher.dispatch_once(batch_size=1)

        async with factory() as session:
            await session.execute(
                update(OutboxEvent)
                .where(OutboxEvent.task_id == duplicate_delivery_task_id)
                .values(lease_until=datetime.now(UTC) - timedelta(seconds=1))
            )
            await session.commit()

        assert await duplicate_dispatcher.dispatch_once(batch_size=1) == 1
        assert duplicate_publisher.calls == 2
        assert duplicate_publisher.claims[0] is not None
        assert duplicate_publisher.claims[1] is None
        async with factory() as session:
            duplicate_attempts = list(
                (
                    await session.scalars(
                        select(AITaskAttempt).where(
                            AITaskAttempt.task_id == duplicate_delivery_task_id
                        )
                    )
                ).all()
            )
            duplicate_outbox = await session.scalar(
                select(OutboxEvent).where(OutboxEvent.task_id == duplicate_delivery_task_id)
            )
            assert len(duplicate_attempts) == 1
            assert duplicate_outbox is not None
            assert duplicate_outbox.status == "dispatched"
            assert duplicate_outbox.attempt_count == 2
    finally:
        await engine.dispose()


def test_ai_task_api_routes_are_registered() -> None:
    """验证 AI Task 查询、取消及事件相关 API 路由均已注册。"""
    app = create_app(_settings())
    paths = set(app.openapi()["paths"])
    assert "/api/v1/projects/{project_id}/tasks" in paths
    assert "/api/v1/projects/{project_id}/tasks/{task_id}" in paths
    assert "/api/v1/projects/{project_id}/tasks/{task_id}/attempts" in paths
    assert "/api/v1/projects/{project_id}/tasks/{task_id}/events" in paths
    task_list_parameters = app.openapi()["paths"]["/api/v1/projects/{project_id}/tasks"]["get"][
        "parameters"
    ]
    assert any(
        parameter["name"] == "status" and parameter["in"] == "query"
        for parameter in task_list_parameters
    )
    assert "/api/v1/projects/{project_id}/tasks/{task_id}/events/stream" in paths
    assert "/api/v1/projects/{project_id}/tasks/{task_id}/cancel" in paths


@pytest.mark.asyncio
async def test_project_task_api_filters_attempt_order_and_project_scope() -> None:
    """通过真实 PostgreSQL 与 HTTP 请求验证任务筛选、Attempt 排序和项目隔离。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:12]
    password = "Correct-Horse-Battery-12!"
    try:
        async with factory() as session:
            now = datetime.now(UTC)
            user = User(
                email_normalized=f"ai-task-api-{suffix}@example.com",
                password_hash=hash_password(password),
                display_name="AI Task API Integration",
                status="active",
                email_verified_at=now,
            )
            organization = Organization(
                name=f"AI Task API {suffix}",
                slug=f"ai-task-api-{suffix}",
            )
            session.add_all([user, organization])
            await session.flush()

            owner_role = await session.scalar(
                select(Role).where(
                    Role.code == "owner",
                    Role.organization_id.is_(None),
                    Role.is_system.is_(True),
                )
            )
            assert owner_role is not None
            session.add(
                Membership(
                    organization_id=organization.id,
                    user_id=user.id,
                    role_id=owner_role.id,
                    status="active",
                    joined_at=now,
                )
            )

            project_a = Project(
                organization_id=organization.id,
                name="AI Task API Project A",
                key=f"TA{suffix[:10].upper()}",
                created_by=user.id,
            )
            project_b = Project(
                organization_id=organization.id,
                name="AI Task API Project B",
                key=f"TB{suffix[:10].upper()}",
                created_by=user.id,
            )
            session.add_all([project_a, project_b])
            await session.flush()

            catalog = await session.scalar(
                select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
            )
            assert catalog is not None
            provider = AIProviderConfig(
                organization_id=organization.id,
                provider_catalog_id=catalog.id,
                display_name="AI Task API Provider",
                base_url="https://example.invalid/v1",
                credential_secret_ref="test-envelope-not-a-real-secret",
                created_by=user.id,
            )
            session.add(provider)
            await session.flush()
            model = AIModelConfig(
                organization_id=organization.id,
                provider_config_id=provider.id,
                model_code=f"ai-task-api-{suffix}",
                display_name="AI Task API Model",
            )
            template = PromptTemplate(
                organization_id=organization.id,
                code=f"ai-task-api-{suffix}",
                name="AI Task API Prompt",
                business_type="requirement_analysis",
            )
            session.add_all([model, template])
            await session.flush()
            prompt = PromptVersion(
                organization_id=organization.id,
                prompt_template_id=template.id,
                version_no=1,
                template_text="Analyze: {{ input }}",
                variables_schema={"type": "object"},
                output_schema={"type": "object"},
                created_by=user.id,
            )
            session.add(prompt)
            await session.flush()

            def make_task(project_id: UUID, status: str, key: str) -> AITask:
                return AITask(
                    organization_id=organization.id,
                    project_id=project_id,
                    task_type="requirement_analysis",
                    status=status,
                    idempotency_key=f"{suffix}-{key}",
                    business_type="requirement_analysis",
                    business_id=uuid4(),
                    model_config_id=model.id,
                    prompt_version_id=prompt.id,
                    execution_snapshot={"model_code": model.model_code},
                    created_by=user.id,
                )

            failed_task_one = make_task(project_a.id, "failed", "failed-one")
            queued_task = make_task(project_a.id, "queued", "queued")
            failed_task_two = make_task(project_a.id, "failed", "failed-two")
            foreign_project_task = make_task(project_b.id, "failed", "project-b")
            session.add_all(
                [
                    failed_task_one,
                    queued_task,
                    failed_task_two,
                    foreign_project_task,
                ]
            )
            await session.flush()

            # Insert in reverse order to prove the API applies ORDER BY attempt_no.
            session.add_all(
                [
                    AITaskAttempt(
                        task_id=failed_task_one.id,
                        attempt_no=2,
                        status="failed",
                        started_at=now,
                        finished_at=now,
                        error_code="RETRYABLE",
                        error_message="Second attempt",
                    ),
                    AITaskAttempt(
                        task_id=failed_task_one.id,
                        attempt_no=1,
                        status="failed",
                        started_at=now,
                        finished_at=now,
                        error_code="RETRYABLE",
                        error_message="First attempt",
                    ),
                ]
            )
            await session.commit()
            user_email = user.email_normalized
            project_a_id = project_a.id
            project_b_id = project_b.id
            failed_task_one_id = failed_task_one.id
            foreign_project_task_id = foreign_project_task.id

        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                login = await client.post(
                    "/api/v1/auth/login",
                    json={"email": user_email, "password": password},
                )
                assert login.status_code == 200
                headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}

                filtered = await client.get(
                    f"/api/v1/projects/{project_a_id}/tasks",
                    params={"status": "failed", "page": 1, "page_size": 1},
                    headers=headers,
                )
                assert filtered.status_code == 200
                filtered_body = filtered.json()
                assert filtered_body["meta"]["total"] == 2
                assert filtered_body["meta"]["page"] == 1
                assert filtered_body["meta"]["page_size"] == 1
                assert len(filtered_body["data"]) == 1
                assert filtered_body["data"][0]["status"] == "failed"
                assert filtered_body["data"][0]["project_id"] == str(project_a_id)
                assert filtered_body["data"][0]["result_resource"] is None
                assert filtered_body["data"][0]["relaunch"] is None

                second_page = await client.get(
                    f"/api/v1/projects/{project_a_id}/tasks",
                    params={"status": "failed", "page": 2, "page_size": 1},
                    headers=headers,
                )
                assert second_page.status_code == 200
                assert second_page.json()["meta"]["total"] == 2
                assert len(second_page.json()["data"]) == 1
                assert second_page.json()["data"][0]["id"] != filtered_body["data"][0]["id"]

                attempts = await client.get(
                    f"/api/v1/projects/{project_a_id}/tasks/{failed_task_one_id}/attempts",
                    headers=headers,
                )
                assert attempts.status_code == 200
                assert [item["attempt_no"] for item in attempts.json()["data"]] == [1, 2]

                foreign_detail = await client.get(
                    f"/api/v1/projects/{project_a_id}/tasks/{foreign_project_task_id}",
                    headers=headers,
                )
                assert foreign_detail.status_code == 404

                foreign_attempts = await client.get(
                    f"/api/v1/projects/{project_a_id}/tasks/{foreign_project_task_id}/attempts",
                    headers=headers,
                )
                assert foreign_attempts.status_code == 404

                valid_foreign_project_scope = await client.get(
                    f"/api/v1/projects/{project_b_id}/tasks/{foreign_project_task_id}",
                    headers=headers,
                )
                assert valid_foreign_project_scope.status_code == 200
    finally:
        await engine.dispose()
