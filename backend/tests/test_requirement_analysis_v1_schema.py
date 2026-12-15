import json
from copy import deepcopy
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.requirements.analysis_schema_v1 import (
    RequirementAnalysisV1Payload,
    requirement_analysis_v1_json_schema,
)


def _payload() -> dict[str, object]:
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
        "questions": [],
    }


def _condition(
    logic: str = "all", items: list[dict[str, object]] | None = None
) -> dict[str, object]:
    return {"logic": logic, "items": items or []}


def _evidence() -> dict[str, object]:
    return {
        "evidence_id": "EV001",
        "source_type": "requirement_text",
        "source_ref": {
            "source_id": "SRC001",
            "source_name": "需求说明",
            "source_version": "unspecified",
            "location": "第 1 节",
        },
        "excerpt": "每日可领取一次奖励",
        "reasoning": "该摘录直接说明每日领取次数。",
        "missing_information": [],
        "impact": "支持每日领取次数规则。",
    }


def _business_rule() -> dict[str, object]:
    return {
        "status": "confirmed",
        "business_rule_id": "BR001",
        "evidence": [_evidence()],
        "related_refs": [],
        "rule_name": "每日领取次数",
        "description": "玩家每日最多领取一次奖励。",
        "conditions": _condition(),
        "expected_behavior": "每日最多发放一次奖励。",
    }


def test_accept_empty_optional_business_collections() -> None:
    parsed = RequirementAnalysisV1Payload.model_validate(_payload())
    assert parsed.schema_version == "1.0"
    assert parsed.analysis_result.state_transitions == []
    assert parsed.questions == []


def test_reject_missing_top_level_collection_and_unknown_fields() -> None:
    missing = _payload()
    del missing["questions"]
    with pytest.raises(ValidationError):
        RequirementAnalysisV1Payload.model_validate(missing)

    extra = _payload()
    extra["unexpected"] = True
    with pytest.raises(ValidationError):
        RequirementAnalysisV1Payload.model_validate(extra)


def test_reject_non_1_0_schema_version() -> None:
    payload = _payload()
    payload["schema_version"] = "2.0"
    with pytest.raises(ValidationError):
        RequirementAnalysisV1Payload.model_validate(payload)


def test_accept_valid_business_rule_and_reject_unknown_nested_fields() -> None:
    payload = _payload()
    payload["analysis_result"]["business_rules"] = [_business_rule()]
    parsed = RequirementAnalysisV1Payload.model_validate(payload)
    assert parsed.analysis_result.business_rules[0].business_rule_id == "BR001"

    invalid = deepcopy(payload)
    invalid["analysis_result"]["business_rules"][0]["extra"] = "forbidden"
    with pytest.raises(ValidationError):
        RequirementAnalysisV1Payload.model_validate(invalid)


@pytest.mark.parametrize(
    "operator,value",
    [
        ("eq", "active"),
        ("neq", False),
        ("gt", 3),
        ("gte", 3.5),
        ("in", ["a", "b"]),
        ("contains", "token"),
        ("not_contains", ["x", "y"]),
    ],
)
def test_accept_condition_operator_value_pairs(operator: str, value: object) -> None:
    item = {
        "condition_type": "player_state",
        "operator": operator,
        "description": "玩家状态满足指定条件。",
        "value": value,
    }
    payload = _payload()
    payload["analysis_result"]["business_rules"] = [
        {**_business_rule(), "conditions": _condition(items=[item])}
    ]
    RequirementAnalysisV1Payload.model_validate(payload)


def test_exists_operator_rejects_value_and_numeric_operator_rejects_numeric_string() -> None:
    exists_item = {
        "condition_type": "feature",
        "operator": "exists",
        "description": "功能配置存在。",
        "value": True,
    }
    payload = _payload()
    payload["analysis_result"]["business_rules"] = [
        {**_business_rule(), "conditions": _condition(items=[exists_item])}
    ]
    with pytest.raises(ValidationError, match="must not include value"):
        RequirementAnalysisV1Payload.model_validate(payload)

    numeric_item = {
        "condition_type": "count",
        "operator": "gt",
        "description": "数量大于阈值。",
        "value": "10",
    }
    payload["analysis_result"]["business_rules"] = [
        {**_business_rule(), "conditions": _condition(items=[numeric_item])}
    ]
    with pytest.raises(ValidationError):
        RequirementAnalysisV1Payload.model_validate(payload)


def test_any_empty_is_invalid_but_all_empty_is_valid() -> None:
    payload = _payload()
    payload["analysis_result"]["business_rules"] = [
        {**_business_rule(), "conditions": _condition("all")}
    ]
    RequirementAnalysisV1Payload.model_validate(payload)

    payload["analysis_result"]["business_rules"] = [
        {**_business_rule(), "conditions": _condition("any")}
    ]
    with pytest.raises(ValidationError, match="any logic"):
        RequirementAnalysisV1Payload.model_validate(payload)


def test_reject_duplicate_condition_items() -> None:
    item = {
        "condition_type": "player_level",
        "operator": "gte",
        "description": "等级达到要求。",
        "value": 10,
    }
    payload = _payload()
    payload["analysis_result"]["business_rules"] = [
        {**_business_rule(), "conditions": _condition(items=[item, item])}
    ]
    with pytest.raises(ValidationError, match="duplicate"):
        RequirementAnalysisV1Payload.model_validate(payload)


def test_evidence_source_type_shape_is_enforced() -> None:
    missing = {
        "evidence_id": "EV001",
        "source_type": "missing_evidence",
        "source_ref": None,
        "excerpt": "",
        "reasoning": "缺少奖励重置时间的资料。",
        "missing_information": ["奖励重置时间"],
        "impact": "无法确认每日奖励边界。",
    }
    payload = _payload()
    payload["analysis_result"]["business_rules"] = [
        {**_business_rule(), "status": "needs_confirmation", "evidence": [missing]}
    ]
    RequirementAnalysisV1Payload.model_validate(payload)

    invalid = deepcopy(payload)
    invalid["analysis_result"]["business_rules"][0]["evidence"][0]["excerpt"] = "虚构摘录"
    with pytest.raises(ValidationError, match="excerpt empty"):
        RequirementAnalysisV1Payload.model_validate(invalid)


def test_numeric_constraint_requires_valid_expression_and_range() -> None:
    numeric = {
        "status": "confirmed",
        "numeric_constraint_id": "NUM001",
        "evidence": [_evidence()],
        "related_refs": [],
        "subject": "玩家",
        "attribute": "每日领取次数",
        "scope": "每日",
        "unit": "count",
        "operator": "eq",
        "value": 1,
    }
    payload = _payload()
    payload["analysis_result"]["numeric_constraints"] = [numeric]
    RequirementAnalysisV1Payload.model_validate(payload)

    invalid = deepcopy(payload)
    invalid["analysis_result"]["numeric_constraints"][0]["value"] = "1"
    with pytest.raises(ValidationError):
        RequirementAnalysisV1Payload.model_validate(invalid)

    invalid = deepcopy(payload)
    invalid["analysis_result"]["numeric_constraints"][0].pop("operator")
    with pytest.raises(ValidationError, match="supplied together"):
        RequirementAnalysisV1Payload.model_validate(invalid)

    invalid = deepcopy(payload)
    item = invalid["analysis_result"]["numeric_constraints"][0]
    item.pop("operator")
    item.pop("value")
    item["range"] = {
        "min": 5,
        "max": 5,
        "min_inclusive": True,
        "max_inclusive": False,
    }
    with pytest.raises(ValidationError, match="both be inclusive"):
        RequirementAnalysisV1Payload.model_validate(invalid)


def test_question_requires_evidence_and_strict_question_type() -> None:
    question = {
        "question_id": "Q001",
        "question_text": "签到日按哪个时区计算？",
        "question_type": "requirement_clarification",
        "related_refs": [],
        "impact": "影响每日签到边界判断。",
        "suggested_resolution": "请确认签到重置时区。",
        "evidence": [],
    }
    payload = _payload()
    payload["questions"] = [question]
    with pytest.raises(ValidationError):
        RequirementAnalysisV1Payload.model_validate(payload)

    question["evidence"] = [_evidence()]
    question["question_type"] = "missing_information"
    with pytest.raises(ValidationError):
        RequirementAnalysisV1Payload.model_validate(payload)


def test_schema_generator_returns_draft_2020_12_and_strict_top_level() -> None:
    schema = requirement_analysis_v1_json_schema()
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["properties"]["schema_version"]["const"] == "1.0"
    assert schema["additionalProperties"] is False


def test_committed_json_schema_matches_pydantic_contract_structure() -> None:
    schema_path = (
        Path(__file__).parents[1]
        / "app"
        / "requirements"
        / "schemas"
        / "requirement-analysis-1.0.schema.json"
    )
    committed_schema = json.loads(schema_path.read_text(encoding="utf-8"))
    generated_schema = requirement_analysis_v1_json_schema()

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

    for definition_name in ("ConditionItem", "Conditions", "Evidence", "NumericConstraint"):
        assert (
            committed_schema["$defs"][definition_name]["allOf"]
            == generated_schema["$defs"][definition_name]["allOf"]
        )
