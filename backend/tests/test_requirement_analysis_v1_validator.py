from __future__ import annotations

from copy import deepcopy

from app.requirements.analysis_schema_v1 import RequirementAnalysisV1Payload
from app.requirements.analysis_validator_v1 import RequirementAnalysisV1BusinessValidator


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


def _evidence(
    evidence_id: str = "EV001",
    *,
    excerpt: str = "每日可领取一次奖励",
    source_id: str = "SRC001",
    source_name: str = "需求说明",
    source_version: str = "unspecified",
) -> dict[str, object]:
    return {
        "evidence_id": evidence_id,
        "source_type": "requirement_text",
        "source_ref": {
            "source_id": source_id,
            "source_name": source_name,
            "source_version": source_version,
            "location": "第 1 节",
        },
        "excerpt": excerpt,
        "reasoning": "该摘录直接说明每日领取次数。",
        "missing_information": [],
        "impact": "支持每日领取次数规则。",
    }


def _rule(
    object_id: str = "BR001",
    *,
    status: str = "confirmed",
    evidence: list[dict[str, object]] | None = None,
    related_refs: list[dict[str, str]] | None = None,
) -> dict[str, object]:
    return {
        "status": status,
        "business_rule_id": object_id,
        "evidence": evidence if evidence is not None else [_evidence()],
        "related_refs": related_refs if related_refs is not None else [],
        "rule_name": "每日领取次数",
        "description": "玩家每日最多领取一次奖励。",
        "conditions": {"logic": "all", "items": []},
        "expected_behavior": "每日最多发放一次奖励。",
    }


def _question(
    question_id: str = "Q001",
    related_refs: list[dict[str, str]] | None = None,
) -> dict[str, object]:
    return {
        "question_id": question_id,
        "question_text": "签到日按哪个时区计算？",
        "question_type": "requirement_clarification",
        "related_refs": related_refs if related_refs is not None else [],
        "impact": "影响每日签到边界判断。",
        "suggested_resolution": "请确认签到重置时区。",
        "evidence": [_evidence("EV010", excerpt="签到日边界未定义")],
    }


def _validate(raw: dict[str, object]) -> list[dict[str, object]]:
    payload = RequirementAnalysisV1Payload.model_validate(raw)
    return RequirementAnalysisV1BusinessValidator().validate(payload)


def _codes(errors: list[dict[str, object]]) -> set[str]:
    return {str(item["code"]) for item in errors}


def test_empty_collections_and_valid_confirmed_object_pass() -> None:
    assert _validate(_payload()) == []

    payload = _payload()
    payload["analysis_result"]["business_rules"] = [_rule()]
    assert _validate(payload) == []


def test_needs_confirmation_object_requires_question_reference() -> None:
    payload = _payload()
    payload["analysis_result"]["business_rules"] = [_rule(status="needs_confirmation")]
    assert "NEEDS_CONFIRMATION_WITHOUT_QUESTION" in _codes(_validate(payload))

    payload["questions"] = [
        _question(related_refs=[{"object_type": "business_rules", "object_id": "BR001"}])
    ]
    assert _validate(payload) == []


def test_confirmed_object_requires_direct_evidence() -> None:
    inferred = _evidence()
    inferred["source_type"] = "analysis_inference"
    payload = _payload()
    payload["analysis_result"]["business_rules"] = [_rule(evidence=[inferred])]
    assert "CONFIRMED_WITHOUT_DIRECT_EVIDENCE" in _codes(_validate(payload))


def test_related_refs_must_exist_be_typed_and_not_self_reference() -> None:
    payload = _payload()
    payload["analysis_result"]["business_rules"] = [
        _rule(related_refs=[{"object_type": "states", "object_id": "ST999"}])
    ]
    assert "RELATED_REF_TARGET_NOT_FOUND" in _codes(_validate(payload))

    payload["analysis_result"]["business_rules"] = [
        _rule(related_refs=[{"object_type": "states", "object_id": "BAD001"}])
    ]
    assert "RELATED_REF_ID_FORMAT_INVALID" in _codes(_validate(payload))

    payload["analysis_result"]["business_rules"] = [
        _rule(related_refs=[{"object_type": "business_rules", "object_id": "BR001"}])
    ]
    assert "RELATED_REF_SELF_REFERENCE" in _codes(_validate(payload))


def test_related_refs_must_not_repeat() -> None:
    ref = {"object_type": "states", "object_id": "ST001"}
    payload = _payload()
    payload["analysis_result"]["states"] = [
        {
            "status": "confirmed",
            "state_id": "ST001",
            "evidence": [_evidence()],
            "related_refs": [],
            "state_name": "已签到",
            "description": "玩家当天已经完成签到。",
            "state_conditions": {"logic": "all", "items": []},
            "applicable_scope": "每日签到",
        }
    ]
    payload["analysis_result"]["business_rules"] = [_rule(related_refs=[ref, ref])]
    assert "DUPLICATE_RELATED_REF" in _codes(_validate(payload))


def test_state_transition_refs_must_resolve_and_be_distinct() -> None:
    payload = _payload()
    payload["analysis_result"]["state_transitions"] = [
        {
            "status": "confirmed",
            "transition_id": "TR001",
            "evidence": [_evidence()],
            "related_refs": [],
            "transition_name": "完成签到",
            "from_state_ref": "ST001",
            "to_state_ref": "ST001",
            "trigger_conditions": {"logic": "all", "items": []},
            "expected_behavior": "进入已签到状态。",
        }
    ]
    assert "STATE_REF_TARGET_NOT_FOUND" in _codes(_validate(payload))
    assert "STATE_TRANSITION_SELF_LOOP" in _codes(_validate(payload))


def test_evidence_id_must_be_globally_consistent_and_reused_exactly() -> None:
    payload = _payload()
    payload["analysis_result"]["business_rules"] = [_rule()]
    payload["analysis_result"]["preconditions"] = [
        {
            "status": "confirmed",
            "precondition_id": "PRE001",
            "evidence": [_evidence(excerpt="另一段摘录")],
            "related_refs": [],
            "precondition_name": "玩家已登录",
            "description": "玩家已登录。",
            "conditions": {"logic": "all", "items": []},
            "applicable_scope": "签到功能",
        }
    ]
    assert "EVIDENCE_ID_CONTENT_MISMATCH" in _codes(_validate(payload))

    payload["analysis_result"]["preconditions"][0]["evidence"] = [_evidence("EV002")]
    assert "DUPLICATE_EVIDENCE_DIFFERENT_ID" in _codes(_validate(payload))


def test_source_ref_identity_is_consistent_within_one_analysis() -> None:
    payload = _payload()
    payload["analysis_result"]["business_rules"] = [_rule()]
    payload["analysis_result"]["preconditions"] = [
        {
            "status": "confirmed",
            "precondition_id": "PRE001",
            "evidence": [_evidence(source_name="不同来源名称")],
            "related_refs": [],
            "precondition_name": "玩家已登录",
            "description": "玩家已登录。",
            "conditions": {"logic": "all", "items": []},
            "applicable_scope": "签到功能",
        }
    ]
    assert "SOURCE_REF_IDENTITY_MISMATCH" in _codes(_validate(payload))


def _numeric(
    numeric_id: str,
    *,
    unit: str = "count",
    operator: str | None = "eq",
    value: int | float | None = 1,
    range_value: dict[str, object] | None = None,
) -> dict[str, object]:
    item: dict[str, object] = {
        "status": "confirmed",
        "numeric_constraint_id": numeric_id,
        "evidence": [_evidence()],
        "related_refs": [],
        "subject": "玩家",
        "attribute": "每日领取次数",
        "scope": "每日",
        "unit": unit,
    }
    if operator is not None:
        item["operator"] = operator
        item["value"] = value
    if range_value is not None:
        item["range"] = range_value
    return item


def test_numeric_constraints_detect_supported_unit_duplicates() -> None:
    payload = _payload()
    payload["analysis_result"]["numeric_constraints"] = [
        _numeric("NUM001", unit="percent", value=100),
        _numeric("NUM002", unit="ratio", value=1),
    ]
    assert "DUPLICATE_NUMERIC_CONSTRAINT" in _codes(_validate(payload))


def test_numeric_single_value_and_equal_closed_range_are_equivalent() -> None:
    payload = _payload()
    payload["analysis_result"]["numeric_constraints"] = [
        _numeric("NUM001", value=5),
        _numeric(
            "NUM002",
            operator=None,
            value=None,
            range_value={"min": 5, "max": 5, "min_inclusive": True, "max_inclusive": True},
        ),
    ]
    assert "DUPLICATE_NUMERIC_CONSTRAINT" in _codes(_validate(payload))


def test_numeric_operator_and_range_must_describe_same_set() -> None:
    payload = _payload()
    payload["analysis_result"]["numeric_constraints"] = [
        _numeric(
            "NUM001",
            value=5,
            range_value={"min": 5, "max": 6, "min_inclusive": True, "max_inclusive": True},
        )
    ]
    assert "NUMERIC_EXPRESSION_CONFLICT" in _codes(_validate(payload))


def _state(state_id: str) -> dict[str, object]:
    return {
        "status": "confirmed",
        "state_id": state_id,
        "evidence": [_evidence()],
        "related_refs": [],
        "state_name": f"状态{state_id}",
        "description": "签到状态。",
        "state_conditions": {"logic": "all", "items": []},
        "applicable_scope": "签到功能",
    }


def _transition(transition_id: str) -> dict[str, object]:
    return {
        "status": "confirmed",
        "transition_id": transition_id,
        "evidence": [_evidence()],
        "related_refs": [],
        "transition_name": "开始签到",
        "from_state_ref": "ST001",
        "to_state_ref": "ST002",
        "trigger_conditions": {"logic": "all", "items": []},
        "expected_behavior": "进入已签到状态。",
    }


def test_duplicate_transitions_require_same_states_conditions_and_behavior() -> None:
    payload = _payload()
    payload["analysis_result"]["states"] = [_state("ST001"), _state("ST002")]
    payload["analysis_result"]["state_transitions"] = [_transition("TR001"), _transition("TR002")]
    assert "DUPLICATE_STATE_TRANSITION" in _codes(_validate(payload))


def test_duplicate_warnings_and_ids_are_reported() -> None:
    warning = {
        "warning_id": "W001",
        "category": "insufficient_evidence",
        "description": "缺少重置时间。",
        "related_refs": [],
        "severity": "medium",
    }
    payload = _payload()
    payload["analysis_result"]["analysis_warnings"] = [
        warning,
        {**deepcopy(warning), "warning_id": "W002"},
    ]
    assert "DUPLICATE_WARNING" in _codes(_validate(payload))

    payload["analysis_result"]["analysis_warnings"][1]["warning_id"] = "W001"
    assert "DUPLICATE_WARNING_ID" in _codes(_validate(payload))


def test_duplicate_business_object_ids_are_reported() -> None:
    payload = _payload()
    payload["analysis_result"]["business_rules"] = [_rule(), _rule()]
    assert "DUPLICATE_OBJECT_ID" in _codes(_validate(payload))
