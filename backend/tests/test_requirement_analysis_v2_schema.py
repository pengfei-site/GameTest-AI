import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.requirements.analysis_schema_v2 import (
    RequirementAnalysisV2Payload,
    requirement_analysis_v2_json_schema,
    validate_requirement_analysis_v2_evidence,
)


def _payload() -> dict[str, object]:
    return {
        "analysis_result": {
            "module": "签到系统",
            "summary": "玩家每日领取签到奖励，连续签到七天获得额外奖励。",
            "business_rules": [
                {
                    "status": "confirmed",
                    "rule_id": "R001",
                    "rule_text": "每日最多领取一次签到奖励",
                    "source_text": "每天可以领取一次签到奖励",
                },
                {
                    "status": "confirmed",
                    "rule_id": "R002",
                    "rule_text": "连续签到七天获得额外奖励",
                    "source_text": "连续签到七天可以获得额外奖励",
                },
            ],
            "preconditions": [
                {
                    "status": "needs_confirmation",
                    "condition_id": "PC001",
                    "description": "玩家进入签到功能",
                    "source_text": "签到奖励",
                }
            ],
            "states": [
                {
                    "status": "confirmed",
                    "state_id": "S001",
                    "state_name": "已签到",
                    "description": "玩家当天已经完成签到",
                    "source_text": "每天可以领取一次签到奖励",
                }
            ],
            "numeric_constraints": [
                {
                    "constraint_id": "NC001",
                    "name": "连续签到天数",
                    "value": 7,
                    "unit": "天",
                    "operator": "equal",
                    "description": "连续签到七天触发额外奖励",
                    "source_text": "连续签到七天可以获得额外奖励",
                }
            ],
            "exception_cases": [
                {
                    "status": "needs_confirmation",
                    "exception_id": "E001",
                    "description": "签到中断后的处理",
                    "trigger_condition": "当天没有签到",
                    "expected_behavior": "",
                    "source_text": "当天没有签到，则连续签到次数清零",
                }
            ],
            "non_functional_requirements": [
                {
                    "status": "confirmed",
                    "requirement_id": "NFR001",
                    "category": "performance",
                    "description": "签到请求应在两秒内完成",
                    "acceptance_criteria": "响应时间不超过两秒",
                    "source_text": "签到请求应在两秒内完成",
                }
            ],
            "design_intents": [
                {
                    "status": "confirmed",
                    "intent_id": "DI001",
                    "description": "通过连续签到奖励鼓励玩家保持每日参与",
                    "target_player_segments": [],
                    "intended_outcome": "玩家持续参与签到",
                    "source_text": "连续签到七天可以获得额外奖励",
                }
            ],
            "design_risks": [
                {
                    "status": "needs_confirmation",
                    "risk_id": "DR001",
                    "category": "progression_value_gap",
                    "description": "连续签到中断可能导致玩家成长收益预期落差",
                    "trigger_condition": "连续签到未达到七天",
                    "affected_player_segments": [],
                    "potential_impact": "玩家可能感受到额外奖励获取不稳定",
                    "related_intent_ids": ["DI001"],
                    "related_source_ids": ["R002", "NC001"],
                    "source_text": "连续签到七天可以获得额外奖励",
                }
            ],
            "design_intents": [
                {
                    "status": "confirmed",
                    "intent_id": "DI001",
                    "description": "通过连续签到奖励鼓励玩家保持每日参与",
                    "target_player_segments": [],
                    "intended_outcome": "玩家持续参与签到",
                    "source_text": "连续签到七天可以获得额外奖励",
                }
            ],
            "design_risks": [
                {
                    "status": "needs_confirmation",
                    "risk_id": "DR001",
                    "category": "progression_value_gap",
                    "description": "连续签到中断可能导致玩家成长收益预期落差",
                    "trigger_condition": "连续签到未达到七天",
                    "affected_player_segments": [],
                    "potential_impact": "玩家可能感受到额外奖励获取不稳定",
                    "related_intent_ids": ["DI001"],
                    "related_source_ids": ["R002", "NC001"],
                    "source_text": "连续签到七天可以获得额外奖励",
                }
            ],
            "analysis_warnings": [
                {
                    "warning_id": "W001",
                    "category": "incomplete_rule",
                    "description": "需求没有说明签到日的时区边界",
                    "related_ids": ["R002", "Q001"],
                    "source_text": "",
                    "severity": "medium",
                }
            ],
        },
        "questions": [
            {
                "question_id": "Q001",
                "question_text": "跨自然日的判定依据是什么？",
                "question_type": "missing_information",
                "related_rule_ids": ["R002"],
                "source_text": "",
                "impact": "medium",
                "suggested_resolution": "确认签到日的时区和重置时间。",
            }
        ],
    }


def test_accept_valid_requirement_analysis_v2_payload() -> None:
    parsed = RequirementAnalysisV2Payload.model_validate(_payload())

    assert parsed.analysis_result.business_rules[0].rule_id == "R001"
    assert parsed.questions[0].question_id == "Q001"\n    assert parsed.analysis_result.design_intents[0].intent_id == "DI001"\n    assert parsed.analysis_result.design_risks[0].risk_id == "DR001"\n    assert parsed.analysis_result.design_intents[0].intent_id == "DI001"\n    assert parsed.analysis_result.design_risks[0].risk_id == "DR001"


def test_reject_unknown_fields_at_every_model_level() -> None:
    payload = _payload()
    payload["analysis_result"]["unexpected"] = "not allowed"  # type: ignore[index]

    with pytest.raises(ValidationError):
        RequirementAnalysisV2Payload.model_validate(payload)


def test_reject_missing_top_level_collection() -> None:
    payload = _payload()
    del payload["questions"]

    with pytest.raises(ValidationError):
        RequirementAnalysisV2Payload.model_validate(payload)


def test_reject_duplicate_identifiers() -> None:
    payload = _payload()
    payload["analysis_result"]["business_rules"].append(  # type: ignore[index,union-attr]
        dict(payload["analysis_result"]["business_rules"][0])  # type: ignore[index]
    )

    with pytest.raises(ValidationError, match="identifiers must be unique"):
        RequirementAnalysisV2Payload.model_validate(payload)


def test_reject_question_reference_to_unknown_rule() -> None:
    payload = _payload()
    payload["questions"][0]["related_rule_ids"] = ["R999"]  # type: ignore[index]

    with pytest.raises(ValidationError, match="references unknown rules"):
        RequirementAnalysisV2Payload.model_validate(payload)


def test_reject_design_risk_reference_to_unknown_intent() -> None:
    payload = _payload()
    payload["analysis_result"]["design_risks"][0]["related_intent_ids"] = [  # type: ignore[index]
        "DI999"
    ]

    with pytest.raises(ValidationError, match="references unknown intents"):
        RequirementAnalysisV2Payload.model_validate(payload)


def test_reject_design_risk_reference_to_unknown_source() -> None:
    payload = _payload()
    payload["analysis_result"]["design_risks"][0]["related_source_ids"] = [  # type: ignore[index]
        "R999"
    ]

    with pytest.raises(ValidationError, match="references unknown sources"):
        RequirementAnalysisV2Payload.model_validate(payload)


def test_reject_design_risk_reference_to_unknown_intent() -> None:
    payload = _payload()
    payload["analysis_result"]["design_risks"][0]["related_intent_ids"] = [  # type: ignore[index]
        "DI999"
    ]

    with pytest.raises(ValidationError, match="references unknown intents"):
        RequirementAnalysisV2Payload.model_validate(payload)


def test_reject_design_risk_reference_to_unknown_source() -> None:
    payload = _payload()
    payload["analysis_result"]["design_risks"][0]["related_source_ids"] = [  # type: ignore[index]
        "R999"
    ]

    with pytest.raises(ValidationError, match="references unknown sources"):
        RequirementAnalysisV2Payload.model_validate(payload)


def test_reject_warning_reference_to_unknown_object() -> None:
    payload = _payload()
    payload["analysis_result"]["analysis_warnings"][0]["related_ids"] = [  # type: ignore[index]
        "R999"
    ]

    with pytest.raises(ValidationError, match="references unknown ids"):
        RequirementAnalysisV2Payload.model_validate(payload)


def test_numeric_range_requires_range_operator_and_ordered_bounds() -> None:
    payload = _payload()
    payload["analysis_result"]["numeric_constraints"][0].update(  # type: ignore[index]
        {
            "value": {
                "min": 10,
                "max": 20,
                "min_inclusive": True,
                "max_inclusive": False,
            },
            "operator": "range",
        }
    )
    RequirementAnalysisV2Payload.model_validate(payload)

    payload["analysis_result"]["numeric_constraints"][0]["value"]["min"] = 21  # type: ignore[index]
    with pytest.raises(ValidationError, match="numeric range min"):
        RequirementAnalysisV2Payload.model_validate(payload)


def test_reject_range_value_without_range_operator() -> None:
    payload = _payload()
    payload["analysis_result"]["numeric_constraints"][0]["value"] = {  # type: ignore[index]
        "min": 1,
        "max": 2,
        "min_inclusive": True,
        "max_inclusive": True,
    }

    with pytest.raises(ValidationError, match="requires operator=range"):
        RequirementAnalysisV2Payload.model_validate(payload)


def test_confirmed_exception_requires_trigger_and_expected_behavior() -> None:
    payload = _payload()
    exception_case = payload["analysis_result"]["exception_cases"][0]  # type: ignore[index]
    exception_case["status"] = "confirmed"  # type: ignore[index]

    with pytest.raises(ValidationError, match="confirmed exception requires"):
        RequirementAnalysisV2Payload.model_validate(payload)


def test_evidence_validator_accepts_whitespace_variation() -> None:
    parsed = RequirementAnalysisV2Payload.model_validate(_payload())
    requirement_text = (
        "每天可以领取一次签到奖励。\n"
        "连续签到七天可以获得额外奖励。\n"
        "当天没有签到，则连续签到次数清零。\n"
        "签到请求应在两秒内完成。"
    )

    validate_requirement_analysis_v2_evidence(parsed, requirement_text)


def test_evidence_validator_rejects_fabricated_source_excerpt() -> None:
    payload = _payload()
    payload["analysis_result"]["business_rules"][0]["source_text"] = (  # type: ignore[index]
        "玩家可以无限领取奖励"
    )
    parsed = RequirementAnalysisV2Payload.model_validate(payload)

    with pytest.raises(ValueError, match="source_text is not present"):
        validate_requirement_analysis_v2_evidence(parsed, "每天可以领取一次签到奖励。")


def test_committed_json_schema_matches_pydantic_contract_structure() -> None:
    schema_path = (
        Path(__file__).parents[1]
        / "app"
        / "requirements"
        / "schemas"
        / "requirement-analysis-v2.schema.json"
    )
    committed_schema = json.loads(schema_path.read_text(encoding="utf-8"))
    generated_schema = requirement_analysis_v2_json_schema()

    assert committed_schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert committed_schema["additionalProperties"] is False
    assert committed_schema["properties"].keys() == generated_schema["properties"].keys()
    assert committed_schema["required"] == generated_schema["required"]
    assert committed_schema["$defs"].keys() == generated_schema["$defs"].keys()

    for definition_name, generated_definition in generated_schema["$defs"].items():
        committed_definition = committed_schema["$defs"][definition_name]
        assert (
            committed_definition["properties"].keys() == generated_definition["properties"].keys()
        )
        assert committed_definition["required"] == generated_definition["required"]

    assert (
        committed_schema["$defs"]["NumericConstraintV2"]["allOf"]
        == generated_schema["$defs"]["NumericConstraintV2"]["allOf"]
    )
