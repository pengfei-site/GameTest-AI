from fastapi import HTTPException
import pytest

from app.ai_platform.config_service import AIConfigurationService


def test_ai_configuration_writes_are_closed_until_audit_is_available() -> None:
    """审计基础设施尚未验收时，配置 Service 必须默认拒绝写入。"""
    assert AIConfigurationService.AUDIT_WRITES_ENABLED is False
    with pytest.raises(HTTPException) as error:
        AIConfigurationService._ensure_write_enabled()
    assert error.value.status_code == 503
    assert error.value.detail["code"] == "AI_CONFIGURATION_AUDIT_UNAVAILABLE"
