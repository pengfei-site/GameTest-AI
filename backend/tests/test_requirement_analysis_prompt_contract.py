from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.ai_platform.config_service import AIConfigurationService
from app.requirements.prompt_contract import (
    is_requirement_analysis_prompt_contract_compatible,
    validate_requirement_analysis_prompt_contract,
)
from app.requirements.prompt_v1 import (
    PROMPT_VARIABLES_SCHEMA_V1,
    USER_PROMPT_TEMPLATE_V1,
    prompt_output_schema_v1,
)


def _canonical_assets() -> dict[str, object]:
    return {
        "template_text": USER_PROMPT_TEMPLATE_V1,
        "variables_schema": PROMPT_VARIABLES_SCHEMA_V1,
        "output_schema": prompt_output_schema_v1(),
    }


def test_requirement_analysis_prompt_contract_accepts_canonical_assets() -> None:
    validate_requirement_analysis_prompt_contract(**_canonical_assets())


@pytest.mark.parametrize(
    "field",
    ["template_text", "variables_schema", "output_schema"],
)
def test_requirement_analysis_prompt_compatibility_rejects_noncanonical_assets(
    field: str,
) -> None:
    assets = _canonical_assets()
    assert is_requirement_analysis_prompt_contract_compatible(**assets) is True

    if field == "template_text":
        assets[field] = "Analyze {{ requirement }}"
    else:
        assets[field] = {"type": "object"}
    assert is_requirement_analysis_prompt_contract_compatible(**assets) is False


@pytest.mark.parametrize(
    "field",
    ["template_text", "variables_schema", "output_schema"],
)
def test_requirement_analysis_prompt_contract_rejects_noncanonical_assets(
    field: str,
) -> None:
    assets = _canonical_assets()
    if field == "template_text":
        assets[field] = "Analyze {{ requirement }}"
    else:
        assets[field] = {"type": "object"}

    with pytest.raises(HTTPException) as exc_info:
        validate_requirement_analysis_prompt_contract(**assets)

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail["code"] == "REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_MISMATCH"


@pytest.mark.asyncio
async def test_prompt_registration_rejects_invalid_requirement_analysis_assets() -> None:
    assets = _canonical_assets()
    assets["template_text"] = "Analyze {{ requirement }}"

    with pytest.raises(HTTPException) as exc_info:
        await AIConfigurationService(None).create_prompt(
            organization_id=uuid4(),
            actor_user_id=uuid4(),
            code="invalid-requirement-analysis",
            name="Invalid Requirement Analysis",
            description=None,
            business_type="requirement_analysis",
            change_summary=None,
            **assets,
        )

    assert exc_info.value.status_code == 422


@pytest.mark.asyncio
async def test_prompt_version_registration_rejects_invalid_requirement_analysis_assets() -> None:
    session = SimpleNamespace(
        scalar=AsyncMock(
            return_value=SimpleNamespace(
                id=uuid4(),
                code="requirement-analysis",
                business_type="requirement_analysis",
            )
        )
    )
    assets = _canonical_assets()
    assets["output_schema"] = {"type": "object"}

    with pytest.raises(HTTPException) as exc_info:
        await AIConfigurationService(session).create_prompt_version(
            organization_id=uuid4(),
            prompt_template_id=uuid4(),
            actor_user_id=uuid4(),
            change_summary=None,
            **assets,
        )

    assert exc_info.value.status_code == 422
