from datetime import UTC, datetime
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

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
from app.identity.models import User
from app.identity.service import OrganizationService, hash_password
from app.infrastructure.db.session import create_engine, create_session_factory
from app.main import create_app
from db_config import get_test_database_url


def _settings(
    *,
    audit: bool = True,
    provider: bool = True,
    model: bool = True,
    prompt: bool = True,
) -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
        ai_secret_encryption_key="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        ai_secret_encryption_key_version="test-v1",
        ai_configuration_audit_writes_enabled=audit,
        ai_configuration_provider_writes_enabled=provider,
        ai_configuration_model_writes_enabled=model,
        ai_configuration_prompt_writes_enabled=prompt,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("disabled_gate", ["audit", "provider", "model", "prompt"])
async def test_configuration_gate_matrix_is_enforced_at_api_boundary(
    disabled_gate: str,
) -> None:
    """API 写入和 capability 必须遵循全局 Gate 与三个独立资源 Gate。"""
    open_settings = _settings()
    settings = _settings(
        audit=disabled_gate != "audit",
        provider=disabled_gate != "provider",
        model=disabled_gate != "model",
        prompt=disabled_gate != "prompt",
    )
    engine = create_engine(open_settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:12]
    user = User(
        email_normalized=f"ja03-gate-{suffix}@example.com",
        password_hash=hash_password("Correct-Horse-Battery-12!"),
        display_name="JA03 Gate Matrix",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    try:
        async with factory() as session:
            session.add(user)
            await session.commit()
            organization = await OrganizationService(session).create_for_user(
                user.id, "JA03 Gate Matrix", f"ja03-gate-{suffix}"
            )
            organization_id = organization.id
            catalog = await session.scalar(
                select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
            )
            assert catalog is not None
            catalog_id = catalog.id
            await session.commit()

        # Seed valid dependencies while all gates are enabled. No provider is contacted.
        async with factory() as session:
            service = AIConfigurationService(
                session,
                create_secret_store(open_settings),
                audit_writes_enabled=True,
                provider_writes_enabled=True,
                model_writes_enabled=True,
                prompt_writes_enabled=True,
            )
            provider = await service.create_provider(
                organization_id=organization_id,
                actor_user_id=user.id,
                request_id=f"ja03-seed-provider-{suffix}",
                provider_catalog_id=catalog_id,
                display_name=f"Seed Provider {suffix}",
                base_url="https://api.example.invalid/v1",
                credentials={"api_key": "test-only-never-used"},
            )
            provider_id = provider.id
            model = await service.create_model(
                organization_id=organization_id,
                actor_user_id=user.id,
                request_id=f"ja03-seed-model-{suffix}",
                provider_config_id=provider_id,
                model_code=f"ja03-seed-model-{suffix}",
                display_name="Seed Model",
                parameters={},
                capabilities={},
            )
            model_id = model.id
            template, _ = await service.create_prompt(
                organization_id=organization_id,
                actor_user_id=user.id,
                request_id=f"ja03-seed-prompt-{suffix}",
                code=f"ja03-seed-prompt-{suffix}",
                name="Seed Prompt",
                description=None,
                business_type="validation",
                template_text="Seed prompt body",
                variables_schema={},
                output_schema={},
                change_summary="Seed",
            )
            template_id = template.id

        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                login = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": user.email_normalized,
                        "password": "Correct-Horse-Battery-12!",
                    },
                )
                assert login.status_code == 200
                headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
                org = str(organization_id)

                capability = await client.get(
                    f"/api/v1/organizations/{org}/ai/configuration-capabilities",
                    headers=headers,
                )
                assert capability.status_code == 200
                capabilities = capability.json()["data"]
                assert capabilities["provider"] is (
                    disabled_gate not in {"audit", "provider"}
                )
                assert capabilities["model"] is (disabled_gate not in {"audit", "model"})
                assert capabilities["prompt"] is (disabled_gate not in {"audit", "prompt"})

                provider_response = await client.post(
                    f"/api/v1/organizations/{org}/ai/providers",
                    headers=headers,
                    json={
                        "provider_catalog_id": str(catalog_id),
                        "display_name": f"Gate Provider {suffix}",
                        "base_url": "https://gate.example.invalid/v1",
                        "credentials": {"api_key": "test-only-never-used"},
                    },
                )
                model_response = await client.post(
                    f"/api/v1/organizations/{org}/ai/models",
                    headers=headers,
                    json={
                        "provider_config_id": str(provider_id),
                        "model_code": f"ja03-gate-model-{suffix}",
                        "display_name": "Gate Model",
                    },
                )
                prompt_response = await client.post(
                    f"/api/v1/organizations/{org}/prompts",
                    headers=headers,
                    json={
                        "code": f"ja03-gate-prompt-{suffix}",
                        "name": "Gate Prompt",
                        "business_type": "validation",
                        "template_text": "Gate prompt body",
                    },
                )

                expected = {
                    "provider": provider_response,
                    "model": model_response,
                    "prompt": prompt_response,
                }
                for resource, response in expected.items():
                    blocked = disabled_gate == "audit" or disabled_gate == resource
                    assert response.status_code == (503 if blocked else 201), (
                        disabled_gate,
                        resource,
                        response.status_code,
                    )
                    if blocked:
                        assert response.json()["detail"]["code"] in {
                            "AI_CONFIGURATION_AUDIT_UNAVAILABLE",
                            "AI_CONFIGURATION_WRITES_DISABLED",
                        }

                if disabled_gate == "provider":
                    provider_update = await client.patch(
                        f"/api/v1/organizations/{org}/ai/providers/{provider_id}",
                        headers=headers,
                        json={"display_name": "Must Not Update Provider"},
                    )
                    credential_revoke = await client.post(
                        (
                            f"/api/v1/organizations/{org}/ai/providers/{provider_id}"
                            "/credentials/revoke"
                        ),
                        headers=headers,
                        json={"reason": "Gate negative test"},
                    )
                    assert provider_update.status_code == 503
                    assert credential_revoke.status_code == 503

                if disabled_gate == "model":
                    model_update = await client.patch(
                        f"/api/v1/organizations/{org}/ai/models/{model_id}",
                        headers=headers,
                        json={"display_name": "Must Not Update Model"},
                    )
                    assert model_update.status_code == 503

                if disabled_gate == "prompt":
                    template_update = await client.patch(
                        f"/api/v1/organizations/{org}/prompts/{template_id}",
                        headers=headers,
                        json={"name": "Must Stay Seed Prompt"},
                    )
                    version_append = await client.post(
                        f"/api/v1/organizations/{org}/prompts/{template_id}/versions",
                        headers=headers,
                        json={"template_text": "Must Not Append"},
                    )
                    assert template_update.status_code == 503
                    assert version_append.status_code == 503

        async with factory() as session:
            provider_created = await session.scalar(
                select(AIProviderConfig.id).where(
                    AIProviderConfig.organization_id == organization_id,
                    AIProviderConfig.display_name == f"Gate Provider {suffix}",
                )
            )
            model_created = await session.scalar(
                select(AIModelConfig.id).where(
                    AIModelConfig.organization_id == organization_id,
                    AIModelConfig.model_code == f"ja03-gate-model-{suffix}",
                )
            )
            prompt_created = await session.scalar(
                select(PromptTemplate.id).where(
                    PromptTemplate.organization_id == organization_id,
                    PromptTemplate.code == f"ja03-gate-prompt-{suffix}",
                )
            )
            assert (provider_created is not None) is (
                disabled_gate not in {"audit", "provider"}
            )
            assert (model_created is not None) is (disabled_gate not in {"audit", "model"})
            assert (prompt_created is not None) is (disabled_gate not in {"audit", "prompt"})

            if disabled_gate == "provider":
                seeded_provider = await session.get(AIProviderConfig, provider_id)
                assert seeded_provider is not None
                assert seeded_provider.display_name == f"Seed Provider {suffix}"
                assert seeded_provider.status == "active"
                assert seeded_provider.credential_revoked_at is None
            if disabled_gate == "model":
                seeded_model = await session.get(AIModelConfig, model_id)
                assert seeded_model is not None
                assert seeded_model.display_name == "Seed Model"
            if disabled_gate == "prompt":
                seeded_template = await session.get(PromptTemplate, template_id)
                assert seeded_template is not None
                assert seeded_template.name == "Seed Prompt"
                version_count = await session.scalar(
                    select(func.count(PromptVersion.id)).where(
                        PromptVersion.prompt_template_id == template_id
                    )
                )
                assert version_count == 1

            audit_count = await session.scalar(
                select(func.count(AIConfigurationAuditEvent.id)).where(
                    AIConfigurationAuditEvent.organization_id == organization_id
                )
            )
            expected_audit_count = (
                4
                + int(disabled_gate not in {"audit", "provider"})
                + int(disabled_gate not in {"audit", "model"})
                + 2 * int(disabled_gate not in {"audit", "prompt"})
            )
            assert audit_count == expected_audit_count
    finally:
        await engine.dispose()
