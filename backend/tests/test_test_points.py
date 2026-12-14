from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.ai_platform.models import AITask, IdempotencyRecord, OutboxEvent
from app.core.config import Settings
from app.identity.models import Organization, User
from app.infrastructure.db.session import create_engine, create_session_factory
from app.projects.models import Project
from app.requirements.models import (
    RequirementAnalysis,
    RequirementDocument,
    RequirementDocumentVersion,
    RequirementQuestion,
)
from app.test_points.models import TestPointGenerationBatch as PointGenerationBatch
from app.test_points.service import TestPointGenerationService as PointGenerationService
from db_config import get_test_database_url


def _settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
    )


@pytest.mark.asyncio
async def test_pending_question_rejects_test_point_generation_without_side_effects() -> None:
    """待确认问题必须由 Service 门禁阻断，且不创建批次、任务、Outbox 或幂等记录。"""
    engine = create_engine(_settings())
    factory = create_session_factory(engine)
    suffix = uuid4().hex
    now = datetime.now(UTC)
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"g6-{suffix}@example.com",
                password_hash="test-password-hash",
                display_name="G6 Test User",
                status="active",
                email_verified_at=now,
            )
            organization = Organization(name="G6 Test Org", slug=f"g6-{suffix[:16]}")
            session.add_all([user, organization])
            await session.flush()

            project = Project(
                organization_id=organization.id,
                name="G6 Test Project",
                key=f"G6{suffix[:8].upper()}",
                created_by=user.id,
            )
            session.add(project)
            await session.flush()

            document = RequirementDocument(
                organization_id=organization.id,
                project_id=project.id,
                title="Pending clarification",
                created_by=user.id,
            )
            session.add(document)
            await session.flush()

            version = RequirementDocumentVersion(
                organization_id=organization.id,
                project_id=project.id,
                requirement_document_id=document.id,
                version_no=1,
                extracted_text="A user can submit a refund.",
                content_sha256="a" * 64,
                created_by=user.id,
            )
            session.add(version)
            await session.flush()

            analysis = RequirementAnalysis(
                organization_id=organization.id,
                project_id=project.id,
                requirement_document_id=document.id,
                document_version_id=version.id,
                revision_no=1,
                is_current=True,
                status="succeeded",
                analysis_schema_version="1.0",
                analysis_result={"summary": "Refund submission"},
                analysis_sha256="b" * 64,
                source_content_sha256="a" * 64,
                clarification_revision=0,
                created_by=user.id,
            )
            session.add(analysis)
            await session.flush()

            question = RequirementQuestion(
                organization_id=organization.id,
                project_id=project.id,
                analysis_id=analysis.id,
                question_no=1,
                question_key="Q-001",
                question_text="Can the same refund be submitted twice?",
                question_fingerprint="c" * 64,
            )
            session.add(question)
            await session.commit()
            organization_id = organization.id
            project_id = project.id
            analysis_id = analysis.id
            actor_user_id = user.id

        async with factory() as session:
            with pytest.raises(HTTPException) as error:
                await PointGenerationService(session).create_batch(
                    organization_id=organization_id,
                    project_id=project_id,
                    analysis_id=analysis_id,
                    actor_user_id=actor_user_id,
                    idempotency_key=f"g6-{suffix}",
                    expected_clarification_revision=0,
                )
            assert error.value.status_code == 409
            assert error.value.detail["code"] == "UNRESOLVED_QUESTIONS"
            await session.rollback()

        async with factory() as session:
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(PointGenerationBatch)
                    .where(PointGenerationBatch.organization_id == organization_id)
                )
                == 0
            )
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(AITask)
                    .where(
                        AITask.task_type == "test_point_generation",
                        AITask.organization_id == organization_id,
                    )
                )
                == 0
            )
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(OutboxEvent)
                    .join(AITask, AITask.id == OutboxEvent.task_id)
                    .where(
                        AITask.task_type == "test_point_generation",
                        AITask.organization_id == organization_id,
                    )
                )
                == 0
            )
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(IdempotencyRecord)
                    .where(
                        IdempotencyRecord.endpoint_key == PointGenerationService.ENDPOINT_KEY,
                        IdempotencyRecord.organization_id == organization_id,
                        IdempotencyRecord.actor_user_id == actor_user_id,
                    )
                )
                == 0
            )
    finally:
        await engine.dispose()


def test_output_schema_version_defaults_to_legacy_for_unversioned_schema() -> None:
    from app.test_points.service import _output_schema_version

    assert _output_schema_version({}) == "legacy"
    assert (
        _output_schema_version({"type": "object", "properties": {"module": {"type": "string"}}})
        == "legacy"
    )


def test_output_schema_version_recognizes_generation_1_0() -> None:
    from app.test_points.service import _output_schema_version

    schema = {
        "type": "object",
        "properties": {"schema_version": {"const": "1.0"}},
    }
    assert _output_schema_version(schema) == "1.0"


def test_output_schema_version_rejects_unknown_explicit_version() -> None:
    from app.test_points.service import _output_schema_version

    schema = {
        "type": "object",
        "properties": {"schema_version": {"const": "2.0"}},
    }
    with pytest.raises(HTTPException) as exc_info:
        _output_schema_version(schema)
    assert exc_info.value.status_code == 422
    assert exc_info.value.detail["code"] == "TEST_POINT_OUTPUT_SCHEMA_UNSUPPORTED"


def test_system_prompt_snapshot_freezes_generation_1_asset_and_hash() -> None:
    import hashlib

    from app.test_points.prompt_v1 import SYSTEM_PROMPT_V1, SYSTEM_PROMPT_VERSION_V1
    from app.test_points.service import _system_prompt_snapshot

    snapshot = _system_prompt_snapshot("1.0")

    assert snapshot["system_prompt_text"] == SYSTEM_PROMPT_V1
    assert snapshot["system_prompt_version"] == SYSTEM_PROMPT_VERSION_V1
    assert (
        snapshot["system_prompt_sha256"]
        == hashlib.sha256(SYSTEM_PROMPT_V1.encode("utf-8")).hexdigest()
    )


def test_system_prompt_snapshot_does_not_change_legacy_contract() -> None:
    from app.test_points.service import _system_prompt_snapshot

    assert _system_prompt_snapshot("legacy") == {}
