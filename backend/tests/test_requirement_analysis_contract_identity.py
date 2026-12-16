from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import Text
from sqlalchemy.dialects.postgresql import JSONB

from app.api.requirements import AnalysisCreateRequest, AnalysisTaskCreateRequest
from app.requirements.contracts import (
    REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
    ensure_requirement_analysis_contract_enabled,
    validate_requirement_analysis_identity,
)
from app.requirements.models import RequirementQuestion
from app.requirements.service import RequirementService


def test_analysis_request_dtos_require_formal_v1_identity() -> None:
    with pytest.raises(ValueError):
        AnalysisCreateRequest(analysis_result={})

    with pytest.raises(ValueError):
        AnalysisTaskCreateRequest(
            model_config_id=uuid4(),
            prompt_version_id=uuid4(),
        )

    with pytest.raises(ValueError):
        AnalysisTaskCreateRequest(
            model_config_id=uuid4(),
            prompt_version_id=uuid4(),
            analysis_contract_version=REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
            analysis_schema_version="2.0",
        )


def test_task_request_accepts_explicit_project_context_only_for_formal_v1() -> None:
    context_source = {
        "source_id": "CTX001",
        "source_name": "项目背景资料",
        "source_version": "unspecified",
        "location": "背景说明第 1 节",
        "content": "该系统属于每日活跃玩法。",
    }
    request = AnalysisTaskCreateRequest(
        model_config_id=uuid4(),
        prompt_version_id=uuid4(),
        analysis_contract_version=REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
        analysis_schema_version="1.0",
        project_context_sources=[context_source],
    )
    assert request.project_context_sources[0].source_id == "CTX001"

    with pytest.raises(ValueError):
        AnalysisTaskCreateRequest(
            model_config_id=uuid4(),
            prompt_version_id=uuid4(),
            project_context_sources=[context_source],
        )

    with pytest.raises(ValueError, match="unique"):
        AnalysisTaskCreateRequest(
            model_config_id=uuid4(),
            prompt_version_id=uuid4(),
            analysis_contract_version=REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
            analysis_schema_version="1.0",
            project_context_sources=[context_source, context_source],
        )


def test_contract_schema_identity_matrix_is_explicit() -> None:
    with pytest.raises(ValueError, match="Only the formal Requirement Analysis 1.0"):
        validate_requirement_analysis_identity(None, "1.0")
    validate_requirement_analysis_identity(REQUIREMENT_ANALYSIS_CONTRACT_VERSION, "1.0")

    with pytest.raises(ValueError, match="Only the formal Requirement Analysis 1.0"):
        validate_requirement_analysis_identity(None, "2.0")
    with pytest.raises(ValueError, match="Only the formal Requirement Analysis 1.0"):
        validate_requirement_analysis_identity(REQUIREMENT_ANALYSIS_CONTRACT_VERSION, "2.0")
    with pytest.raises(ValueError):
        validate_requirement_analysis_identity("unknown-contract", "1.0")
    with pytest.raises(ValueError):
        validate_requirement_analysis_identity(None, "3.0")


@pytest.mark.asyncio
async def test_v2_analysis_creation_is_rejected_before_database_access() -> None:
    service = RequirementService(None)

    with pytest.raises(HTTPException) as direct_error:
        await service.create_analysis(
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
            analysis_result={},
            questions=[],
            analysis_schema_version="2.0",
            analysis_contract_version=None,
        )
    assert direct_error.value.status_code == 422
    assert direct_error.value.detail["code"] == "REQUIREMENT_ANALYSIS_CONTRACT_SCHEMA_UNSUPPORTED"

    with pytest.raises(HTTPException) as task_error:
        await service.create_analysis_task(
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
            model_config_id=uuid4(),
            prompt_version_id=uuid4(),
            idempotency_key="v2-analysis-rejected",
            analysis_schema_version="2.0",
            analysis_contract_version=None,
        )
    assert task_error.value.status_code == 422
    assert task_error.value.detail["code"] == "REQUIREMENT_ANALYSIS_CONTRACT_SCHEMA_UNSUPPORTED"


def test_formal_requirement_analysis_contract_is_enabled() -> None:
    ensure_requirement_analysis_contract_enabled(REQUIREMENT_ANALYSIS_CONTRACT_VERSION)


def test_formal_requirement_analysis_contract_rejects_other_execution_identities() -> None:
    with pytest.raises(ValueError, match="Only Requirement Analysis 1.0"):
        ensure_requirement_analysis_contract_enabled(None)
    with pytest.raises(ValueError, match="Only Requirement Analysis 1.0"):
        ensure_requirement_analysis_contract_enabled("requirement-analysis-2.0")


@pytest.mark.asyncio
async def test_direct_analysis_creation_passes_gate_and_requires_contract_payload() -> None:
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
    assert exc_info.value.detail["code"] == "REQUIREMENT_ANALYSIS_V1_PAYLOAD_REQUIRED"


@pytest.mark.asyncio
async def test_analysis_task_creation_passes_gate_before_project_validation() -> None:
    service = RequirementService(None)
    service._project = AsyncMock(side_effect=RuntimeError("project validation reached"))

    with pytest.raises(RuntimeError, match="project validation reached"):
        await service.create_analysis_task(
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
            model_config_id=uuid4(),
            prompt_version_id=uuid4(),
            idempotency_key="formal-contract-enabled",
            analysis_schema_version="1.0",
            analysis_contract_version=REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
        )

    service._project.assert_awaited_once()


def test_direct_analysis_dto_accepts_complete_formal_v1_payload() -> None:
    evidence = {
        "evidence_id": "EV001",
        "source_type": "requirement_text",
        "source_ref": {
            "source_id": "SRC001",
            "source_name": "需求说明",
            "source_version": "unspecified",
            "location": "第 1 节",
        },
        "excerpt": "每日签到可领取一次奖励。",
        "reasoning": "该摘录直接支持签到奖励次数的待确认事项。",
        "missing_information": [],
        "impact": "需要确认签到重置时间。",
    }
    contract_payload = {
        "schema_version": "1.0",
        "analysis_result": {
            "module": "签到系统",
            "summary": "每日签到奖励规则。",
            "business_rules": [],
            "preconditions": [],
            "states": [],
            "state_transitions": [],
            "numeric_constraints": [],
            "exception_cases": [],
            "non_functional_requirements": [],
            "design_risks": [],
            "analysis_warnings": [],
        },
        "questions": [
            {
                "question_id": "Q001",
                "question_text": "每日签到按哪个时区重置？",
                "question_type": "requirement_clarification",
                "related_refs": [],
                "impact": "影响每日签到次数的边界判断。",
                "suggested_resolution": "请明确签到重置时区。",
                "evidence": [evidence],
            }
        ],
    }
    request = AnalysisCreateRequest(
        analysis_contract_version=REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
        analysis_schema_version="1.0",
        contract_payload=contract_payload,
    )
    assert request.contract_payload is not None
    assert request.contract_payload.questions[0].question_id == "Q001"


def test_direct_analysis_dto_rejects_missing_payload_and_v2_identity() -> None:
    with pytest.raises(ValueError):
        AnalysisCreateRequest(
            analysis_contract_version=REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
        )

    with pytest.raises(ValueError):
        AnalysisCreateRequest(
            analysis_contract_version="requirement-analysis-2.0",
            analysis_schema_version="2.0",
            contract_payload={},
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("contract_version", "schema_version"),
    [(None, "2.0"), (None, "1.0")],
)
async def test_historical_non_ra1_analysis_is_read_only(
    contract_version: str | None, schema_version: str
) -> None:
    project_result = Mock()
    project_result.scalar_one_or_none.return_value = object()
    analysis_result = Mock()
    analysis_result.scalar_one_or_none.return_value = SimpleNamespace(
        status="succeeded",
        analysis_contract_version=contract_version,
        analysis_schema_version=schema_version,
    )
    session = SimpleNamespace(
        execute=AsyncMock(side_effect=[project_result, analysis_result]),
    )

    with pytest.raises(HTTPException) as exc_info:
        await RequirementService(session).append_resolution_event(
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
            action="resolved",
            resolution_text="Historical V2 clarification",
            comment=None,
            expected_clarification_revision=0,
        )

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail["code"] == "HISTORICAL_ANALYSIS_READ_ONLY"
    assert session.execute.await_count == 2


def test_requirement_question_model_has_nullable_full_contract_payload() -> None:
    payload_column = RequirementQuestion.__table__.c.contract_payload
    key_column = RequirementQuestion.__table__.c.question_key

    assert isinstance(payload_column.type, JSONB)
    assert payload_column.nullable is True
    assert isinstance(key_column.type, Text)
