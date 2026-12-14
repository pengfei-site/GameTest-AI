from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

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


async def _create_profile_selection_fixture(session: AsyncSession, suffix: str) -> dict[str, UUID]:
    """Create real PostgreSQL rows consumed by TestPointGenerationService."""
    from app.ai_platform.models import (
        AIModelConfig,
        AIProviderCatalog,
        AIProviderConfig,
        PromptTemplate,
        PromptVersion,
    )

    now = datetime.now(UTC)
    user = User(
        email_normalized=f"profile-{suffix}@example.com",
        password_hash="test-password-hash",
        display_name="Profile Selection Test",
        status="active",
        email_verified_at=now,
    )
    organization = Organization(name="Profile Selection Org", slug=f"profile-{suffix}")
    session.add_all([user, organization])
    await session.flush()

    project = Project(
        organization_id=organization.id,
        name="Profile Selection Project",
        key=f"PS{suffix[:8].upper()}",
        created_by=user.id,
    )
    session.add(project)
    await session.flush()

    document = RequirementDocument(
        organization_id=organization.id,
        project_id=project.id,
        title="Profile selection requirement",
        created_by=user.id,
    )
    session.add(document)
    await session.flush()

    document_version = RequirementDocumentVersion(
        organization_id=organization.id,
        project_id=project.id,
        requirement_document_id=document.id,
        version_no=1,
        extracted_text="The player can claim a reward once.",
        content_sha256="d" * 64,
        created_by=user.id,
    )
    session.add(document_version)
    await session.flush()

    catalog = await session.scalar(
        select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
    )
    assert catalog is not None
    provider = AIProviderConfig(
        organization_id=organization.id,
        provider_catalog_id=catalog.id,
        display_name="Profile Selection Provider",
        base_url="https://api.example.invalid/v1",
        credential_secret_ref="test-secret-reference",
        status="active",
        created_by=user.id,
    )
    session.add(provider)
    await session.flush()

    model = AIModelConfig(
        organization_id=organization.id,
        provider_config_id=provider.id,
        model_code="profile-selection-model",
        display_name="Profile Selection Model",
        parameters={"temperature": 0},
        capabilities={"json_mode": True},
        is_enabled=True,
    )
    session.add(model)
    await session.flush()

    analysis = RequirementAnalysis(
        organization_id=organization.id,
        project_id=project.id,
        requirement_document_id=document.id,
        document_version_id=document_version.id,
        revision_no=1,
        is_current=True,
        status="succeeded",
        analysis_schema_version="1.0",
        analysis_result={
            "summary": "Reward claim",
            "business_rules": [
                {
                    "rule_id": "R001",
                    "description": "A reward can only be claimed once.",
                    "source_text": "The player can claim a reward once.",
                }
            ],
            "design_intents": [],
            "design_risks": [],
        },
        analysis_sha256="e" * 64,
        source_content_sha256="d" * 64,
        clarification_revision=0,
        model_config_id=model.id,
        created_by=user.id,
    )
    session.add(analysis)
    await session.flush()

    async def add_prompt(
        *,
        code: str,
        organization_id: UUID,
        name: str,
        version_no: int,
        template_text: str,
        output_schema: dict[str, object],
    ) -> tuple[PromptTemplate, PromptVersion]:
        template = PromptTemplate(
            organization_id=organization_id,
            code=code,
            name=name,
            business_type="test_point_generation",
            is_enabled=True,
        )
        session.add(template)
        await session.flush()
        version = PromptVersion(
            organization_id=organization_id,
            prompt_template_id=template.id,
            version_no=version_no,
            template_text=template_text,
            variables_schema={"type": "object"},
            output_schema=output_schema,
            created_by=user.id,
        )
        return template, version

    legacy_template, legacy_version = await add_prompt(
        code="default",
        organization_id=None,
        name="Legacy Default",
        version_no=1,
        template_text="LEGACY DEFAULT {{ generation_profile }}",
        output_schema={"type": "object", "properties": {"module": {"type": "string"}}},
    )
    global_v1_template, global_v1 = await add_prompt(
        code="test-point-generation-1",
        organization_id=None,
        name="Global Generation 1.0",
        version_no=99,
        template_text="GLOBAL GEN1 {{ generation_profile }}",
        output_schema={
            "type": "object",
            "properties": {"schema_version": {"const": "1.0"}},
        },
    )
    org_v1_template, org_v1 = await add_prompt(
        code="test-point-generation-1",
        organization_id=organization.id,
        name="Organization Generation 1.0",
        version_no=1,
        template_text="ORG GEN1 VERSION 1 {{ generation_profile }}",
        output_schema={
            "type": "object",
            "properties": {"schema_version": {"const": "1.0"}},
        },
    )
    session.add_all(
        [
            legacy_template,
            legacy_version,
            global_v1_template,
            global_v1,
            org_v1_template,
            org_v1,
        ]
    )
    await session.flush()

    org_v2 = PromptVersion(
        organization_id=organization.id,
        prompt_template_id=org_v1_template.id,
        version_no=2,
        template_text="ORG GEN1 VERSION 2 {{ generation_profile }}",
        variables_schema={"type": "object"},
        output_schema={
            "type": "object",
            "properties": {"schema_version": {"const": "1.0"}},
        },
        created_by=user.id,
    )
    session.add(org_v2)
    await session.flush()
    await session.commit()

    return {
        "organization_id": organization.id,
        "project_id": project.id,
        "analysis_id": analysis.id,
        "actor_user_id": user.id,
        "legacy_template_id": legacy_template.id,
        "legacy_version_id": legacy_version.id,
        "global_v1_template_id": global_v1_template.id,
        "global_v1_version_id": global_v1.id,
        "org_v1_template_id": org_v1_template.id,
        "org_v1_version_id": org_v1.id,
        "org_v2_version_id": org_v2.id,
    }


@pytest.mark.asyncio
async def test_database_profile_selection_isolated_and_task_prompt_snapshot_is_frozen() -> None:
    """通过真实 PostgreSQL 查询验证 Profile 精确匹配、租户优先级和版本冻结。"""
    from app.ai_platform.models import PromptTemplate, PromptVersion

    engine = create_engine(_settings())
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:12]
    try:
        async with factory() as session:
            fixture = await _create_profile_selection_fixture(session, suffix)

        async with factory() as session:
            legacy_batch, legacy_task = await PointGenerationService(session).create_batch(
                organization_id=fixture["organization_id"],
                project_id=fixture["project_id"],
                analysis_id=fixture["analysis_id"],
                actor_user_id=fixture["actor_user_id"],
                idempotency_key=f"profile-legacy-{suffix}",
                expected_clarification_revision=0,
            )
            assert legacy_batch.prompt_version_id == fixture["legacy_version_id"]
            assert legacy_task.execution_snapshot["generation_profile"] == "default"
            assert legacy_task.execution_snapshot["prompt_code"] == "default"
            assert legacy_task.execution_snapshot["prompt_version_no"] == 1
            assert legacy_task.execution_snapshot["output_schema_version"] == "legacy"

        async with factory() as session:
            gen1_batch, gen1_task = await PointGenerationService(session).create_batch(
                organization_id=fixture["organization_id"],
                project_id=fixture["project_id"],
                analysis_id=fixture["analysis_id"],
                actor_user_id=fixture["actor_user_id"],
                idempotency_key=f"profile-gen1-{suffix}",
                expected_clarification_revision=0,
                generation_profile="test-point-generation-1",
            )
            frozen_snapshot = dict(gen1_task.execution_snapshot)
            assert gen1_batch.prompt_version_id == fixture["org_v2_version_id"]
            assert frozen_snapshot["generation_profile"] == "test-point-generation-1"
            assert frozen_snapshot["prompt_template_id"] == str(fixture["org_v1_template_id"])
            assert frozen_snapshot["prompt_version_id"] == str(fixture["org_v2_version_id"])
            assert frozen_snapshot["prompt_version_no"] == 2
            assert frozen_snapshot["prompt_text"] == "ORG GEN1 VERSION 2 {{ generation_profile }}"
            assert frozen_snapshot["output_schema_version"] == "1.0"
            assert frozen_snapshot["system_prompt_text"]
            assert frozen_snapshot["system_prompt_version"]
            assert frozen_snapshot["system_prompt_sha256"]

            template = await session.get(PromptTemplate, fixture["org_v1_template_id"])
            version = await session.get(PromptVersion, fixture["org_v2_version_id"])
            assert template is not None
            assert version is not None
            template.is_enabled = False
            # PromptVersion rows are protected by the database as immutable;
            # configuration evolution must append a new version instead.
            assert version.template_text == "ORG GEN1 VERSION 2 {{ generation_profile }}"
            session.add(
                PromptVersion(
                    organization_id=fixture["organization_id"],
                    prompt_template_id=fixture["org_v1_template_id"],
                    version_no=3,
                    template_text="NEW VERSION AFTER TASK CREATION",
                    variables_schema={"type": "object"},
                    output_schema={
                        "type": "object",
                        "properties": {"schema_version": {"const": "1.0"}},
                    },
                    created_by=fixture["actor_user_id"],
                )
            )
            await session.commit()

        async with factory() as session:
            persisted_task = await session.get(AITask, gen1_task.id)
            assert persisted_task is not None
            assert persisted_task.execution_snapshot == frozen_snapshot
            assert persisted_task.execution_snapshot["prompt_text"] == (
                "ORG GEN1 VERSION 2 {{ generation_profile }}"
            )
            assert persisted_task.execution_snapshot["prompt_version_no"] == 2
            assert persisted_task.execution_snapshot["output_schema_version"] == "1.0"

            with pytest.raises(HTTPException) as missing_profile:
                await PointGenerationService(session).create_batch(
                    organization_id=fixture["organization_id"],
                    project_id=fixture["project_id"],
                    analysis_id=fixture["analysis_id"],
                    actor_user_id=fixture["actor_user_id"],
                    idempotency_key=f"profile-missing-{suffix}",
                    expected_clarification_revision=0,
                    generation_profile="profile-that-does-not-exist",
                )
            assert missing_profile.value.status_code == 422
            assert missing_profile.value.detail["code"] == "TEST_POINT_PROMPT_NOT_CONFIGURED"
            await session.rollback()

        async with factory() as session:
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(PointGenerationBatch)
                    .where(PointGenerationBatch.organization_id == fixture["organization_id"])
                )
                == 2
            )
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(AITask)
                    .where(
                        AITask.organization_id == fixture["organization_id"],
                        AITask.task_type == "test_point_generation",
                    )
                )
                == 2
            )
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(OutboxEvent)
                    .join(AITask, AITask.id == OutboxEvent.task_id)
                    .where(
                        AITask.organization_id == fixture["organization_id"],
                        AITask.task_type == "test_point_generation",
                    )
                )
                == 2
            )
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(IdempotencyRecord)
                    .where(
                        IdempotencyRecord.organization_id == fixture["organization_id"],
                        IdempotencyRecord.actor_user_id == fixture["actor_user_id"],
                        IdempotencyRecord.endpoint_key == PointGenerationService.ENDPOINT_KEY,
                    )
                )
                == 2
            )
    finally:
        await engine.dispose()
