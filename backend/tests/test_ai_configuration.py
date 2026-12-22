import asyncio
import base64
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy import select

from app.ai_platform.config_service import AIConfigurationService, provider_secret_aad
from app.ai_platform.models import (
    AIConfigurationAuditEvent,
    AIModelConfig,
    AIProviderCatalog,
    AIProviderConfig,
    PromptTemplate,
    PromptVersion,
)
from app.ai_platform.provider_adapters import (
    AIModelExecutionService,
    ProviderAdapterRegistry,
    ProviderCompletion,
    ProviderExecutionError,
)
from app.ai_platform.rotation import rotate_provider_credentials
from app.ai_platform.secrets import (
    AESGCMSecretStore,
    SecretDecryptionError,
    create_secret_store,
)
from app.api.ai_configuration import (
    PromptCreateRequest,
    ProviderCreateRequest,
    ProviderUpdateRequest,
)
from app.core.config import Settings
from app.identity.models import Membership, Organization, Permission, Role, RolePermission, User
from app.identity.service import OrganizationService, hash_password
from app.infrastructure.db.session import create_engine, create_session_factory
from app.main import create_app
from db_config import get_test_database_url


def _settings(
    *,
    audit_writes_enabled: bool = True,
    provider_writes_enabled: bool = True,
    model_writes_enabled: bool = True,
    prompt_writes_enabled: bool = True,
) -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
        ai_secret_encryption_key="MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        ai_secret_encryption_key_version="test-v1",
        ai_configuration_audit_writes_enabled=audit_writes_enabled,
        ai_configuration_provider_writes_enabled=provider_writes_enabled,
        ai_configuration_model_writes_enabled=model_writes_enabled,
        ai_configuration_prompt_writes_enabled=prompt_writes_enabled,
    )


@pytest.fixture(autouse=True)
def _enable_legacy_configuration_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    """既有集成测试显式启用旧配置写路径；生产默认 Gate 仍保持关闭。"""
    monkeypatch.setattr(AIConfigurationService, "AUDIT_WRITES_ENABLED", True)
    monkeypatch.setattr(AIConfigurationService, "PROVIDER_WRITES_ENABLED", True)
    monkeypatch.setattr(AIConfigurationService, "MODEL_WRITES_ENABLED", True)
    monkeypatch.setattr(AIConfigurationService, "PROMPT_WRITES_ENABLED", True)


def test_ai_configuration_write_gates_are_independent_and_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证全局总闸和 Provider、Model、Prompt 资源 Gate 独立生效且默认关闭。"""
    monkeypatch.setattr(AIConfigurationService, "AUDIT_WRITES_ENABLED", False)
    monkeypatch.setattr(AIConfigurationService, "PROVIDER_WRITES_ENABLED", False)
    monkeypatch.setattr(AIConfigurationService, "MODEL_WRITES_ENABLED", False)
    monkeypatch.setattr(AIConfigurationService, "PROMPT_WRITES_ENABLED", False)
    defaults = AIConfigurationService(None)
    assert defaults.audit_writes_enabled is False
    assert defaults.provider_writes_enabled is False
    assert defaults.model_writes_enabled is False
    assert defaults.prompt_writes_enabled is False

    all_closed = AIConfigurationService(
        None,
        audit_writes_enabled=False,
        provider_writes_enabled=True,
        model_writes_enabled=True,
        prompt_writes_enabled=True,
    )
    for resource in ("provider", "model", "prompt"):
        with pytest.raises(HTTPException) as blocked:
            all_closed._ensure_write_enabled(resource)
        assert blocked.value.status_code == 503
        assert blocked.value.detail["code"] == "AI_CONFIGURATION_AUDIT_UNAVAILABLE"

    provider_only = AIConfigurationService(
        None,
        audit_writes_enabled=True,
        provider_writes_enabled=True,
        model_writes_enabled=False,
        prompt_writes_enabled=False,
    )
    provider_only._ensure_write_enabled("provider")
    for resource in ("model", "prompt"):
        with pytest.raises(HTTPException) as blocked:
            provider_only._ensure_write_enabled(resource)
        assert blocked.value.status_code == 503
        assert blocked.value.detail["code"] == "AI_CONFIGURATION_WRITES_DISABLED"


@pytest.mark.parametrize(
    "business_type",
    ["requirement_analysis", "test_point_generation", "test_case_generation", "validation"],
)
def test_prompt_create_request_accepts_supported_business_types(business_type: str) -> None:
    """Prompt 创建请求只接受当前支持的业务类型。"""
    payload = PromptCreateRequest(
        code="prompt.test",
        name="Prompt Test",
        business_type=business_type,
        template_text="Prompt body",
    )
    assert payload.business_type == business_type


def test_prompt_create_request_rejects_unknown_business_type() -> None:
    """拒绝未知 Prompt 业务类型，避免写入无法被任务正确选择的模板。"""
    with pytest.raises(ValidationError):
        PromptCreateRequest(
            code="prompt.test",
            name="Prompt Test",
            business_type="unknown",
            template_text="Prompt body",
        )


def test_provider_endpoint_url_rejects_non_http_and_embedded_credentials() -> None:
    """验证 Provider endpoint 仅允许安全的 HTTP(S) 地址，并拒绝 URL 内嵌账号或密码。"""
    with pytest.raises(ValidationError):
        ProviderCreateRequest(
            provider_catalog_id=uuid4(),
            display_name="Invalid Provider",
            base_url="file:///etc/passwd",
            credentials={"api_key": "secret"},
        )
    with pytest.raises(ValidationError):
        ProviderCreateRequest(
            provider_catalog_id=uuid4(),
            display_name="Invalid Provider",
            base_url="https://user:password@example.com/v1",
            credentials={"api_key": "secret"},
        )
    for unsafe_url in (
        "https://api.example.com/v1?api_key=secret",
        "https://api.example.com/v1#access-token",
    ):
        with pytest.raises(ValidationError):
            ProviderCreateRequest(
                provider_catalog_id=uuid4(),
                display_name="Invalid Provider",
                base_url=unsafe_url,
                credentials={"api_key": "secret"},
            )


@pytest.mark.parametrize(
    "credentials",
    [{}, {"api_key": ""}, {"api_key": "   "}, {"api_key": None}, {"api_key": 123}],
)
def test_provider_requests_reject_missing_or_empty_api_keys(
    credentials: dict[str, object],
) -> None:
    """拒绝缺失、空白或非字符串的 Provider API Key，避免无效凭据入库。"""
    with pytest.raises(ValidationError):
        ProviderCreateRequest(
            provider_catalog_id=uuid4(),
            display_name="Invalid Credentials",
            credentials=credentials,
        )
    with pytest.raises(ValidationError):
        ProviderUpdateRequest(credentials=credentials)


def test_provider_update_allows_omitting_credentials() -> None:
    """更新非凭据字段时允许不提交 credentials。"""
    assert ProviderUpdateRequest(status="disabled").credentials is None


def test_ai_configuration_routes_are_registered() -> None:
    """验证 Provider、Model 和 Prompt Template 配置 API 路由均已注册。"""
    app = create_app(_settings())
    paths = set(app.openapi()["paths"])
    assert "/api/v1/ai/providers/catalog" in paths
    assert "/api/v1/organizations/{org_id}/ai/providers" in paths
    assert "/api/v1/organizations/{org_id}/ai/configuration-capabilities" in paths
    assert (
        "/api/v1/organizations/{org_id}/ai/providers/{provider_config_id}/credentials/revoke"
        in paths
    )
    assert "/api/v1/organizations/{org_id}/ai/models" in paths
    assert "/api/v1/organizations/{org_id}/prompts" in paths
    assert "/api/v1/organizations/{org_id}/prompts/{prompt_template_id}" in paths
    assert "/api/v1/organizations/{org_id}/prompts/{prompt_template_id}/versions" in paths
    assert "/api/v1/organizations/{org_id}/prompts/{prompt_template_id}/versions/metadata" in paths
    assert (
        "/api/v1/organizations/{org_id}/prompts/{prompt_template_id}/versions/{version_id}" in paths
    )


@pytest.mark.asyncio
async def test_provider_model_and_prompt_configuration_service() -> None:
    """验证 Provider、Model、Prompt Template 的创建、更新、版本管理及启停业务规则。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:12]
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"ai-config-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="AI Configuration Test",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(name="AI Configuration Test", slug=f"ai-config-{suffix}")
            other_organization = Organization(
                name="Other AI Configuration Test", slug=f"ai-config-other-{suffix}"
            )
            session.add_all([user, organization, other_organization])
            await session.flush()
            catalog = (
                await session.execute(
                    select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
                )
            ).scalar_one()
            organization_id = organization.id
            other_organization_id = other_organization.id
            user_id, catalog_id = user.id, catalog.id
            await session.commit()

        secret_store = create_secret_store(settings)
        async with factory() as session:
            service = AIConfigurationService(session, secret_store)
            provider = await service.create_provider(
                organization_id=organization_id,
                actor_user_id=user_id,
                provider_catalog_id=catalog_id,
                display_name="Integration Provider",
                base_url="https://api.example.invalid/v1",
                credentials={"api_key": "do-not-return-this-secret"},
            )
            provider_id = provider.id
            assert provider.credential_secret_ref != "do-not-return-this-secret"
            assert (
                secret_store.decrypt(
                    provider.credential_secret_ref,
                    associated_data=provider_secret_aad(organization_id, provider_id),
                )
                == '{"api_key":"do-not-return-this-secret"}'
            )
            with pytest.raises(SecretDecryptionError):
                secret_store.decrypt(
                    provider.credential_secret_ref,
                    associated_data=provider_secret_aad(other_organization_id, provider_id),
                )

            old_key = base64.b64decode(settings.ai_secret_encryption_key.get_secret_value())
            rotation_store = AESGCMSecretStore(
                keys={
                    AESGCMSecretStore.key_version(provider.credential_secret_ref): old_key,
                    "test-v2": bytes(range(1, 33)),
                },
                active_key_version="test-v2",
            )
            rotated_count = await rotate_provider_credentials(
                factory,
                rotation_store,
                batch_size=1,
                organization_id=organization_id,
            )
            assert rotated_count >= 1
            secret_store = rotation_store
            service.secret_store = rotation_store
            async with factory() as rotated_session:
                rotated_provider = await rotated_session.get(AIProviderConfig, provider_id)
                assert rotated_provider is not None
                assert (
                    rotation_store.key_version(rotated_provider.credential_secret_ref) == "test-v2"
                )
                assert (
                    rotation_store.decrypt(
                        rotated_provider.credential_secret_ref,
                        associated_data=provider_secret_aad(organization_id, provider_id),
                    )
                    == '{"api_key":"do-not-return-this-secret"}'
                )

            with pytest.raises(HTTPException) as cross_tenant_model:
                await service.create_model(
                    organization_id=other_organization_id,
                    actor_user_id=user_id,
                    provider_config_id=provider_id,
                    model_code="cross-tenant-model",
                    display_name="Cross Tenant Model",
                    parameters={},
                    capabilities={},
                )
            assert cross_tenant_model.value.status_code == 422

            model = await service.create_model(
                organization_id=organization_id,
                actor_user_id=user_id,
                provider_config_id=provider_id,
                model_code="example-model",
                display_name="Example Model",
                parameters={"temperature": 0.2},
                capabilities={"json_mode": True},
            )
            assert model.provider_config_id == provider_id

            class CapturingAdapter:
                async def complete(self, request):
                    assert request.api_key == "do-not-return-this-secret"
                    assert request.model_code == "example-model"
                    assert request.parameters == {"temperature": 0.2}
                    return ProviderCompletion(
                        content="adapter integration ok",
                        usage={"total_tokens": 3},
                        request_id="test-request",
                        finish_reason="stop",
                    )

            execution = await AIModelExecutionService(
                session,
                secret_store,
                ProviderAdapterRegistry({"openai_compatible": CapturingAdapter()}),
            ).complete(
                organization_id=organization_id,
                model_config_id=model.id,
                messages=[{"role": "user", "content": "hello"}],
            )
            assert execution.content == "adapter integration ok"

            class FrozenSnapshotAdapter:
                async def complete(self, request):
                    assert request.api_key == "do-not-return-this-secret"
                    assert request.base_url == "https://snapshot.example/v1"
                    assert request.model_code == "frozen-model"
                    assert request.parameters == {"temperature": 0.1}
                    return ProviderCompletion(
                        content="frozen snapshot ok",
                        usage={},
                        request_id=None,
                        finish_reason="stop",
                    )

            provider.status = "disabled"
            await session.commit()
            frozen_execution = await AIModelExecutionService(
                session,
                secret_store,
                ProviderAdapterRegistry({"openai_compatible": FrozenSnapshotAdapter()}),
            ).complete_snapshot(
                organization_id=organization_id,
                execution_snapshot={
                    "provider_config_id": str(provider_id),
                    "provider_adapter_key": "openai_compatible",
                    "provider_base_url": "https://snapshot.example/v1",
                    "model_code": "frozen-model",
                    "model_parameters": {"temperature": 0.1},
                    "model_capabilities": {},
                },
                messages=[{"role": "user", "content": "frozen"}],
            )
            assert frozen_execution.content == "frozen snapshot ok"

            revoked = await service.revoke_provider_credentials(
                organization_id=organization_id,
                provider_config_id=provider_id,
                actor_user_id=user_id,
                reason="Suspected credential exposure",
            )
            assert revoked.credential_revoked_at is not None
            assert revoked.credential_revoked_by == user_id
            with pytest.raises(ProviderExecutionError) as revoked_execution:
                await AIModelExecutionService(
                    session,
                    secret_store,
                    ProviderAdapterRegistry({"openai_compatible": FrozenSnapshotAdapter()}),
                ).complete_snapshot(
                    organization_id=organization_id,
                    execution_snapshot={
                        "provider_config_id": str(provider_id),
                        "provider_adapter_key": "openai_compatible",
                        "provider_base_url": "https://snapshot.example/v1",
                        "model_code": "frozen-model",
                        "model_parameters": {"temperature": 0.1},
                        "model_capabilities": {},
                    },
                    messages=[{"role": "user", "content": "revoked"}],
                )
            assert revoked_execution.value.code == "PROVIDER_CREDENTIALS_REVOKED"

            reactivated = await service.update_provider(
                organization_id=organization_id,
                actor_user_id=user_id,
                provider_config_id=provider_id,
                credentials={"api_key": "do-not-return-this-secret"},
            )
            assert reactivated.credential_revoked_at is None
            assert reactivated.credential_revoked_by is None

            template, first_version = await service.create_prompt(
                organization_id=organization_id,
                actor_user_id=user_id,
                code=f"requirements-{suffix}",
                name="Requirements Analysis",
                description="Test prompt",
                business_type="requirement_analysis",
                template_text="Analyze {{ requirement }}",
                variables_schema={"type": "object"},
                output_schema={"type": "object"},
                change_summary="Initial version",
            )
            template_id = template.id
            first_version_no = first_version.version_no
            second_version = await service.create_prompt_version(
                organization_id=organization_id,
                prompt_template_id=template_id,
                actor_user_id=user_id,
                template_text="Analyze carefully {{ requirement }}",
                variables_schema={"type": "object"},
                output_schema={"type": "object"},
                change_summary="Refine instructions",
            )
            second_version_no = second_version.version_no

            # The same code may be reused by a different prompt business type.
            shared_code_template, shared_code_version = await service.create_prompt(
                organization_id=organization_id,
                actor_user_id=user_id,
                code=f"requirements-{suffix}",
                name="Test Point Generation",
                description="Same code, different business type",
                business_type="test_point_generation",
                template_text="Generate test points",
                variables_schema={"type": "object"},
                output_schema={"type": "object"},
                change_summary="Initial test-point prompt",
            )
            assert shared_code_template.code == f"requirements-{suffix}"
            assert shared_code_version.version_no == 1

            with pytest.raises(HTTPException) as duplicate_same_type:
                await service.create_prompt(
                    organization_id=organization_id,
                    actor_user_id=user_id,
                    code=f"requirements-{suffix}",
                    name="Duplicate Test Point Generation",
                    description=None,
                    business_type="test_point_generation",
                    template_text="Must not be created",
                    variables_schema={"type": "object"},
                    output_schema={"type": "object"},
                    change_summary="Duplicate",
                )
            assert duplicate_same_type.value.status_code == 409
            assert first_version_no == 1
            assert second_version_no == 2
            versions = await service.list_prompt_versions(organization_id, template_id)
            assert [item.version_no for item in versions] == [2, 1]
            assert versions[1].template_text == "Analyze {{ requirement }}"
            metadata_versions = await service.list_prompt_version_metadata(
                organization_id, template_id
            )
            assert [item.version_no for item in metadata_versions] == [2, 1]
            detail_version = await service.get_prompt_version(
                organization_id, template_id, first_version.id
            )
            assert detail_version.template_text == "Analyze {{ requirement }}"
            with pytest.raises(HTTPException) as cross_organization_version:
                await service.get_prompt_version(
                    other_organization_id, template_id, first_version.id
                )
            assert cross_organization_version.value.status_code == 404

            disabled = await service.update_prompt_template(
                organization_id=organization_id,
                actor_user_id=user_id,
                prompt_template_id=template_id,
                is_enabled=False,
            )
            assert disabled.is_enabled is False
            cleared_description = await service.update_prompt_template(
                organization_id=organization_id,
                actor_user_id=user_id,
                prompt_template_id=template_id,
                description=None,
                description_is_set=True,
            )
            assert cleared_description.description is None
            with pytest.raises(HTTPException) as cross_tenant_prompt:
                await service.update_prompt_template(
                    organization_id=other_organization_id,
                    actor_user_id=user_id,
                    prompt_template_id=template_id,
                    is_enabled=True,
                )
            assert cross_tenant_prompt.value.status_code == 404

            system_template = PromptTemplate(
                organization_id=None,
                code=f"system-readonly-{suffix}",
                name="System Readonly Prompt",
                business_type="requirement_analysis",
            )
            session.add(system_template)
            await session.flush()
            system_version = PromptVersion(
                organization_id=None,
                prompt_template_id=system_template.id,
                version_no=1,
                template_text="System prompt body",
                variables_schema={},
                output_schema={},
                created_by=user_id,
            )
            session.add(system_version)
            await session.flush()
            readable_system_version = await service.get_prompt_version(
                organization_id, system_template.id, system_version.id
            )
            assert readable_system_version.template_text == "System prompt body"
            with pytest.raises(HTTPException) as system_template_write:
                await service.update_prompt_template(
                    organization_id=organization_id,
                    actor_user_id=user_id,
                    prompt_template_id=system_template.id,
                    name="Must Not Change",
                )
            assert system_template_write.value.status_code == 404

        async def append_prompt_version() -> int:
            async with factory() as concurrent_session:
                item = await AIConfigurationService(concurrent_session).create_prompt_version(
                    organization_id=organization_id,
                    prompt_template_id=template_id,
                    actor_user_id=user_id,
                    template_text="Concurrent prompt revision",
                    variables_schema={"type": "object"},
                    output_schema={"type": "object"},
                    change_summary="Concurrent append",
                )
                return item.version_no

        concurrent_versions = await asyncio.gather(append_prompt_version(), append_prompt_version())
        assert sorted(concurrent_versions) == [3, 4]

        async with factory() as session:
            stored = await session.get(AIProviderConfig, provider_id)
            assert stored is not None
            assert "do-not-return-this-secret" not in stored.credential_secret_ref
            assert (
                await session.scalar(
                    select(AIModelConfig.id).where(
                        AIModelConfig.organization_id == organization_id,
                        AIModelConfig.provider_config_id == provider_id,
                    )
                )
                is not None
            )
            assert (
                await session.scalar(
                    select(PromptTemplate.id).where(
                        PromptTemplate.organization_id == organization_id
                    )
                )
                is not None
            )
            assert (
                await session.scalar(
                    select(PromptVersion.id).where(PromptVersion.prompt_template_id == template_id)
                )
                is not None
            )
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_ai_configuration_api_encrypts_credentials_and_enforces_org_scope() -> None:
    """验证配置 API 会加密 Provider 凭据、不返回明文，并正确执行 RBAC 与组织租户隔离。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:12]
    user = User(
        email_normalized=f"ai-config-api-{suffix}@example.com",
        password_hash=hash_password("Correct-Horse-Battery-12!"),
        display_name="AI Configuration API Test",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    outsider = User(
        email_normalized=f"ai-config-outsider-{suffix}@example.com",
        password_hash=hash_password("Correct-Horse-Battery-12!"),
        display_name="AI Configuration Outsider",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    async with factory() as session:
        session.add_all([user, outsider])
        await session.commit()
        outsider_id = outsider.id
    async with factory() as session:
        foreign_org = await OrganizationService(session).create_for_user(
            outsider_id, "Foreign AI Config", f"foreign-ai-config-{suffix}"
        )
        foreign_org_id = foreign_org.id

    app = create_app(settings)
    try:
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
                organization = await client.post(
                    "/api/v1/organizations",
                    headers=headers,
                    json={"name": "AI Config API", "slug": f"ai-config-api-{suffix}"},
                )
                assert organization.status_code == 201
                org_id = organization.json()["data"]["id"]
                other_organization = await client.post(
                    "/api/v1/organizations",
                    headers=headers,
                    json={"name": "Other AI Config API", "slug": f"ai-config-other-{suffix}"},
                )
                assert other_organization.status_code == 201
                other_org_id = other_organization.json()["data"]["id"]

                capabilities = await client.get(
                    f"/api/v1/organizations/{org_id}/ai/configuration-capabilities",
                    headers=headers,
                )
                assert capabilities.status_code == 200
                assert capabilities.json()["data"] == {
                    "organization_id": org_id,
                    "can_read": True,
                    "provider": True,
                    "model": True,
                    "prompt": True,
                }
                settings.ai_configuration_model_writes_enabled = False
                model_gate_capabilities = await client.get(
                    f"/api/v1/organizations/{org_id}/ai/configuration-capabilities",
                    headers=headers,
                )
                assert model_gate_capabilities.status_code == 200
                assert model_gate_capabilities.json()["data"]["provider"] is True
                assert model_gate_capabilities.json()["data"]["model"] is False
                settings.ai_configuration_model_writes_enabled = True

                foreign_access = await client.get(
                    f"/api/v1/organizations/{foreign_org_id}/ai/providers", headers=headers
                )
                assert foreign_access.status_code == 404

                viewer = User(
                    email_normalized=f"ai-config-viewer-{suffix}@example.com",
                    password_hash=hash_password("Correct-Horse-Battery-12!"),
                    display_name="AI Configuration Read Only",
                    status="active",
                    email_verified_at=datetime.now(UTC),
                )
                async with factory() as session:
                    session.add(viewer)
                    await session.flush()
                    read_permission = await session.scalar(
                        select(Permission).where(Permission.code == "ai_config.read")
                    )
                    assert read_permission is not None
                    viewer_role = Role(
                        organization_id=UUID(org_id),
                        code=f"ai-config-reader-{suffix}",
                        name="AI Configuration Reader",
                        is_system=False,
                    )
                    session.add(viewer_role)
                    await session.flush()
                    session.add_all(
                        [
                            RolePermission(
                                role_id=viewer_role.id, permission_id=read_permission.id
                            ),
                            Membership(
                                organization_id=UUID(org_id),
                                user_id=viewer.id,
                                role_id=viewer_role.id,
                                status="active",
                                joined_at=datetime.now(UTC),
                            ),
                        ]
                    )
                    await session.commit()
                viewer_login = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": viewer.email_normalized,
                        "password": "Correct-Horse-Battery-12!",
                    },
                )
                assert viewer_login.status_code == 200
                viewer_headers = {
                    "Authorization": f"Bearer {viewer_login.json()['data']['access_token']}"
                }
                assert (
                    await client.get(
                        f"/api/v1/organizations/{org_id}/ai/providers",
                        headers=viewer_headers,
                    )
                ).status_code == 200
                viewer_capabilities = await client.get(
                    f"/api/v1/organizations/{org_id}/ai/configuration-capabilities",
                    headers=viewer_headers,
                )
                assert viewer_capabilities.status_code == 200
                assert viewer_capabilities.json()["data"]["can_read"] is True
                assert viewer_capabilities.json()["data"]["provider"] is False

                catalog = await client.get("/api/v1/ai/providers/catalog", headers=headers)
                assert catalog.status_code == 200
                provider = await client.post(
                    f"/api/v1/organizations/{org_id}/ai/providers",
                    headers=headers,
                    json={
                        "provider_catalog_id": catalog.json()["data"][0]["id"],
                        "display_name": "Encrypted Provider",
                        "base_url": "https://api.example.invalid/v1",
                        "credentials": {"api_key": "api-secret-must-not-leak"},
                    },
                )
                assert provider.status_code == 201
                provider_data = provider.json()["data"]

                omitted_base_url = await client.patch(
                    f"/api/v1/organizations/{org_id}/ai/providers/{provider_data['id']}",
                    headers=headers,
                    json={"display_name": "Renamed Provider"},
                )
                assert omitted_base_url.status_code == 200
                assert (
                    omitted_base_url.json()["data"]["base_url"] == "https://api.example.invalid/v1"
                )

                cleared_base_url = await client.patch(
                    f"/api/v1/organizations/{org_id}/ai/providers/{provider_data['id']}",
                    headers=headers,
                    json={"base_url": None},
                )
                assert cleared_base_url.status_code == 200
                assert cleared_base_url.json()["data"]["base_url"] is None

                async with factory() as session:
                    clear_events = (
                        await session.scalars(
                            select(AIConfigurationAuditEvent).where(
                                AIConfigurationAuditEvent.organization_id == UUID(org_id),
                                AIConfigurationAuditEvent.resource_id == UUID(provider_data["id"]),
                                AIConfigurationAuditEvent.action == "provider.updated",
                            )
                        )
                    ).all()
                    clear_event = next(
                        (event for event in clear_events if event.changed_fields == ["base_url"]),
                        None,
                    )
                    assert clear_event is not None
                    assert clear_event.before_snapshot["base_url"] == "https://api.example.invalid"
                    assert clear_event.after_snapshot["base_url"] is None

                denied_manage = await client.post(
                    f"/api/v1/organizations/{org_id}/ai/providers",
                    headers=viewer_headers,
                    json={
                        "provider_catalog_id": catalog.json()["data"][0]["id"],
                        "display_name": "Must Be Denied",
                        "credentials": {"api_key": "must-not-store"},
                    },
                )
                assert denied_manage.status_code == 404
                assert provider_data["credential_configured"] is True
                assert "credential_secret_ref" not in provider_data
                assert "api-secret-must-not-leak" not in provider.text
                isolated = await client.get(
                    f"/api/v1/organizations/{other_org_id}/ai/providers", headers=headers
                )
                assert isolated.status_code == 200
                assert isolated.json()["data"] == []
                cross_tenant_update = await client.patch(
                    f"/api/v1/organizations/{other_org_id}/ai/providers/{provider_data['id']}",
                    headers=headers,
                    json={"status": "disabled"},
                )
                assert cross_tenant_update.status_code == 404

                settings.ai_configuration_model_writes_enabled = False
                blocked_model = await client.post(
                    f"/api/v1/organizations/{org_id}/ai/models",
                    headers=headers,
                    json={
                        "provider_config_id": provider_data["id"],
                        "model_code": "model-gate-closed",
                        "display_name": "Blocked by Model Gate",
                    },
                )
                assert blocked_model.status_code == 503
                models_after_blocked_write = await client.get(
                    f"/api/v1/organizations/{org_id}/ai/models",
                    headers=headers,
                )
                assert models_after_blocked_write.status_code == 200
                assert models_after_blocked_write.json()["data"] == []
                settings.ai_configuration_model_writes_enabled = True

                restored_base_url = await client.patch(
                    f"/api/v1/organizations/{org_id}/ai/providers/{provider_data['id']}",
                    headers=headers,
                    json={"base_url": "https://api.example.invalid/v1"},
                )
                assert restored_base_url.status_code == 200

                model = await client.post(
                    f"/api/v1/organizations/{org_id}/ai/models",
                    headers=headers,
                    json={
                        "provider_config_id": provider_data["id"],
                        "model_code": "api-model",
                        "display_name": "API Model",
                    },
                )
                assert model.status_code == 201
                model_data = model.json()["data"]
                duplicate_model = await client.post(
                    f"/api/v1/organizations/{org_id}/ai/models",
                    headers=headers,
                    json={
                        "provider_config_id": provider_data["id"],
                        "model_code": "api-model",
                        "display_name": "Duplicate API Model",
                    },
                )
                assert duplicate_model.status_code == 409
                updated_model = await client.patch(
                    f"/api/v1/organizations/{org_id}/ai/models/{model_data['id']}",
                    headers=headers,
                    json={
                        "display_name": "Updated API Model",
                        "parameters": {"temperature": 0.3},
                        "capabilities": {"json_mode": True},
                    },
                )
                assert updated_model.status_code == 200
                assert updated_model.json()["data"]["display_name"] == "Updated API Model"
                disabled_model = await client.patch(
                    f"/api/v1/organizations/{org_id}/ai/models/{model_data['id']}",
                    headers=headers,
                    json={"is_enabled": False},
                )
                assert disabled_model.status_code == 200
                reenabled_model = await client.patch(
                    f"/api/v1/organizations/{org_id}/ai/models/{model_data['id']}",
                    headers=headers,
                    json={"is_enabled": True},
                )
                assert reenabled_model.status_code == 200
                denied_model_manage = await client.post(
                    f"/api/v1/organizations/{org_id}/ai/models",
                    headers=viewer_headers,
                    json={
                        "provider_config_id": provider_data["id"],
                        "model_code": "viewer-model",
                        "display_name": "Viewer Model",
                    },
                )
                assert denied_model_manage.status_code == 404
                cross_tenant_model_update = await client.patch(
                    f"/api/v1/organizations/{other_org_id}/ai/models/{model_data['id']}",
                    headers=headers,
                    json={"display_name": "Cross Tenant"},
                )
                assert cross_tenant_model_update.status_code == 404

                prompt = await client.post(
                    f"/api/v1/organizations/{org_id}/prompts",
                    headers=headers,
                    json={
                        "code": f"api-prompt-{suffix}",
                        "name": "API Prompt",
                        "business_type": "requirement_analysis",
                        "template_text": "Analyze {{ requirement }}",
                    },
                )
                assert prompt.status_code == 201
                prompt_id = prompt.json()["data"]["template"]["id"]
                version = await client.post(
                    f"/api/v1/organizations/{org_id}/prompts/{prompt_id}/versions",
                    headers=headers,
                    json={"template_text": "Analyze carefully {{ requirement }}"},
                )
                assert version.status_code == 201
                assert version.json()["data"]["version_no"] == 2
                disabled_prompt = await client.patch(
                    f"/api/v1/organizations/{org_id}/prompts/{prompt_id}",
                    headers=headers,
                    json={"is_enabled": False},
                )
                assert disabled_prompt.status_code == 200
                assert disabled_prompt.json()["data"]["is_enabled"] is False
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_model_code_is_unique_per_provider_and_provider_must_be_ready() -> None:
    """Model 编码仅在组织+Provider 范围内唯一，创建/启用必须绑定可执行 Provider。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:10]
    try:
        async with factory() as session:
            user = User(
                email_normalized=f"model-unique-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="Model Unique Test",
                status="active",
                email_verified_at=datetime.now(UTC),
            )
            organization = Organization(name="Model Unique", slug=f"model-unique-{suffix}")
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
            catalog = await session.get(AIProviderCatalog, catalog_id)
            assert catalog is not None
            service = AIConfigurationService(session, secret_store)
            provider_one = await service.create_provider(
                organization_id=org_id,
                actor_user_id=actor_id,
                provider_catalog_id=catalog_id,
                display_name="Provider One",
                base_url="https://one.example.invalid/v1",
                credentials={"api_key": "test-key-one"},
            )
            provider_one_id = provider_one.id
            provider_two = await service.create_provider(
                organization_id=org_id,
                actor_user_id=actor_id,
                provider_catalog_id=catalog_id,
                display_name="Provider Two",
                base_url="https://two.example.invalid/v1",
                credentials={"api_key": "test-key-two"},
            )
            provider_two_id = provider_two.id

            first = await service.create_model(
                organization_id=org_id,
                actor_user_id=actor_id,
                provider_config_id=provider_one_id,
                model_code="shared-model-code",
                display_name="First Model",
                parameters={},
                capabilities={},
            )
            first_id = first.id
            with pytest.raises(HTTPException) as duplicate:
                await service.create_model(
                    organization_id=org_id,
                    actor_user_id=actor_id,
                    provider_config_id=provider_one_id,
                    model_code="  shared-model-code  ",
                    display_name="Duplicate Model",
                    parameters={},
                    capabilities={},
                )
            assert duplicate.value.status_code == 409

            # The same code is valid under another Provider in the same organization.
            second = await service.create_model(
                organization_id=org_id,
                actor_user_id=actor_id,
                provider_config_id=provider_two_id,
                model_code="shared-model-code",
                display_name="Second Provider Model",
                parameters={},
                capabilities={},
            )
            assert second.id != first_id

            catalog.is_enabled = False
            await session.commit()
            with pytest.raises(HTTPException) as disabled_catalog:
                await service.create_model(
                    organization_id=org_id,
                    actor_user_id=actor_id,
                    provider_config_id=provider_two_id,
                    model_code="catalog-disabled",
                    display_name="Catalog Disabled",
                    parameters={},
                    capabilities={},
                )
            assert disabled_catalog.value.status_code == 422

            catalog.is_enabled = True
            provider_two.base_url = "https://bad host/v1"
            await session.commit()
            with pytest.raises(HTTPException) as malformed_base_url:
                await service.create_model(
                    organization_id=org_id,
                    actor_user_id=actor_id,
                    provider_config_id=provider_two_id,
                    model_code="base-url-malformed",
                    display_name="Malformed Base URL",
                    parameters={},
                    capabilities={},
                )
            assert malformed_base_url.value.status_code == 422

            provider_two.base_url = None
            await session.commit()
            with pytest.raises(HTTPException) as missing_base_url:
                await service.create_model(
                    organization_id=org_id,
                    actor_user_id=actor_id,
                    provider_config_id=provider_two_id,
                    model_code="base-url-missing",
                    display_name="Base URL Missing",
                    parameters={},
                    capabilities={},
                )
            assert missing_base_url.value.status_code == 422

            provider_two.base_url = "https://two.example.invalid/v1"
            provider_two.credential_revoked_at = datetime.now(UTC)
            await session.commit()
            with pytest.raises(HTTPException) as revoked_credentials:
                await service.create_model(
                    organization_id=org_id,
                    actor_user_id=actor_id,
                    provider_config_id=provider_two_id,
                    model_code="credential-revoked",
                    display_name="Credential Revoked",
                    parameters={},
                    capabilities={},
                )
            assert revoked_credentials.value.status_code == 422

            first.is_enabled = False
            provider_one.status = "disabled"
            await session.commit()
            with pytest.raises(HTTPException) as unavailable_on_enable:
                await service.update_model(
                    organization_id=org_id,
                    actor_user_id=actor_id,
                    model_config_id=first_id,
                    display_name="Must Not Be Applied",
                    is_enabled=True,
                )
            assert unavailable_on_enable.value.status_code == 422
            assert first.display_name == "First Model"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("role_code", "can_read", "can_manage"),
    [
        ("owner", True, True),
        ("admin", True, True),
        ("test_lead", True, True),
        ("tester", False, False),
        ("viewer", False, False),
    ],
)
async def test_ai_configuration_system_role_permission_matrix(
    role_code: str, can_read: bool, can_manage: bool
) -> None:
    """验证五种系统角色对 AI 配置读取、审计读取和 Provider/Model/Prompt 写入的权限矩阵。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:12]
    user = User(
        email_normalized=f"ai-config-rbac-{role_code}-{suffix}@example.com",
        password_hash=hash_password("Correct-Horse-Battery-12!"),
        display_name=f"AI Config {role_code}",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    organization_id: UUID | None = None
    try:
        async with factory() as session:
            session.add(user)
            await session.commit()
            organization = await OrganizationService(session).create_for_user(
                user.id, "AI Configuration RBAC", f"ai-config-rbac-{suffix}"
            )
            organization_id = organization.id
            role = await session.scalar(
                select(Role).where(
                    Role.organization_id.is_(None),
                    Role.code == role_code,
                    Role.is_system.is_(True),
                )
            )
            assert role is not None
            membership = await session.scalar(
                select(Membership).where(
                    Membership.organization_id == organization.id,
                    Membership.user_id == user.id,
                )
            )
            assert membership is not None
            membership.role_id = role.id
            catalog = await session.scalar(
                select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
            )
            assert catalog is not None
            catalog_id = catalog.id
            role_matrix_prompt = PromptTemplate(
                organization_id=organization.id,
                code=f"rbac-prompt-mutations-{suffix}",
                name="RBAC Prompt Mutation Target",
                business_type="requirement_analysis",
            )
            session.add(role_matrix_prompt)
            await session.commit()
            role_matrix_prompt_id = role_matrix_prompt.id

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

                read_paths = (
                    f"/api/v1/organizations/{org}/ai/providers",
                    f"/api/v1/organizations/{org}/ai/models",
                    f"/api/v1/organizations/{org}/prompts",
                    f"/api/v1/organizations/{org}/ai/configuration-audit",
                )
                for path in read_paths:
                    response = await client.get(path, headers=headers)
                    assert response.status_code == (200 if can_read else 404), (
                        role_code,
                        path,
                        response.status_code,
                    )

                provider = await client.post(
                    f"/api/v1/organizations/{org}/ai/providers",
                    headers=headers,
                    json={
                        "provider_catalog_id": str(catalog_id),
                        "display_name": f"{role_code} Provider",
                        "base_url": "https://api.example.invalid/v1",
                        "credentials": {"api_key": "test-only-rbac-key"},
                    },
                )
                expected_write_status = 201 if can_manage else 404
                assert provider.status_code == expected_write_status, (
                    role_code,
                    "provider",
                    provider.status_code,
                )
                provider_id = provider.json()["data"]["id"] if can_manage else str(uuid4())

                model = await client.post(
                    f"/api/v1/organizations/{org}/ai/models",
                    headers=headers,
                    json={
                        "provider_config_id": provider_id,
                        "model_code": f"rbac-model-{role_code}",
                        "display_name": f"{role_code} Model",
                    },
                )
                assert model.status_code == expected_write_status, (
                    role_code,
                    "model",
                    model.status_code,
                )

                prompt = await client.post(
                    f"/api/v1/organizations/{org}/prompts",
                    headers=headers,
                    json={
                        "code": f"rbac-prompt-{role_code}-{suffix}",
                        "name": f"{role_code} Prompt",
                        "business_type": "requirement_analysis",
                        "template_text": "RBAC test prompt",
                    },
                )
                assert prompt.status_code == expected_write_status, (
                    role_code,
                    "prompt",
                    prompt.status_code,
                )

                # Prompt update and immutable-version append have independent API
                # authorization checks; a failed create above must not hide gaps here.
                prompt_update = await client.patch(
                    f"/api/v1/organizations/{org}/prompts/{role_matrix_prompt_id}",
                    headers=headers,
                    json={"name": f"{role_code} Updated Prompt"},
                )
                assert prompt_update.status_code == (200 if can_manage else 404), (
                    role_code,
                    "prompt update",
                    prompt_update.status_code,
                )
                prompt_version = await client.post(
                    (
                        f"/api/v1/organizations/{org}/prompts/"
                        f"{role_matrix_prompt_id}/versions"
                    ),
                    headers=headers,
                    json={"template_text": f"{role_code} appended prompt version"},
                )
                assert prompt_version.status_code == (201 if can_manage else 404), (
                    role_code,
                    "prompt version append",
                    prompt_version.status_code,
                )
    finally:
        # Audit events are append-only; use unique test fixtures and dispose the engine.
        await engine.dispose()


@pytest.mark.asyncio
async def test_prompt_template_and_versions_are_isolated_at_api_boundary() -> None:
    """Prompt Template、版本列表、元数据和详情均拒绝跨组织资源 ID 访问。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex[:10]
    user = User(
        email_normalized=f"prompt-isolation-{suffix}@example.com",
        password_hash=hash_password("Correct-Horse-Battery-12!"),
        display_name="Prompt Isolation Test",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    try:
        async with factory() as session:
            session.add(user)
            await session.commit()
            user_id = user.id

        async with factory() as session:
            organization_a = await OrganizationService(session).create_for_user(
                user_id, "Prompt Isolation A", f"prompt-isolation-a-{suffix}"
            )
            organization_a_id = organization_a.id
        async with factory() as session:
            organization_b = await OrganizationService(session).create_for_user(
                user_id, "Prompt Isolation B", f"prompt-isolation-b-{suffix}"
            )
            organization_b_id = organization_b.id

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

                created = await client.post(
                    f"/api/v1/organizations/{organization_a_id}/prompts",
                    headers=headers,
                    json={
                        "code": f"isolated-prompt-{suffix}",
                        "name": "Organization A Prompt",
                        "business_type": "requirement_analysis",
                        "template_text": "Private content for organization A",
                    },
                )
                assert created.status_code == 201
                prompt_id = created.json()["data"]["template"]["id"]
                version_id = created.json()["data"]["initial_version"]["id"]

                # Both organizations grant this user Owner access. These 404s
                # therefore prove resource scoping rather than RBAC denial.
                foreign_template_update = await client.patch(
                    f"/api/v1/organizations/{organization_b_id}/prompts/{prompt_id}",
                    headers=headers,
                    json={"name": "Must Not Change"},
                )
                assert foreign_template_update.status_code == 404

                foreign_versions = await client.get(
                    (f"/api/v1/organizations/{organization_b_id}/prompts/{prompt_id}/versions"),
                    headers=headers,
                )
                assert foreign_versions.status_code == 404

                foreign_metadata = await client.get(
                    (
                        f"/api/v1/organizations/{organization_b_id}/prompts/"
                        f"{prompt_id}/versions/metadata"
                    ),
                    headers=headers,
                )
                assert foreign_metadata.status_code == 404

                foreign_version_detail = await client.get(
                    (
                        f"/api/v1/organizations/{organization_b_id}/prompts/"
                        f"{prompt_id}/versions/{version_id}"
                    ),
                    headers=headers,
                )
                assert foreign_version_detail.status_code == 404

                own_template_list = await client.get(
                    f"/api/v1/organizations/{organization_a_id}/prompts",
                    headers=headers,
                )
                assert own_template_list.status_code == 200
                assert [item["id"] for item in own_template_list.json()["data"]] == [prompt_id]
    finally:
        await engine.dispose()
