from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select, text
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
    # Tests explicitly enable the implementation; production default remains closed.
    monkeypatch.setattr(AIConfigurationService, "AUDIT_WRITES_ENABLED", True)
    monkeypatch.setattr(AIConfigurationService, "PROVIDER_WRITES_ENABLED", True)
    monkeypatch.setattr(AIConfigurationService, "MODEL_WRITES_ENABLED", True)
    monkeypatch.setattr(AIConfigurationService, "PROMPT_WRITES_ENABLED", True)


@pytest.mark.asyncio
async def test_configuration_mutations_write_whitelisted_audit_events() -> None:
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:10]
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"audit-writer-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="Audit Writer",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(name="Audit Test", slug=f"audit-test-{suffix}")
            session.add_all([user, organization])
            await session.flush()
            catalog = await session.scalar(
                select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
            )
            assert catalog is not None
            actor_id, org_id, catalog_id = user.id, organization.id, catalog.id
            await session.commit()

        secret_store = create_secret_store(settings)
        async with factory() as session:
            service = AIConfigurationService(session, secret_store)
            provider = await service.create_provider(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id="req-provider-create",
                provider_catalog_id=catalog_id,
                display_name="Audit Provider",
                base_url="https://api.example.invalid/v1",
                credentials={"api_key": "never-store-in-audit"},
            )
            provider_id = provider.id
            model = await service.create_model(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id="req-model-create",
                provider_config_id=provider_id,
                model_code="audit-model",
                display_name="Audit Model",
                parameters={"temperature": 0.2},
                capabilities={"json_mode": True},
            )
            await service.update_model(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id="req-model-update",
                model_config_id=model.id,
                display_name="Updated Audit Model",
                parameters={"temperature": 0.4},
                is_enabled=False,
            )
            # Repeating the same values is a no-op and must not create audit noise.
            await service.update_model(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id="req-model-noop",
                model_config_id=model.id,
                display_name="Updated Audit Model",
                parameters={"temperature": 0.4},
                is_enabled=False,
            )
            template, first_version = await service.create_prompt(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id="req-prompt-create",
                code=f"audit-prompt-{suffix}",
                name="Audit Prompt",
                description="Initial description",
                business_type="validation",
                template_text="PRIVATE PROMPT BODY MUST NOT APPEAR",
                variables_schema={"type": "object"},
                output_schema={"type": "object"},
                change_summary="Initial prompt",
            )
            await service.update_prompt_template(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id="req-prompt-update",
                prompt_template_id=template.id,
                name="Updated Audit Prompt",
                description="Updated description",
                is_enabled=False,
            )
            await service.create_prompt_version(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id="req-prompt-version",
                prompt_template_id=template.id,
                template_text="ANOTHER PRIVATE PROMPT BODY",
                variables_schema={"type": "object"},
                output_schema={"type": "object"},
                change_summary="Second version",
            )
            await service.update_provider(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id="req-provider-update",
                provider_config_id=provider_id,
                display_name="Renamed Audit Provider",
                status="disabled",
                credentials={"api_key": "replacement-secret"},
            )
            await service.update_provider(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id="req-provider-enable",
                provider_config_id=provider_id,
                status="active",
            )
            await service.revoke_provider_credentials(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id="req-provider-revoke",
                provider_config_id=provider_id,
                reason="Test revocation",
            )

            # Reapplying identical provider and prompt values is a no-op.
            await service.update_provider(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id="req-provider-noop",
                provider_config_id=provider_id,
                display_name="Renamed Audit Provider",
                status="active",
            )
            await service.update_prompt_template(
                organization_id=org_id,
                actor_user_id=actor_id,
                request_id="req-prompt-noop",
                prompt_template_id=template.id,
                name="Updated Audit Prompt",
                description="Updated description",
                is_enabled=False,
            )

        async with factory() as session:
            events = list(
                (
                    await session.scalars(
                        select(AIConfigurationAuditEvent)
                        .where(AIConfigurationAuditEvent.organization_id == org_id)
                        .order_by(
                            AIConfigurationAuditEvent.created_at, AIConfigurationAuditEvent.id
                        )
                    )
                ).all()
            )
            actions = [event.action for event in events]
            assert actions.count("provider.created") == 1
            assert actions.count("provider.updated") == 1
            assert actions.count("provider.credentials.replaced") == 1
            assert actions.count("provider.disabled") == 1
            assert actions.count("provider.enabled") == 1
            assert actions.count("provider.credentials.revoked") == 1
            assert actions.count("model.created") == 1
            assert actions.count("model.updated") == 1
            assert actions.count("model.disabled") == 1
            assert actions.count("prompt_template.created") == 1
            assert actions.count("prompt_template.updated") == 1
            assert actions.count("prompt_template.disabled") == 1
            assert actions.count("prompt_version.created") == 2
            assert all(event.actor_user_id == actor_id for event in events)
            assert all(event.result == "success" for event in events)
            assert all(event.request_id for event in events)
            request_ids = {event.request_id for event in events}
            assert "req-provider-noop" not in request_ids
            assert "req-prompt-noop" not in request_ids
            provider_created = next(event for event in events if event.action == "provider.created")
            assert provider_created.after_snapshot is not None
            assert provider_created.after_snapshot["base_url"] == "https://api.example.invalid"
            serialized = str(
                [
                    (event.before_snapshot, event.after_snapshot, event.changed_fields)
                    for event in events
                ]
            )
            assert "never-store-in-audit" not in serialized
            assert "replacement-secret" not in serialized
            assert "PRIVATE PROMPT BODY" not in serialized
            assert "ANOTHER PRIVATE PROMPT BODY" not in serialized
            prompt_updated = next(event for event in events if event.action == "prompt_template.updated")
            assert "description" in prompt_updated.changed_fields
            assert prompt_updated.before_snapshot is not None
            assert prompt_updated.after_snapshot is not None
            assert prompt_updated.before_snapshot["description"] == "Initial description"
            assert prompt_updated.after_snapshot["description"] == "Updated description"
            prompt_version_events = [
                event for event in events if event.resource_type == "prompt_version"
            ]
            assert all(
                "content_sha256" in (event.after_snapshot or {})
                and "template_text" not in (event.after_snapshot or {})
                for event in prompt_version_events
            )
            model_created = next(event for event in events if event.action == "model.created")
            assert {"parameters", "capabilities"}.issubset(set(model_created.changed_fields))
            assert "temperature" not in str(model_created.after_snapshot)
            assert "json_mode" not in str(model_created.after_snapshot)
            model_update = next(event for event in events if event.action == "model.updated")
            assert "parameters" in model_update.changed_fields
            assert "temperature" not in str(model_update.after_snapshot)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_audit_failure_rolls_back_configuration_mutation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:10]
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"audit-rollback-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="Audit Rollback",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(name="Audit Rollback", slug=f"audit-rollback-{suffix}")
            session.add_all([user, organization])
            await session.flush()
            catalog = await session.scalar(
                select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
            )
            assert catalog is not None
            actor_id, org_id, catalog_id = user.id, organization.id, catalog.id
            await session.commit()

        async with factory() as session:

            async def fail_commit() -> None:
                raise RuntimeError("simulated audit transaction commit failure")

            monkeypatch.setattr(session, "commit", fail_commit)
            service = AIConfigurationService(session, create_secret_store(settings))
            with pytest.raises(RuntimeError, match="simulated audit transaction"):
                await service.create_provider(
                    organization_id=org_id,
                    actor_user_id=actor_id,
                    request_id="req-rollback",
                    provider_catalog_id=catalog_id,
                    display_name="Must Roll Back",
                    base_url=None,
                    credentials={"api_key": "rollback-secret"},
                )

        async with factory() as session:
            provider_count = await session.scalar(
                select(AIProviderConfig.id).where(AIProviderConfig.organization_id == org_id)
            )
            audit_count = await session.scalar(
                select(AIConfigurationAuditEvent.id).where(
                    AIConfigurationAuditEvent.organization_id == org_id
                )
            )
            assert provider_count is None
            assert audit_count is None
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_model_audit_failure_rolls_back_model_creation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Model 创建审计失败时，Model 记录必须与审计事件一起回滚。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:10]
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"model-audit-rollback-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="Model Audit Rollback",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(
                name="Model Audit Rollback",
                slug=f"model-audit-rollback-{suffix}",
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
            provider = await AIConfigurationService(
                session, create_secret_store(settings)
            ).create_provider(
                organization_id=org_id,
                actor_user_id=actor_id,
                provider_catalog_id=catalog_id,
                display_name="Rollback Provider",
                base_url="https://rollback.example.invalid/v1",
                credentials={"api_key": "rollback-test-key"},
            )
            provider_id = provider.id

        async with factory() as session:

            async def fail_commit() -> None:
                raise RuntimeError("simulated model audit commit failure")

            monkeypatch.setattr(session, "commit", fail_commit)
            service = AIConfigurationService(session)
            with pytest.raises(RuntimeError, match="simulated model audit"):
                await service.create_model(
                    organization_id=org_id,
                    actor_user_id=actor_id,
                    request_id="req-model-audit-rollback",
                    provider_config_id=provider_id,
                    model_code="rollback-model",
                    display_name="Must Roll Back",
                    parameters={"temperature": 0.2},
                    capabilities={"json_mode": True},
                )

        async with factory() as session:
            model_id = await session.scalar(
                select(AIModelConfig.id).where(
                    AIModelConfig.organization_id == org_id,
                    AIModelConfig.provider_config_id == provider_id,
                    AIModelConfig.model_code == "rollback-model",
                )
            )
            model_event_id = await session.scalar(
                select(AIConfigurationAuditEvent.id).where(
                    AIConfigurationAuditEvent.organization_id == org_id,
                    AIConfigurationAuditEvent.action == "model.created",
                )
            )
            assert model_id is None
            assert model_event_id is None
    finally:
        await engine.dispose()

@pytest.mark.asyncio
async def test_prompt_audit_failures_roll_back_template_and_version_mutations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Prompt 创建、模板更新和版本追加的审计失败必须回滚对应配置写入。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:10]
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"prompt-rollback-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="Prompt Rollback",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(
                name="Prompt Rollback", slug=f"prompt-rollback-{suffix}"
            )
            session.add_all([user, organization])
            await session.commit()
            actor_id, org_id = user.id, organization.id

        async with factory() as session:
            async def fail_commit() -> None:
                raise RuntimeError("simulated prompt audit commit failure")

            monkeypatch.setattr(session, "commit", fail_commit)
            service = AIConfigurationService(session)
            with pytest.raises(RuntimeError, match="prompt audit"):
                await service.create_prompt(
                    organization_id=org_id,
                    actor_user_id=actor_id,
                    request_id="req-prompt-create-rollback",
                    code=f"rollback-prompt-{suffix}",
                    name="Must Roll Back",
                    description="No record should survive",
                    business_type="validation",
                    template_text="private prompt text",
                    variables_schema={},
                    output_schema={},
                    change_summary="initial",
                )

        async with factory() as session:
            template = await AIConfigurationService(session).create_prompt(
                organization_id=org_id,
                actor_user_id=actor_id,
                code=f"persisted-prompt-{suffix}",
                name="Persisted Prompt",
                description="Before",
                business_type="validation",
                template_text="immutable version one",
                variables_schema={},
                output_schema={},
                change_summary="initial",
            )
            template_id = template[0].id

        async with factory() as session:
            async def fail_update_commit() -> None:
                raise RuntimeError("simulated prompt update audit failure")

            monkeypatch.setattr(session, "commit", fail_update_commit)
            with pytest.raises(RuntimeError, match="prompt update audit"):
                await AIConfigurationService(session).update_prompt_template(
                    organization_id=org_id,
                    prompt_template_id=template_id,
                    actor_user_id=actor_id,
                    name="Must Not Persist",
                    description="After",
                )

        async with factory() as session:
            async def fail_version_commit() -> None:
                raise RuntimeError("simulated prompt version audit failure")

            monkeypatch.setattr(session, "commit", fail_version_commit)
            with pytest.raises(RuntimeError, match="prompt version audit"):
                await AIConfigurationService(session).create_prompt_version(
                    organization_id=org_id,
                    prompt_template_id=template_id,
                    actor_user_id=actor_id,
                    template_text="must roll back",
                    variables_schema={},
                    output_schema={},
                    change_summary="second",
                )

        async with factory() as session:
            persisted = await session.get(PromptTemplate, template_id)
            assert persisted is not None
            assert persisted.name == "Persisted Prompt"
            assert persisted.description == "Before"
            versions = list(
                (
                    await session.scalars(
                        select(PromptVersion).where(
                            PromptVersion.prompt_template_id == template_id
                        )
                    )
                ).all()
            )
            assert [item.version_no for item in versions] == [1]
            created_rollback = await session.scalar(
                select(PromptTemplate.id).where(
                    PromptTemplate.organization_id == org_id,
                    PromptTemplate.code == f"rollback-prompt-{suffix}",
                )
            )
            assert created_rollback is None
    finally:
        await engine.dispose()

@pytest.mark.asyncio
async def test_prompt_versions_are_immutable_in_postgresql() -> None:
    """PostgreSQL append-only trigger 必须拒绝 Prompt Version 的 UPDATE 和 DELETE。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:10]
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"prompt-immutable-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="Prompt Immutable",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(
                name="Prompt Immutable", slug=f"prompt-immutable-{suffix}"
            )
            session.add_all([user, organization])
            await session.flush()
            template = PromptTemplate(
                organization_id=organization.id,
                code=f"immutable-{suffix}",
                name="Immutable Prompt",
                business_type="validation",
            )
            session.add(template)
            await session.flush()
            version = PromptVersion(
                organization_id=organization.id,
                prompt_template_id=template.id,
                version_no=1,
                template_text="original immutable prompt",
                variables_schema={},
                output_schema={},
                created_by=user.id,
            )
            session.add(version)
            await session.commit()
            version_id = version.id
            organization_id = organization.id

        async with factory() as session:
            with pytest.raises(DBAPIError):
                await session.execute(
                    text("UPDATE prompt_versions SET template_text = :body WHERE id = :id"),
                    {"body": "tampered prompt", "id": version_id},
                )
                await session.commit()
            await session.rollback()

        async with factory() as session:
            with pytest.raises(DBAPIError):
                await session.execute(
                    text("DELETE FROM prompt_versions WHERE id = :id"),
                    {"id": version_id},
                )
                await session.commit()
            await session.rollback()

        async with factory() as session:
            version = await session.get(PromptVersion, version_id)
            assert version is not None
            assert version.template_text == "original immutable prompt"
            assert version.organization_id == organization_id
    finally:
        await engine.dispose()

