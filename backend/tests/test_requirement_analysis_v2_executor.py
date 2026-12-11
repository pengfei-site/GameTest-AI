import json
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.ai_platform.execution import (
    RequirementAnalysisResultWriter,
    RequirementAnalysisTaskExecutor,
)
from app.ai_platform.provider_adapters import ProviderCompletion, ProviderResponseError


def _payload() -> dict[str, object]:
    return {
        "analysis_result": {
            "module": "签到系统",
            "summary": "玩家每日领取签到奖励。",
            "business_rules": [],
            "preconditions": [],
            "states": [],
            "numeric_constraints": [],
            "exception_cases": [],
            "non_functional_requirements": [],
            "analysis_warnings": [],
        },
        "questions": [
            {
                "question_id": "Q001",
                "question_text": "签到日按哪个时区计算？",
                "question_type": "missing_information",
                "related_rule_ids": [],
                "source_text": "",
                "impact": "medium",
                "suggested_resolution": "确认签到日的时区和重置时间。",
            }
        ],
    }


def _completion(payload: dict[str, object]) -> ProviderCompletion:
    return ProviderCompletion(
        content=json.dumps(payload, ensure_ascii=False),
        usage={"total_tokens": 10},
        request_id="request-v2-test",
        finish_reason="stop",
    )


def test_v2_executor_preserves_complete_question_metadata() -> None:
    result = RequirementAnalysisTaskExecutor._parse_completion(
        _completion(_payload()),
        analysis_schema_version="2.0",
        requirement_text="玩家每日领取签到奖励。",
    )

    assert result["analysis_schema_version"] == "2.0"
    analysis_result = cast(dict[str, object], result["analysis_result"])
    assert analysis_result["module"] == "签到系统"
    questions = cast(list[dict[str, object]], result["questions"])
    question = questions[0]
    assert question == {
        "question_key": "Q001",
        "question_text": "签到日按哪个时区计算？",
        "question_type": "missing_information",
        "related_rule_ids": [],
        "source_text": "",
        "impact": "medium",
        "suggested_resolution": "确认签到日的时区和重置时间。",
    }


def test_v2_executor_reports_safe_json_parse_diagnostics_without_response_content() -> None:
    completion = ProviderCompletion(
        content='\u0060\u0060\u0060json\\n{"analysis_result": ',
        usage={"completion_tokens": 4000},
        request_id="request-v2-invalid-json",
        finish_reason="length",
    )

    with pytest.raises(ProviderResponseError) as exc_info:
        RequirementAnalysisTaskExecutor._parse_completion(
            completion,
            analysis_schema_version="2.0",
            requirement_text="private requirement text",
        )

    message = str(exc_info.value)
    assert "finish_reason=length" in message
    assert "content_length=" in message
    assert "completion_tokens=4000" in message
    assert "json_error_line=2" in message
    assert "starts_with_code_fence=True" in message
    assert "content_sha256=" in message
    assert "private requirement text" not in message
    assert '{"analysis_result"' not in message


def test_v2_executor_rejects_fabricated_evidence() -> None:
    payload = _payload()
    analysis_result = cast(dict[str, object], payload["analysis_result"])
    analysis_result["business_rules"] = [
        {
            "status": "confirmed",
            "rule_id": "R001",
            "rule_text": "玩家每日可领取两次奖励",
            "source_text": "玩家每日可领取两次奖励",
        }
    ]

    with pytest.raises(ProviderResponseError, match="not present in original requirement"):
        RequirementAnalysisTaskExecutor._parse_completion(
            _completion(payload),
            analysis_schema_version="2.0",
            requirement_text="玩家每日领取签到奖励。",
        )


def test_executor_rejects_unsupported_analysis_schema_version() -> None:
    with pytest.raises(ProviderResponseError, match="Unsupported requirement analysis schema"):
        RequirementAnalysisTaskExecutor._parse_completion(
            _completion(_payload()),
            analysis_schema_version="3.0",
            requirement_text="玩家每日领取签到奖励。",
        )


@pytest.mark.asyncio
async def test_v2_result_writer_persists_all_question_metadata() -> None:
    organization_id = uuid4()
    project_id = uuid4()
    task_id = uuid4()
    analysis = SimpleNamespace(
        id=uuid4(),
        ai_task_id=task_id,
        organization_id=organization_id,
        project_id=project_id,
        document_version_id=uuid4(),
        status="running",
        analysis_schema_version="2.0",
        analysis_result=None,
        analysis_sha256=None,
        finished_at=None,
    )
    source_version = SimpleNamespace(extracted_text="玩家每日领取签到奖励。")
    session = SimpleNamespace(
        scalar=AsyncMock(side_effect=[analysis, source_version]),
        add=Mock(),
    )
    result = RequirementAnalysisTaskExecutor._parse_completion(
        _completion(_payload()),
        analysis_schema_version="2.0",
        requirement_text=source_version.extracted_text,
    )

    await RequirementAnalysisResultWriter().apply(
        session,  # type: ignore[arg-type]
        SimpleNamespace(id=task_id, organization_id=organization_id),  # type: ignore[arg-type]
        outcome="succeeded",
        result=result,
    )

    assert analysis.status == "succeeded"
    assert analysis.analysis_result["module"] == "签到系统"
    persisted_question = session.add.call_args.args[0]
    assert persisted_question.question_key == "Q001"
    assert persisted_question.question_type == "missing_information"
    assert persisted_question.related_rule_ids == []
    assert persisted_question.impact == "medium"
    assert persisted_question.suggested_resolution == "确认签到日的时区和重置时间。"
