from __future__ import annotations

import asyncio
import os
from uuid import uuid4

import pytest
from sqlalchemy import delete, select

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
from app.ai_platform.worker import AITaskRuntime, AITaskWorker, OutboxDispatcher
from app.core.config import Settings
from app.identity.models import Organization, User
from app.identity.service import hash_password
from app.infrastructure.db import models as _models  # noqa: F401
from app.infrastructure.db.session import create_engine, create_session_factory
from db_config import get_test_database_url


TASK_TYPES = (
    "requirement_analysis",
    "test_point_generation",
    "test_case_generation",
)


def _settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret=os.environ.get(
            "AUTH_JWT_SECRET",
            "test-only-secret-do-not-use-outside-ci-0123456789abcdef",
        ),
    )


class _RecordingPublisher:
    def __init__(self) -> None:
        self.task_ids: list[str] = []

    async def publish(self, task_id) -> None:
        self.task_ids.append(str(task_id))


class _TaskTypeExecutor:
    def __init__(self, task_type: str, completed: asyncio.Event) -> None:
        self.task_type = task_type
        self.completed = completed
        self.executed_task_ids: list[str] = []

    async def execute(
        self, *, organization_id, execution_snapshot: dict[str, object]
    ) -> dict[str, object]:
        assert execution_snapshot["business_type"] == self.task_type
        self.executed_task_ids.append(str(execution_snapshot["task_id"]))
        self.completed.set()
        return {
            "business_type": self.task_type,
            "worker_runtime_smoke": True,
        }


@pytest.mark.asyncio
async def test_worker_runtimes_claim_only_their_configured_task_type() -> None:
    """Exercise real PostgreSQL claim/Attempt/event transitions for all three task types.

    The executor is deliberately a deterministic test double: this verifies runtime
    routing and persistence without calling an external model provider. Provider
    execution and business ResultWriter behavior are covered by their own suites.
    """
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:12]
    worker_id = f"task-type-routing-{suffix}"
    user_id = None
    organization_id = None
    task_ids: dict[str, object] = {}

    try:
        async with factory() as session:
            user = User(
                email_normalized=f"worker-routing-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="Worker Task Type Routing Test",
                status="active",
                email_verified_at=__import__("datetime").datetime.now(
                    __import__("datetime").UTC
                ),
            )
            organization = Organization(
                name=f"Worker Task Type Routing {suffix}",
                slug=f"worker-task-routing-{suffix}",
            )
            session.add_all([user, organization])
            await session.flush()

            catalog = await session.scalar(
                select(AIProviderCatalog).where(
                    AIProviderCatalog.code == "openai_compatible"
                )
            )
            assert catalog is not None

            provider = AIProviderConfig(
                organization_id=organization.id,
                provider_catalog_id=catalog.id,
                display_name="Worker Routing Mock Provider",
                base_url="http://127.0.0.1:9/v1",
                credential_secret_ref="test-only-not-used-by-runtime-routing",
                created_by=user.id,
            )
            session.add(provider)
            await session.flush()

            model = AIModelConfig(
                organization_id=organization.id,
                provider_config_id=provider.id,
                model_code=f"worker-routing-{suffix}",
                display_name="Worker Routing Mock Model",
            )
            template = PromptTemplate(
                organization_id=organization.id,
                code=f"worker-routing-{suffix}",
                name="Worker Routing Mock Prompt",
                business_type="requirement_analysis",
            )
            session.add_all([model, template])
            await session.flush()

            prompt = PromptVersion(
                organization_id=organization.id,
                prompt_template_id=template.id,
                version_no=1,
                template_text="Test-only task runtime routing",
                variables_schema={"type": "object"},
                output_schema={"type": "object"},
                created_by=user.id,
            )
            session.add(prompt)
            await session.commit()
            user_id = user.id
            organization_id = organization.id
            model_id = model.id
            prompt_id = prompt.id

        async with factory() as session:
            for task_type in TASK_TYPES:
                task = await AITaskService(session).create_task(
                    organization_id=organization_id,
                    project_id=None,
                    actor_user_id=user_id,
                    task_type=task_type,
                    idempotency_key=f"worker-routing-{suffix}-{task_type}",
                    endpoint_key=f"worker-routing.{task_type}",
                    request_hash=canonical_request_hash(
                        {"worker_routing": suffix, "task_type": task_type}
                    ),
                    business_type=task_type,
                    business_id=uuid4(),
                    model_config_id=model_id,
                    prompt_version_id=prompt_id,
                    execution_snapshot={
                        "business_type": task_type,
                        "task_id": "",
                    },
                )
                task.execution_snapshot = {
                    **task.execution_snapshot,
                    "task_id": str(task.id),
                }
                task_ids[task_type] = task.id
            await session.commit()

        publisher = _RecordingPublisher()
        dispatcher = OutboxDispatcher(factory, publisher)
        dispatched_count = await dispatcher.dispatch_once(batch_size=len(TASK_TYPES))
        assert dispatched_count == len(TASK_TYPES)
        assert len(publisher.task_ids) == len(TASK_TYPES)
        assert set(publisher.task_ids) == {str(task_id) for task_id in task_ids.values()}

        worker = AITaskWorker(
            factory,
            worker_id=worker_id,
            lease_seconds=30,
            max_attempts=2,
        )
        stop_event = asyncio.Event()
        completion_events = {
            task_type: asyncio.Event() for task_type in TASK_TYPES
        }
        executors = {
            task_type: _TaskTypeExecutor(task_type, completion_events[task_type])
            for task_type in TASK_TYPES
        }
        runtimes = [
            AITaskRuntime(
                worker,
                executors[task_type],
                factory,
                poll_interval_seconds=0.05,
                heartbeat_interval_seconds=1,
                task_type=task_type,
            )
            for task_type in TASK_TYPES
        ]
        runtime_tasks = [
            asyncio.create_task(runtime.run(stop_event))
            for runtime in runtimes
        ]

        try:
            await asyncio.wait_for(
                asyncio.gather(*(event.wait() for event in completion_events.values())),
                timeout=15,
            )
            async with factory() as session:
                for task_type, task_id in task_ids.items():
                    task = await session.get(AITask, task_id)
                    assert task is not None
                    assert task.status == "succeeded"

                    attempts = list(
                        (
                            await session.scalars(
                                select(AITaskAttempt).where(
                                    AITaskAttempt.task_id == task_id
                                )
                            )
                        ).all()
                    )
                    assert len(attempts) == 1
                    assert attempts[0].status == "succeeded"
                    assert attempts[0].worker_id == worker_id

                    events = list(
                        (
                            await session.scalars(
                                select(AITaskEvent)
                                .where(AITaskEvent.task_id == task_id)
                                .order_by(AITaskEvent.sequence_no)
                            )
                        ).all()
                    )
                    assert [event.event_type for event in events] == [
                        "task.queued",
                        "task.started",
                        "task.succeeded",
                    ]
                    assert executors[task_type].executed_task_ids == [str(task_id)]

                outbox_rows = list(
                    (
                        await session.scalars(
                            select(OutboxEvent).where(
                                OutboxEvent.task_id.in_(list(task_ids.values()))
                            )
                        )
                    ).all()
                )
                assert len(outbox_rows) == len(TASK_TYPES)
                assert all(row.status == "dispatched" for row in outbox_rows)
        finally:
            stop_event.set()
            await asyncio.gather(*runtime_tasks, return_exceptions=True)

    finally:
        if task_ids:
            async with factory() as session:
                ids = list(task_ids.values())
                await session.execute(delete(AITaskEvent).where(AITaskEvent.task_id.in_(ids)))
                await session.execute(delete(AITaskAttempt).where(AITaskAttempt.task_id.in_(ids)))
                await session.execute(delete(OutboxEvent).where(OutboxEvent.task_id.in_(ids)))
                await session.execute(delete(IdempotencyRecord).where(IdempotencyRecord.resource_id.in_(ids)))
                await session.execute(delete(AITask).where(AITask.id.in_(ids)))
                await session.commit()

        if organization_id is not None:
            async with factory() as session:
                await session.execute(
                    delete(PromptVersion).where(PromptVersion.organization_id == organization_id)
                )
                await session.execute(
                    delete(PromptTemplate).where(PromptTemplate.organization_id == organization_id)
                )
                await session.execute(
                    delete(AIModelConfig).where(AIModelConfig.organization_id == organization_id)
                )
                await session.execute(
                    delete(AIProviderConfig).where(AIProviderConfig.organization_id == organization_id)
                )
                await session.execute(
                    delete(Organization).where(Organization.id == organization_id)
                )
                if user_id is not None:
                    await session.execute(delete(User).where(User.id == user_id))
                await session.commit()
        await engine.dispose()
