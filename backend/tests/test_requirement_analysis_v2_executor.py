import hashlib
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
from app.requirements.prompt_v1 import (
    REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1,
    SYSTEM_PROMPT_V1,
    SYSTEM_PROMPT_VERSION_V1,
    USER_PROMPT_TEMPLATE_V1,
    USER_PROMPT_VERSION_V1,
)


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
            "design_intents": [],
            "design_risks": [],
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


def _ra1_payload(
    source_id: str = "SRC001",
    *,
    source_name: str = "需求说明",
    source_version: str = "1.0",
    location: str = "第 1 节",
) -> dict[str, object]:
    evidence = {
        "evidence_id": "EV001",
        "source_type": "requirement_text",
        "source_ref": {
            "source_id": source_id,
            "source_name": source_name,
            "source_version": source_version,
            "location": location,
        },
        "excerpt": "签到日边界未定义",
        "reasoning": "需求没有说明签到重置时区。",
        "missing_information": [],
        "impact": "影响每日签到边界判断。",
    }
    return {
        "schema_version": "1.0",
        "analysis_result": {
            "module": "签到系统",
            "summary": "玩家每日领取签到奖励。",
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
                "question_text": "签到日按哪个时区计算？",
                "question_type": "requirement_clarification",
                "related_refs": [],
                "impact": "影响每日签到边界判断。",
                "suggested_resolution": "请确认签到重置时区。",
                "evidence": [evidence],
            }
        ],
    }


def _ra1_context(
    source_id: str = "SRC001",
    *,
    source_name: str = "需求说明",
    source_version: str = "1.0",
    location: str = "第 1 节",
    content: str = "需求原文：签到日边界未定义。",
) -> str:
    return json.dumps(
        {
            "requirement_source": {
                "source_type": "requirement_text",
                "source_ref": {
                    "source_id": source_id,
                    "source_name": source_name,
                    "source_version": source_version,
                    "location": location,
                },
                "content": content,
            },
            "project_context_sources": [],
            "confirmed_clarifications": [],
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _completion(payload: dict[str, object]) -> ProviderCompletion:
    return ProviderCompletion(
        content=json.dumps(payload, ensure_ascii=False),
        usage={"total_tokens": 10},
        request_id="request-v2-test",
        finish_reason="stop",
    )


def test_ra1_executor_parses_and_preserves_the_complete_contract() -> None:
    result = RequirementAnalysisTaskExecutor._parse_completion(
        _completion(_ra1_payload()),
        analysis_schema_version="1.0",
        analysis_contract_version="requirement-analysis-1.0",
        requirement_context=_ra1_context(),
    )

    assert result["analysis_contract_version"] == "requirement-analysis-1.0"
    assert result["analysis_schema_version"] == "1.0"
    assert result["analysis_result"] == _ra1_payload()["analysis_result"]
    assert result["questions"] == _ra1_payload()["questions"]


def test_ra1_executor_rejects_invalid_business_contract() -> None:
    payload = _ra1_payload()
    questions = cast(list[dict[str, object]], payload["questions"])
    questions[0]["evidence"] = []

    with pytest.raises(ProviderResponseError, match="Requirement Analysis 1.0"):
        RequirementAnalysisTaskExecutor._parse_completion(
            _completion(payload),
            analysis_schema_version="1.0",
            analysis_contract_version="requirement-analysis-1.0",
        )


@pytest.mark.asyncio
async def test_ra1_result_writer_persists_full_question_and_payload_hash() -> None:
    organization_id = uuid4()
    project_id = uuid4()
    task_id = uuid4()
    analysis_id = uuid4()
    prompt_version_id = uuid4()
    prompt_template_id = uuid4()
    document_version_id = uuid4()
    document_id = uuid4()
    requirement_text = "需求原文：签到日边界未定义。"
    source_sha256 = hashlib.sha256(requirement_text.encode("utf-8")).hexdigest()
    context_text = _ra1_context(
        str(document_version_id),
        source_name="签到需求",
        source_version="3",
        location=f"document_version:{document_version_id}",
        content=requirement_text,
    )
    analysis = SimpleNamespace(
        id=analysis_id,
        ai_task_id=task_id,
        prompt_version_id=prompt_version_id,
        organization_id=organization_id,
        project_id=project_id,
        document_version_id=document_version_id,
        requirement_document_id=document_id,
        source_content_sha256=source_sha256,
        status="running",
        analysis_contract_version="requirement-analysis-1.0",
        analysis_schema_version="1.0",
        analysis_result=None,
        analysis_sha256=None,
        finished_at=None,
    )
    source_version = SimpleNamespace(
        version_no=3,
        extracted_text=requirement_text,
        content_sha256=source_sha256,
    )
    source_document = SimpleNamespace(title="签到需求")
    session = SimpleNamespace(
        scalar=AsyncMock(
            side_effect=[analysis, prompt_template_id, source_version, source_document]
        ),
        add=Mock(),
    )
    raw_payload = _ra1_payload(
        str(document_version_id),
        source_name="签到需求",
        source_version="3",
        location=f"document_version:{document_version_id}",
    )
    result = RequirementAnalysisTaskExecutor._parse_completion(
        _completion(raw_payload),
        analysis_schema_version="1.0",
        analysis_contract_version="requirement-analysis-1.0",
        requirement_context=context_text,
    )

    await RequirementAnalysisResultWriter().apply(
        session,  # type: ignore[arg-type]
        SimpleNamespace(
            id=task_id,
            organization_id=organization_id,
            business_id=analysis_id,
            prompt_version_id=prompt_version_id,
            execution_snapshot={
                "analysis_id": str(analysis_id),
                "analysis_contract_version": "requirement-analysis-1.0",
                "analysis_schema_version": "1.0",
                "prompt_version_id": str(prompt_version_id),
                "prompt_template_id": str(prompt_template_id),
                "prompt_contract_version": REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1,
                "system_prompt_version": SYSTEM_PROMPT_VERSION_V1,
                "system_prompt_text": SYSTEM_PROMPT_V1,
                "user_prompt_version": USER_PROMPT_VERSION_V1,
                "prompt_text": USER_PROMPT_TEMPLATE_V1,
                "requirement_context": context_text,
                "requirement_text": requirement_text,
                "source_content_sha256": source_sha256,
            },
        ),  # type: ignore[arg-type]
        outcome="succeeded",
        result=result,
    )

    assert analysis.status == "succeeded"
    assert analysis.analysis_result == raw_payload["analysis_result"]
    persisted_question = session.add.call_args.args[0]
    assert persisted_question.question_key == "Q001"
    assert persisted_question.question_type == "requirement_clarification"
    assert persisted_question.related_rule_ids == []
    assert persisted_question.impact is None
    assert persisted_question.contract_payload == raw_payload["questions"][0]
    expected_hash = hashlib.sha256(
        json.dumps(
            raw_payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    assert analysis.analysis_sha256 == expected_hash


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
    analysis_id = uuid4()
    prompt_version_id = uuid4()
    prompt_template_id = uuid4()
    analysis = SimpleNamespace(
        id=analysis_id,
        ai_task_id=task_id,
        prompt_version_id=prompt_version_id,
        organization_id=organization_id,
        project_id=project_id,
        document_version_id=uuid4(),
        status="running",
        analysis_contract_version=None,
        analysis_schema_version="2.0",
        analysis_result=None,
        analysis_sha256=None,
        finished_at=None,
    )
    source_version = SimpleNamespace(extracted_text="玩家每日领取签到奖励。")
    session = SimpleNamespace(
        scalar=AsyncMock(side_effect=[analysis, prompt_template_id, source_version]),
        add=Mock(),
    )
    result = RequirementAnalysisTaskExecutor._parse_completion(
        _completion(_payload()),
        analysis_schema_version="2.0",
        requirement_text=source_version.extracted_text,
    )

    await RequirementAnalysisResultWriter().apply(
        session,  # type: ignore[arg-type]
        SimpleNamespace(
            id=task_id,
            organization_id=organization_id,
            business_id=analysis_id,
            prompt_version_id=prompt_version_id,
            execution_snapshot={
                "analysis_id": str(analysis_id),
                "analysis_contract_version": None,
                "analysis_schema_version": "2.0",
                "prompt_version_id": str(prompt_version_id),
                "prompt_template_id": str(prompt_template_id),
            },
        ),  # type: ignore[arg-type]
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


@pytest.mark.asyncio
async def test_result_writer_rejects_contract_identity_mismatch_before_write() -> None:
    organization_id = uuid4()
    analysis_id = uuid4()
    task_id = uuid4()
    analysis = SimpleNamespace(
        id=analysis_id,
        ai_task_id=task_id,
        organization_id=organization_id,
        project_id=uuid4(),
        document_version_id=uuid4(),
        status="running",
        analysis_contract_version=None,
        analysis_schema_version="1.0",
        prompt_version_id=uuid4(),
        analysis_result=None,
        analysis_sha256=None,
        finished_at=None,
    )
    session = SimpleNamespace(scalar=AsyncMock(return_value=analysis), add=Mock())
    task = SimpleNamespace(
        id=task_id,
        organization_id=organization_id,
        business_id=analysis_id,
        prompt_version_id=analysis.prompt_version_id,
        execution_snapshot={
            "analysis_id": str(analysis_id),
            "analysis_contract_version": "unexpected-contract",
            "analysis_schema_version": "1.0",
            "prompt_version_id": str(analysis.prompt_version_id),
            "prompt_template_id": str(uuid4()),
        },
    )

    with pytest.raises(RuntimeError, match="contract identity"):
        await RequirementAnalysisResultWriter().apply(
            session,  # type: ignore[arg-type]
            task,  # type: ignore[arg-type]
            outcome="failed",
            result=None,
        )
