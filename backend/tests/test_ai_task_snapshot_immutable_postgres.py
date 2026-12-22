from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError

from app.ai_platform.models import (
    AIModelConfig,
    AIProviderCatalog,
    AIProviderConfig,
    AITask,
    PromptTemplate,
    PromptVersion,
)
from app.ai_platform.task_service import AITaskService, canonical_request_hash
from app.core.config import Settings
from app.identity.models import Organization, User
from app.identity.service import hash_password
from app.infrastructure.db.session import create_engine, create_session_factory
from db_config import get_test_database_url


def _settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
    )


def _sqlstate(error: DBAPIError) -> str | None:
    return getattr(error.orig, "sqlstate", None) or getattr(error.orig, "pgcode", None)


@pytest.mark.asyncio
async def test_execution_snapshot_is_immutable_for_orm_and_core_but_worker_fields_remain_mutable(
) -> None:
    """PostgreSQL trigger rejects ORM/Core snapshot changes while allowing Worker state updates."""
    engine = create_engine(_settings())
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:12]
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"snapshot-immutable-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="Snapshot Immutable Test",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(
                name="Snapshot Immutable Test",
                slug=f"snapshot-immutable-{suffix}",
            )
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
                display_name="Snapshot Test Provider",
                base_url="https://example.invalid/v1",
                credential_secret_ref="test-envelope-not-a-real-secret",
                created_by=user.id,
            )
            session.add(provider)
            await session.flush()
            model = AIModelConfig(
                organization_id=organization.id,
                provider_config_id=provider.id,
                model_code=f"snapshot-test-{suffix}",
                display_name="Snapshot Test Model",
            )
            template = PromptTemplate(
                organization_id=organization.id,
                code=f"snapshot-test-{suffix}",
                name="Snapshot Test Prompt",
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

        original_snapshot = {
            "model_code": "snapshot-test-model",
            "parameters": {"temperature": 0.1},
            "prompt": "immutable prompt v1",
        }
        async with factory() as session:
            task = await AITaskService(session).create_task(
                organization_id=organization_id,
                project_id=None,
                actor_user_id=user_id,
                task_type="requirement_analysis",
                idempotency_key=f"snapshot-immutable-{suffix}",
                endpoint_key="requirements.analyze",
                request_hash=canonical_request_hash({"snapshot_test": suffix}),
                business_type="requirement_analysis",
                business_id=uuid4(),
                model_config_id=model_id,
                prompt_version_id=prompt_id,
                execution_snapshot=original_snapshot,
            )
            task_id = task.id

        async with factory() as session:
            task = await session.get(AITask, task_id)
            assert task is not None
            task.execution_snapshot = {**original_snapshot, "model_code": "tampered-orm"}
            with pytest.raises(DBAPIError) as exc_info:
                await session.commit()
            assert _sqlstate(exc_info.value) == "55000"
            await session.rollback()

        async with factory() as session:
            with pytest.raises(DBAPIError) as exc_info:
                await session.execute(
                    update(AITask)
                    .where(AITask.id == task_id)
                    .values(
                        execution_snapshot={**original_snapshot, "model_code": "tampered-core"}
                    )
                )
                await session.commit()
            assert _sqlstate(exc_info.value) == "55000"
            await session.rollback()

        async with factory() as session:
            await session.execute(
                update(AITask)
                .where(AITask.id == task_id)
                .values(execution_snapshot=original_snapshot)
            )
            await session.commit()

        async with factory() as session:
            task = await AITaskService(session).transition(
                task_id,
                "running",
                event_type="task.started",
            )
            assert task.started_at is not None
            task.progress_current = 2
            task.progress_total = 3
            task.error_code = "WORKER_PROGRESS_TEST"
            task.error_message = "Worker-owned mutable fields remain writable"
            await session.commit()

        async with factory() as session:
            task = await session.get(AITask, task_id)
            assert task is not None
            assert task.execution_snapshot == original_snapshot
            assert task.status == "running"
            assert task.progress_current == 2
            assert task.progress_total == 3
            assert task.started_at is not None
            assert task.error_code == "WORKER_PROGRESS_TEST"
            assert task.error_message == "Worker-owned mutable fields remain writable"
    finally:
        await engine.dispose()
