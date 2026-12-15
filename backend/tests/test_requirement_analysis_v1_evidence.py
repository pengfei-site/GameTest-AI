from __future__ import annotations

from typing import Any

import pytest

from app.requirements.analysis_evidence_v1 import (
    RequirementAnalysisV1EvidenceSourceError,
    validate_requirement_analysis_v1_evidence_sources,
)
from app.requirements.analysis_schema_v1 import RequirementAnalysisV1Payload


def _source(
    *,
    source_id: str = "REQ001",
    source_name: str = "签到需求",
    source_version: str = "1",
    location: str = "document_version:REQ001",
    content: str = "玩家每日最多领取一次签到奖励。",
    source_type: str = "requirement_text",
) -> dict[str, Any]:
    return {
        "source_type": source_type,
        "source_ref": {
            "source_id": source_id,
            "source_name": source_name,
            "source_version": source_version,
            "location": location,
        },
        "content": content,
    }


def _payload(
    *,
    source_type: str = "requirement_text",
    source_ref: dict[str, str] | None = None,
    excerpt: str = "每日最多领取一次",
) -> RequirementAnalysisV1Payload:
    return RequirementAnalysisV1Payload.model_validate(
        {
            "schema_version": "1.0",
            "analysis_result": {
                "module": "签到系统",
                "summary": "玩家每日领取签到奖励。",
                "business_rules": [
                    {
                        "status": "confirmed",
                        "business_rule_id": "BR001",
                        "evidence": [
                            {
                                "evidence_id": "EV001",
                                "source_type": source_type,
                                "source_ref": source_ref
                                or {
                                    "source_id": "REQ001",
                                    "source_name": "签到需求",
                                    "source_version": "1",
                                    "location": "document_version:REQ001",
                                },
                                "excerpt": excerpt,
                                "reasoning": "原文直接规定每日最多领取一次。",
                                "missing_information": [],
                                "impact": "确定签到奖励领取次数。",
                            }
                        ],
                        "related_refs": [],
                        "rule_name": "每日领取次数",
                        "description": "玩家每日最多领取一次签到奖励。",
                        "conditions": {"logic": "all", "items": []},
                        "expected_behavior": "同一签到日最多发放一次奖励。",
                    }
                ],
                "preconditions": [],
                "states": [],
                "state_transitions": [],
                "numeric_constraints": [],
                "exception_cases": [],
                "non_functional_requirements": [],
                "design_risks": [],
                "analysis_warnings": [],
            },
            "questions": [],
        }
    )


def _context() -> dict[str, Any]:
    return {
        "requirement_source": _source(),
        "project_context_sources": [
            _source(
                source_id="CTX001",
                source_name="项目背景",
                source_version="v3",
                location="背景资料第 2 节",
                content="签到功能属于每日活跃系统。",
                source_type="project_context",
            )
        ],
        "confirmed_clarifications": [
            _source(
                source_id="EVT001",
                source_name="已确认需求补充：Q001",
                source_version="revision-2",
                location="question:Q001/event:EVT001",
                content="签到重置时区为 UTC+8。",
                source_type="project_context",
            )
        ],
    }


def test_requirement_text_evidence_must_match_frozen_source_exactly() -> None:
    validate_requirement_analysis_v1_evidence_sources(_payload(), _context())

    with pytest.raises(RequirementAnalysisV1EvidenceSourceError, match="not present"):
        validate_requirement_analysis_v1_evidence_sources(
            _payload(excerpt="每日最多领取十次"), _context()
        )


def test_evidence_cannot_reference_a_source_outside_the_snapshot() -> None:
    with pytest.raises(
        RequirementAnalysisV1EvidenceSourceError, match="outside the frozen context"
    ):
        validate_requirement_analysis_v1_evidence_sources(
            _payload(
                source_ref={
                    "source_id": "UNKNOWN",
                    "source_name": "未知来源",
                    "source_version": "1",
                    "location": "未知位置",
                }
            ),
            _context(),
        )


def test_project_context_and_confirmed_clarification_are_valid_evidence_sources() -> None:
    context = _context()
    project_source = context["project_context_sources"][0]
    project_payload = _payload(
        source_type="project_context",
        source_ref=project_source["source_ref"],
        excerpt="签到功能属于每日活跃系统。",
    )
    validate_requirement_analysis_v1_evidence_sources(project_payload, context)

    clarification = context["confirmed_clarifications"][0]
    clarification_payload = _payload(
        source_type="project_context",
        source_ref=clarification["source_ref"],
        excerpt="签到重置时区为 UTC+8。",
    )
    validate_requirement_analysis_v1_evidence_sources(clarification_payload, context)


def test_analysis_inference_must_still_trace_to_a_real_input_source() -> None:
    validate_requirement_analysis_v1_evidence_sources(
        _payload(source_type="analysis_inference", excerpt="每日最多领取一次"),
        _context(),
    )
