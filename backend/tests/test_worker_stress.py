from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.ai_platform.models import (
    AIModelConfig,
    AIProviderCatalog,
    AIProviderConfig,
    AITask,
    AITaskAttempt,
    AITaskEvent,
    OutboxEvent,
    PromptTemplate,
    PromptVersion,
)
from app.ai_platform.task_service import AITaskService, canonical_request_hash
from app.ai_platform.worker import AITaskWorker
from app.core.config import Settings
from app.identity.models import Organization, User
from app.identity.service import hash_password
from app.infrastructure.db import models as _models  # noqa: F401
from app.infrastructure.db.session import create_engine, create_session_factory

from db_config import get_test_database_url


@pytest.mark.asyncio
async def test_multi_worker_concurrent_claim_soak() -> None:
    """验证 12 个独立 Worker 连续 120 轮并发领取与完成任务，且不丢失或重复创建 Attempt。"""
    worker_count = 12
    rounds = 120
    task_count = worker_count * rounds
    suffix = uuid4().hex[:12]
    engine = create_engine(
        Settings(
            app_env="test",
            database_url=get_test_database_url(),
            auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
        )
    )
    factory = create_session_factory(engine)

    try:
        async with factory() as session:
            user = User(
                email_normalized=f"worker-soak-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="Worker Soak Test",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(
                name="Worker Soak Test",
                slug=f"worker-soak-{suffix}",
            )
            session.add_all([user, organization])
            await session.flush()

            catalog = await session.scalar(
                select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
            )
            assert catalog is not None
            provider = AIProviderConfig(
                organization_id=organization.id,
                provider_catalog_id=catalog.id,
                display_name="Worker Soak Provider",
                base_url="https://example.invalid/v1",
                credential_secret_ref="stress-test-placeholder",
                created_by=user.id,
            )
            session.add(provider)
            await session.flush()
            model = AIModelConfig(
                organization_id=organization.id,
                provider_config_id=provider.id,
                model_code="worker-soak-model",
                display_name="Worker Soak Model",
            )
            template = PromptTemplate(
                organization_id=organization.id,
                code=f"worker-soak-{suffix}",
                name="Worker Soak Prompt",
                business_type="test_point_generation",
            )
            session.add_all([model, template])
            await session.flush()
            prompt = PromptVersion(
                organization_id=organization.id,
                prompt_template_id=template.id,
                version_no=1,
                template_text="Generate test points for {{ requirement }}",
                variables_schema={"type": "object"},
                output_schema={"type": "object"},
                created_by=user.id,
            )
            session.add(prompt)
            await session.flush()

            organization_id = organization.id
            user_id = user.id
            model_id = model.id
            prompt_id = prompt.id
            task_ids = []
            service = AITaskService(session)
            for index in range(task_count):
                task = await service.create_task(
                    organization_id=organization_id,
                    project_id=None,
                    actor_user_id=user_id,
                    task_type="test_point_generation",
                    idempotency_key=f"worker-soak-{suffix}-{index}",
                    endpoint_key="worker.soak",
                    request_hash=canonical_request_hash({"run": suffix, "task_index": index}),
                    business_type="test_point_generation",
                    business_id=uuid4(),
                    model_config_id=model_id,
                    prompt_version_id=prompt_id,
                    execution_snapshot={"model_code": "worker-soak-model"},
                )
                task_ids.append(task.id)
            await session.commit()

        claim_barrier = asyncio.Barrier(worker_count)
        finish_barrier = asyncio.Barrier(worker_count)
        workers = [
            AITaskWorker(
                factory,
                worker_id=f"soak-{suffix}-{index}",
                lease_seconds=120,
                max_attempts=2,
            )
            for index in range(worker_count)
        ]

        async def run_worker(worker: AITaskWorker, worker_index: int) -> int:
            completed = 0
            for round_index in range(rounds):
                target_task_id = task_ids[worker_index * rounds + round_index]
                claimed = await worker.claim_one(task_id=target_task_id)
                assert claimed is not None, f"{worker.worker_id} could not claim its round task"
                _, attempt_id = claimed
                await claim_barrier.wait()
                outcome = await worker.finish_attempt(attempt_id, outcome="succeeded")
                assert outcome == "succeeded"
                completed += 1
                await finish_barrier.wait()
            return completed

        started = time.perf_counter()
        per_worker_completed = await asyncio.gather(
            *(run_worker(worker, index) for index, worker in enumerate(workers))
        )
        elapsed = time.perf_counter() - started

        async with factory() as session:
            tasks = list(
                (
                    await session.scalars(
                        select(AITask).where(
                            AITask.id.in_(task_ids),
                            AITask.task_type == "test_point_generation",
                        )
                    )
                ).all()
            )
            attempts = list(
                (
                    await session.scalars(
                        select(AITaskAttempt).where(AITaskAttempt.task_id.in_(task_ids))
                    )
                ).all()
            )
            events = list(
                (
                    await session.scalars(
                        select(AITaskEvent)
                        .where(AITaskEvent.task_id.in_(task_ids))
                        .order_by(AITaskEvent.task_id, AITaskEvent.sequence_no)
                    )
                ).all()
            )
            outbox_count = await session.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(OutboxEvent.task_id.in_(task_ids))
            )

        assert len(tasks) == task_count
        assert all(task.status == "succeeded" for task in tasks)
        assert len(attempts) == task_count
        assert all(attempt.status == "succeeded" for attempt in attempts)
        assert {attempt.worker_id for attempt in attempts} == {
            worker.worker_id for worker in workers
        }
        assert len(events) == task_count * 3
        event_sequences: dict[object, list[int]] = {}
        for event in events:
            event_sequences.setdefault(event.task_id, []).append(event.sequence_no)
        assert all(sequence == [1, 2, 3] for sequence in event_sequences.values())
        assert outbox_count == task_count
        assert per_worker_completed == [rounds] * worker_count

        print(
            "WORKER_SOAK_RESULT "
            f"workers={worker_count} rounds={rounds} tasks={task_count} "
            f"completed={sum(per_worker_completed)} elapsed_seconds={elapsed:.2f} "
            f"throughput_tasks_per_second={task_count / elapsed:.2f}"
        )
    finally:
        await engine.dispose()
