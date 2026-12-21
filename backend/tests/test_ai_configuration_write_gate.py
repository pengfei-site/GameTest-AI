from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.ai_platform.config_service import AIConfigurationService


def test_ai_configuration_writes_are_closed_until_audit_is_available() -> None:
    """审计基础设施尚未验收时，配置 Service 必须默认拒绝写入。"""
    assert AIConfigurationService.AUDIT_WRITES_ENABLED is False
    with pytest.raises(HTTPException) as error:
        AIConfigurationService._ensure_write_enabled()
    assert error.value.status_code == 503
    assert error.value.detail["code"] == "AI_CONFIGURATION_AUDIT_UNAVAILABLE"


@pytest.mark.asyncio
async def test_provider_creation_is_rejected_before_database_access() -> None:
    """默认关闭时，Provider 创建必须在访问数据库前返回明确的 503。"""
    service = AIConfigurationService(None)
    with pytest.raises(HTTPException) as error:
        await service.create_provider(
            organization_id=uuid4(),
            actor_user_id=uuid4(),
            provider_catalog_id=uuid4(),
            display_name="Blocked Provider",
            base_url=None,
            credentials={"api_key": "never-used"},
        )
    assert error.value.status_code == 503
    assert error.value.detail["code"] == "AI_CONFIGURATION_AUDIT_UNAVAILABLE"
