from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.requirements import AnalysisCreateRequest, AnalysisTaskCreateRequest
from app.requirements.contracts import (
    REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
    ensure_requirement_analysis_contract_enabled,
    validate_requirement_analysis_identity,
)
from app.requirements.service import RequirementService


def test_analysis_request_dtos_keep_legacy_defaults_and_optional_contract() -> None:
    direct = AnalysisCreateRequest(analysis_result={})
    task = AnalysisTaskCreateRequest(
        model_config_id=uuid4(),
        prompt_version_id=uuid4(),
    )

    assert direct.analysis_contract_version is None
    assert direct.analysis_schema_version == "1.0"
    assert task.analysis_contract_version is None
    assert task.analysis_schema_version == "1.0"


def test_contract_schema_identity_matrix_is_explicit() -> None:
    validate_requirement_analysis_identity(None, "1.0")
    validate_requirement_analysis_identity(None, "2.0")
    validate_requirement_analysis_identity(REQUIREMENT_ANALYSIS_CONTRACT_VERSION, "1.0")

    with pytest.raises(ValueError):
        validate_requirement_analysis_identity(REQUIREMENT_ANALYSIS_CONTRACT_VERSION, "2.0")
    with pytest.raises(ValueError):
        validate_requirement_analysis_identity("unknown-contract", "1.0")
    with pytest.raises(ValueError):
        validate_requirement_analysis_identity(None, "3.0")


def test_formal_requirement_analysis_contract_is_still_fail_closed() -> None:
    with pytest.raises(ValueError, match="not yet implemented"):
        ensure_requirement_analysis_contract_enabled(REQUIREMENT_ANALYSIS_CONTRACT_VERSION)


@pytest.mark.asyncio
async def test_direct_analysis_creation_rejects_disabled_formal_contract() -> None:
    with pytest.raises(HTTPException) as exc_info:
        await RequirementService(None).create_analysis(
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
            analysis_result={},
            questions=[],
            analysis_schema_version="1.0",
            analysis_contract_version=REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
        )

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail["code"] == "REQUIREMENT_ANALYSIS_CONTRACT_NOT_ENABLED"


@pytest.mark.asyncio
async def test_analysis_task_creation_rejects_disabled_formal_contract() -> None:
    with pytest.raises(HTTPException) as exc_info:
        await RequirementService(None).create_analysis_task(
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
            model_config_id=uuid4(),
            prompt_version_id=uuid4(),
            idempotency_key="formal-contract-gated",
            analysis_schema_version="1.0",
            analysis_contract_version=REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
        )

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail["code"] == "REQUIREMENT_ANALYSIS_CONTRACT_NOT_ENABLED"
