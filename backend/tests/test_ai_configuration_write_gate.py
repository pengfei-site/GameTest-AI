from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.ai_platform.config_service import AIConfigurationService


def test_ai_configuration_writes_are_closed_until_audit_is_available() -> None:
    """审计基础设施尚未验收时，配置 Service 必须默认拒绝写入。"""
    assert AIConfigurationService.AUDIT_WRITES_ENABLED is False
    assert AIConfigurationService.PROVIDER_WRITES_ENABLED is False
    assert AIConfigurationService.MODEL_WRITES_ENABLED is False
    assert AIConfigurationService.PROMPT_WRITES_ENABLED is False
    service = AIConfigurationService(None)
    with pytest.raises(HTTPException) as error:
        service._ensure_write_enabled("provider")
    assert error.value.status_code == 503
    assert error.value.detail["code"] == "AI_CONFIGURATION_AUDIT_UNAVAILABLE"


@pytest.mark.asyncio
async def test_all_eight_configuration_mutations_are_rejected_before_database_access() -> None:
    """全部八个写入口都必须在触碰数据库前经过默认关闭的 Gate。"""
    service = AIConfigurationService(None)
    organization_id = uuid4()
    actor_user_id = uuid4()
    provider_config_id = uuid4()
    model_config_id = uuid4()
    prompt_template_id = uuid4()

    operations = [
        (
            "provider create",
            lambda: service.create_provider(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                provider_catalog_id=uuid4(),
                display_name="Blocked Provider",
                base_url=None,
                credentials={"api_key": "never-used"},
            ),
        ),
        (
            "provider update",
            lambda: service.update_provider(
                organization_id=organization_id,
                provider_config_id=provider_config_id,
                actor_user_id=actor_user_id,
                display_name="Blocked Provider Update",
            ),
        ),
        (
            "provider credential revoke",
            lambda: service.revoke_provider_credentials(
                organization_id=organization_id,
                provider_config_id=provider_config_id,
                actor_user_id=actor_user_id,
            ),
        ),
        (
            "model create",
            lambda: service.create_model(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                provider_config_id=provider_config_id,
                model_code="blocked-model",
                display_name="Blocked Model",
                parameters={},
                capabilities={},
            ),
        ),
        (
            "model update",
            lambda: service.update_model(
                organization_id=organization_id,
                model_config_id=model_config_id,
                actor_user_id=actor_user_id,
                display_name="Blocked Model Update",
            ),
        ),
        (
            "prompt create",
            lambda: service.create_prompt(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                code="blocked-prompt",
                name="Blocked Prompt",
                description=None,
                business_type="validation",
                template_text="never-used",
                variables_schema={},
                output_schema={},
                change_summary=None,
            ),
        ),
        (
            "prompt template update",
            lambda: service.update_prompt_template(
                organization_id=organization_id,
                prompt_template_id=prompt_template_id,
                actor_user_id=actor_user_id,
                name="Blocked Prompt Update",
            ),
        ),
        (
            "prompt version create",
            lambda: service.create_prompt_version(
                organization_id=organization_id,
                prompt_template_id=prompt_template_id,
                actor_user_id=actor_user_id,
                template_text="never-used",
                variables_schema={},
                output_schema={},
                change_summary=None,
            ),
        ),
    ]

    for operation_name, operation in operations:
        with pytest.raises(HTTPException) as error:
            await operation()
        assert error.value.status_code == 503, operation_name
        assert error.value.detail["code"] == "AI_CONFIGURATION_AUDIT_UNAVAILABLE", operation_name
