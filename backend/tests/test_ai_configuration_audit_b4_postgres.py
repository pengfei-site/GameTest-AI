from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.ai_platform.config_service import AIConfigurationService
from app.ai_platform.models import (
    AIConfigurationAuditEvent,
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
    """PostgreSQL PromptVersion trigger rejects raw UPDATE/DELETE while normal append remains valid."""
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
