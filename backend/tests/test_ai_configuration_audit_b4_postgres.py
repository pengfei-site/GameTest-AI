from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.ai_platform.config_service import AIConfigurationService
from app.ai_platform.models import (
    AIConfigurationAuditEvent,
    AIModelConfig,
    AIProviderCatalog,
    AIProviderConfig,
    PromptTemplate,
    PromptVersion,
)
from app.ai_platform.secrets import create_secret_store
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
        ai_secret_encryption_key="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        ai_secret_encryption_key_version="test-v1",
    )


@pytest.fixture(autouse=True)
def _enable_audited_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(AIConfigurationService, "AUDIT_WRITES_ENABLED", True)
    monkeypatch.setattr(AIConfigurationService, "PROVIDER_WRITES_ENABLED", True)
    monkeypatch.setattr(AIConfigurationService, "MODEL_WRITES_ENABLED", True)
    monkeypatch.setattr(AIConfigurationService, "PROMPT_WRITES_ENABLED", True)


@pytest.mark.asyncio
async def test_postgres_rejecting_audit_insert_rolls_back_provider_mutation() -> None:
    """A real PostgreSQL trigger rejection must roll back the config row as well."""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:12]
    # Unique trigger objects keep this integration test isolated under parallel pytest runs.
    function_name = f"b4_reject_audit_{suffix}"
    trigger_name = f"b4_reject_audit_{suffix}"
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"b4-audit-failure-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="B4 Audit Failure",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(name="B4 Audit Failure", slug=f"b4-audit-failure-{suffix}")
            session.add_all([user, organization])
            await session.flush()
            catalog = await session.scalar(
                select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
            )
            assert catalog is not None
            actor_id, org_id, catalog_id = user.id, organization.id, catalog.id
            await session.commit()

        async with engine.begin() as connection:
            await connection.exec_driver_sql(
                f"""
                CREATE FUNCTION {function_name}() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    RAISE EXCEPTION 'B4 forced audit INSERT rejection'
                        USING ERRCODE = '23514';
                END;
                $$
                """
            )
            await connection.exec_driver_sql(
                f"""
                CREATE TRIGGER {trigger_name}
                BEFORE INSERT ON ai_configuration_audit_events
                FOR EACH ROW EXECUTE FUNCTION {function_name}()
                """
            )

        async with factory() as session:
            service = AIConfigurationService(session, create_secret_store(settings))
            with pytest.raises(HTTPException) as error:
                await service.create_provider(
                    organization_id=org_id,
                    actor_user_id=actor_id,
                    request_id="b4-real-audit-insert-rejection",
                    provider_catalog_id=catalog_id,
                    display_name="Must Not Persist",
                    base_url=None,
                    credentials={"api_key": "b4-rollback-secret"},
                )
            assert error.value.status_code == 409

        async with factory() as session:
            provider_id = await session.scalar(
                select(AIProviderConfig.id)
                .where(
                    AIProviderConfig.organization_id == org_id,
                    AIProviderConfig.display_name == "Must Not Persist",
                )
                .limit(1)
            )
            audit_id = await session.scalar(
                select(AIConfigurationAuditEvent.id)
                .where(
                    AIConfigurationAuditEvent.organization_id == org_id,
                    AIConfigurationAuditEvent.request_id == "b4-real-audit-insert-rejection",
                )
                .limit(1)
            )
            assert provider_id is None
            assert audit_id is None
    finally:
        async with engine.begin() as connection:
            await connection.exec_driver_sql(
                f"DROP TRIGGER IF EXISTS {trigger_name} ON ai_configuration_audit_events"
            )
            await connection.exec_driver_sql(f"DROP FUNCTION IF EXISTS {function_name}()")
        await engine.dispose()


@pytest.mark.asyncio
async def test_postgres_audit_query_indexes_exist_in_live_catalog() -> None:
    """Verify the three pagination/filter indexes exist in PostgreSQL itself."""
    settings = _settings()
    engine = create_engine(settings)
    expected = {
        "ix_ai_configuration_audit_events_org_created",
        "ix_ai_configuration_audit_events_org_resource_created",
        "ix_ai_configuration_audit_events_org_actor_created",
    }
    try:
        async with engine.connect() as connection:
            result = await connection.exec_driver_sql(
                """
                SELECT indexname
                FROM pg_indexes
                WHERE schemaname = current_schema()
                  AND tablename = 'ai_configuration_audit_events'
                """
            )
            actual = {row[0] for row in result.fetchall()}
        assert expected <= actual
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_postgres_prompt_versions_reject_update_delete_and_allow_append() -> None:
    """Verify PostgreSQL rejects PromptVersion mutation but allows normal append."""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:12]
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"b4-prompt-immutable-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="B4 Prompt Immutable",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(
                name="B4 Prompt Immutable", slug=f"b4-prompt-immutable-{suffix}"
            )
            session.add_all([user, organization])
            await session.flush()
            template = PromptTemplate(
                organization_id=organization.id,
                code=f"b4-prompt-{suffix}",
                name="Immutable Prompt",
                business_type="requirement_analysis",
            )
            session.add(template)
            await session.flush()
            version = PromptVersion(
                organization_id=organization.id,
                prompt_template_id=template.id,
                version_no=1,
                template_text="Original immutable prompt",
                variables_schema={"type": "object"},
                output_schema={"type": "object"},
                created_by=user.id,
            )
            session.add(version)
            await session.commit()
            organization_id = organization.id
            user_id = user.id
            template_id = template.id
            version_id = version.id

        with pytest.raises(DBAPIError) as update_error:
            async with engine.begin() as connection:
                await connection.execute(
                    text(
                        "UPDATE prompt_versions SET template_text = :content "
                        "WHERE id = CAST(:version_id AS uuid)"
                    ),
                    {"content": "Tampered prompt", "version_id": str(version_id)},
                )
        assert getattr(update_error.value.orig, "sqlstate", None) == "55000"

        with pytest.raises(DBAPIError) as delete_error:
            async with engine.begin() as connection:
                await connection.execute(
                    text("DELETE FROM prompt_versions WHERE id = CAST(:version_id AS uuid)"),
                    {"version_id": str(version_id)},
                )
        assert getattr(delete_error.value.orig, "sqlstate", None) == "55000"

        async with factory() as session:
            original = await session.get(PromptVersion, version_id)
            assert original is not None
            assert original.version_no == 1
            assert original.template_text == "Original immutable prompt"

            appended = await AIConfigurationService(
                session, create_secret_store(settings)
            ).create_prompt_version(
                organization_id=organization_id,
                prompt_template_id=template_id,
                actor_user_id=user_id,
                template_text="Appended prompt version",
                variables_schema={"type": "object"},
                output_schema={"type": "object"},
                change_summary="Normal append after immutable checks",
            )
            assert appended.version_no == 2

        async with factory() as session:
            versions = list(
                (
                    await session.scalars(
                        select(PromptVersion)
                        .where(PromptVersion.prompt_template_id == template_id)
                        .order_by(PromptVersion.version_no)
                    )
                ).all()
            )
            assert [(item.version_no, item.template_text) for item in versions] == [
                (1, "Original immutable prompt"),
                (2, "Appended prompt version"),
            ]
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_postgres_audit_insert_rejection_rolls_back_model_and_prompt_mutations() -> None:
    """PostgreSQL 原生 Trigger 拒绝审计 INSERT 时，Model/Prompt 变更全部回滚。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:12]
    function_name = f"ja03_reject_audit_{suffix}"
    trigger_name = f"ja03_reject_audit_{suffix}"
    trigger_created = False
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"ja03-audit-failure-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="JA03 Audit Failure",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(
                name="JA03 Audit Failure", slug=f"ja03-audit-failure-{suffix}"
            )
            session.add_all([user, organization])
            await session.flush()
            catalog = await session.scalar(
                select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
            )
            assert catalog is not None
            actor_id, org_id, catalog_id = user.id, organization.id, catalog.id
            await session.commit()

        async with factory() as session:
            service = AIConfigurationService(session, create_secret_store(settings))
            provider = await service.create_provider(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id=f"ja03-seed-provider-{suffix}",
                provider_catalog_id=catalog_id,
                display_name="JA03 Rollback Provider",
                base_url="https://ja03.example.invalid/v1",
                credentials={"api_key": "test-only-never-used"},
            )
            provider_id = provider.id
            template, _ = await service.create_prompt(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id=f"ja03-seed-prompt-{suffix}",
                code=f"ja03-rollback-prompt-{suffix}",
                name="JA03 Original Prompt",
                description="Before",
                business_type="validation",
                template_text="Original immutable version",
                variables_schema={},
                output_schema={},
                change_summary="Initial",
            )
            template_id = template.id

        async with factory() as session:
            baseline_audit_count = await session.scalar(
                select(func.count(AIConfigurationAuditEvent.id)).where(
                    AIConfigurationAuditEvent.organization_id == org_id
                )
            )

        async with engine.begin() as connection:
            await connection.exec_driver_sql(
                f"""
                CREATE FUNCTION {function_name}() RETURNS trigger
                LANGUAGE plpgsql AS $$
                BEGIN
                    RAISE EXCEPTION 'JA03 forced audit INSERT rejection'
                        USING ERRCODE = '23514';
                END;
                $$
                """
            )
            await connection.exec_driver_sql(
                f"""
                CREATE TRIGGER {trigger_name}
                BEFORE INSERT ON ai_configuration_audit_events
                FOR EACH ROW EXECUTE FUNCTION {function_name}()
                """
            )
        trigger_created = True

        async with factory() as session:
            service = AIConfigurationService(session, create_secret_store(settings))
            with pytest.raises(HTTPException) as model_error:
                await service.create_model(
                    organization_id=org_id,
                    actor_user_id=actor_id,
                    request_id=f"ja03-model-create-{suffix}",
                    provider_config_id=provider_id,
                    model_code=f"ja03-model-{suffix}",
                    display_name="Must Roll Back Model",
                    parameters={"temperature": 0.2},
                    capabilities={"json_mode": True},
                )
            assert model_error.value.status_code == 409

        async with factory() as session:
            service = AIConfigurationService(session, create_secret_store(settings))
            with pytest.raises(HTTPException) as prompt_create_error:
                await service.create_prompt(
                    organization_id=org_id,
                    actor_user_id=actor_id,
                    request_id=f"ja03-prompt-create-{suffix}",
                    code=f"ja03-created-prompt-{suffix}",
                    name="Must Roll Back Prompt",
                    description=None,
                    business_type="validation",
                    template_text="Must not persist",
                    variables_schema={},
                    output_schema={},
                    change_summary="Rejected create",
                )
            assert prompt_create_error.value.status_code == 409

        async with factory() as session:
            service = AIConfigurationService(session, create_secret_store(settings))
            with pytest.raises(DBAPIError):
                await service.update_prompt_template(
                    organization_id=org_id,
                    prompt_template_id=template_id,
                    actor_user_id=actor_id,
                    request_id=f"ja03-prompt-update-{suffix}",
                    name="Must Not Replace Original",
                    description="After",
                )

        async with factory() as session:
            service = AIConfigurationService(session, create_secret_store(settings))
            with pytest.raises(HTTPException) as version_error:
                await service.create_prompt_version(
                    organization_id=org_id,
                    prompt_template_id=template_id,
                    actor_user_id=actor_id,
                    request_id=f"ja03-prompt-version-{suffix}",
                    template_text="Must not append",
                    variables_schema={},
                    output_schema={},
                    change_summary="Rejected append",
                )
            assert version_error.value.status_code == 409

        async with factory() as session:
            model = await session.scalar(
                select(AIModelConfig).where(
                    AIModelConfig.organization_id == org_id,
                    AIModelConfig.model_code == f"ja03-model-{suffix}",
                )
            )
            created_template = await session.scalar(
                select(PromptTemplate).where(
                    PromptTemplate.organization_id == org_id,
                    PromptTemplate.code == f"ja03-created-prompt-{suffix}",
                )
            )
            persisted_template = await session.get(PromptTemplate, template_id)
            versions = list(
                (
                    await session.scalars(
                        select(PromptVersion)
                        .where(PromptVersion.prompt_template_id == template_id)
                        .order_by(PromptVersion.version_no)
                    )
                ).all()
            )
            audit_count = await session.scalar(
                select(func.count(AIConfigurationAuditEvent.id)).where(
                    AIConfigurationAuditEvent.organization_id == org_id
                )
            )
            assert model is None
            assert created_template is None
            assert persisted_template is not None
            assert persisted_template.name == "JA03 Original Prompt"
            assert persisted_template.description == "Before"
            assert [(item.version_no, item.template_text) for item in versions] == [
                (1, "Original immutable version")
            ]
            assert audit_count == baseline_audit_count

        async with engine.begin() as connection:
            await connection.exec_driver_sql(
                f"DROP TRIGGER {trigger_name} ON ai_configuration_audit_events"
            )
            await connection.exec_driver_sql(f"DROP FUNCTION {function_name}()")
        trigger_created = False

        # Once the rejecting trigger is removed, the same mutations must commit normally.
        async with factory() as session:
            service = AIConfigurationService(session, create_secret_store(settings))
            model = await service.create_model(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id=f"ja03-model-create-recovered-{suffix}",
                provider_config_id=provider_id,
                model_code=f"ja03-model-{suffix}",
                display_name="Recovered Model",
                parameters={},
                capabilities={},
            )
            assert model.id is not None

        async with factory() as session:
            service = AIConfigurationService(session, create_secret_store(settings))
            created_template, _ = await service.create_prompt(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id=f"ja03-prompt-create-recovered-{suffix}",
                code=f"ja03-created-prompt-{suffix}",
                name="Recovered Prompt",
                description=None,
                business_type="validation",
                template_text="Recovered prompt",
                variables_schema={},
                output_schema={},
                change_summary="Recovered create",
            )
            await service.update_prompt_template(
                organization_id=org_id,
                prompt_template_id=template_id,
                actor_user_id=actor_id,
                request_id=f"ja03-prompt-update-recovered-{suffix}",
                name="Recovered Prompt Update",
                description="After",
            )
            appended = await service.create_prompt_version(
                organization_id=org_id,
                prompt_template_id=template_id,
                actor_user_id=actor_id,
                request_id=f"ja03-prompt-version-recovered-{suffix}",
                template_text="Recovered appended version",
                variables_schema={},
                output_schema={},
                change_summary="Recovered append",
            )
            assert created_template.id is not None
            assert appended.version_no == 2

        async with factory() as session:
            recovered_model = await session.scalar(
                select(AIModelConfig).where(
                    AIModelConfig.organization_id == org_id,
                    AIModelConfig.model_code == f"ja03-model-{suffix}",
                )
            )
            recovered_template = await session.scalar(
                select(PromptTemplate).where(
                    PromptTemplate.organization_id == org_id,
                    PromptTemplate.code == f"ja03-created-prompt-{suffix}",
                )
            )
            persisted_template = await session.get(PromptTemplate, template_id)
            versions = list(
                (
                    await session.scalars(
                        select(PromptVersion)
                        .where(PromptVersion.prompt_template_id == template_id)
                        .order_by(PromptVersion.version_no)
                    )
                ).all()
            )
            actions = set(
                (
                    await session.scalars(
                        select(AIConfigurationAuditEvent.action).where(
                            AIConfigurationAuditEvent.organization_id == org_id
                        )
                    )
                ).all()
            )
            assert recovered_model is not None
            assert recovered_template is not None
            assert persisted_template is not None
            assert persisted_template.name == "Recovered Prompt Update"
            assert persisted_template.description == "After"
            assert [(item.version_no, item.template_text) for item in versions] == [
                (1, "Original immutable version"),
                (2, "Recovered appended version"),
            ]
            assert {
                "model.created",
                "prompt_template.created",
                "prompt_template.updated",
                "prompt_version.created",
            }.issubset(actions)
    finally:
        if trigger_created:
            async with engine.begin() as connection:
                await connection.exec_driver_sql(
                    f"DROP TRIGGER IF EXISTS {trigger_name} ON ai_configuration_audit_events"
                )
                await connection.exec_driver_sql(f"DROP FUNCTION IF EXISTS {function_name}()")
        await engine.dispose()
