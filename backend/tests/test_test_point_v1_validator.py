from __future__ import annotations

from copy import deepcopy

from app.test_points.validator_v1 import TestPointV1ContentValidator


def requirement_context() -> dict[str, object]:
    return {
        "analysis_result": {
            "business_rules": [
                {"rule_id": "R001", "rule_text": "收益按配置计算", "status": "confirmed"}
            ],
            "design_intents": [
                {
                    "intent_id": "DI001",
                    "description": "保持高投入玩家成长收益",
                    "status": "needs_confirmation",
                }
            ],
            "design_risks": [
                {
                    "risk_id": "DR001",
                    "description": "高低投入玩家收益差异可能失衡",
                    "status": "needs_confirmation",
                }
            ],
        }
    }


def valid_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "modules": [
            {
                "module_id": "MOD001",
                "module_name": "养成系统",
                "description": "玩家养成和成长收益",
            }
        ],
        "test_points": [
            {
                "point_id": "TP001",
                "module_id": "MOD001",
                "title": "养成收益计算",
                "objective": "验证养成投入与收益计算符合规则",
                "source_references": [
                    {"source_type": "business_rule", "source_id": "R001"},
                    {"source_type": "design_intent", "source_id": "DI001"},
                    {"source_type": "design_risk", "source_id": "DR001"},
                ],
                "classification_tags": ["numerical", "design_risk"],
                "test_dimensions": ["收益计算", "玩家分层差异"],
                "preconditions": [],
                "input_conditions": ["高投入玩家配置"],
                "expected_behavior": "收益符合对应设计预期",
                "priority": "P1",
            }
        ],
        "coverage_summary": {
            "source_coverage": [
                {
                    "source_type": "business_rule",
                    "source_id": "R001",
                    "coverage_status": "covered",
                    "test_point_ids": ["TP001"],
                    "reason": "",
                },
                {
                    "source_type": "design_intent",
                    "source_id": "DI001",
                    "coverage_status": "partially_covered",
                    "test_point_ids": ["TP001"],
                    "reason": "仍需补充低投入玩家配置组合",
                },
                {
                    "source_type": "design_risk",
                    "source_id": "DR001",
                    "coverage_status": "covered",
                    "test_point_ids": ["TP001"],
                    "reason": "",
                },
            ]
        },
    }


def validate(payload: dict[str, object] | None = None) -> dict[str, object]:
    return TestPointV1ContentValidator().validate(
        payload if payload is not None else valid_payload(),
        requirement_context(),
    )


def error_codes(report: dict[str, object]) -> set[str]:
    return {item["code"] for item in report["errors"]}  # type: ignore[index]


def test_valid_v1_payload_and_frozen_snapshot_pass() -> None:
    report = validate()
    assert report["passed"] is True
    assert report["result"] == "passed"
    assert report["total"] == 1


def test_needs_confirmation_sources_remain_referenceable() -> None:
    report = validate()
    assert report["passed"] is True


def test_unknown_source_reference_is_rejected() -> None:
    payload = valid_payload()
    point = payload["test_points"][0]  # type: ignore[index]
    point["source_references"][0]["source_id"] = "R999"  # type: ignore[index]
    report = validate(payload)
    assert "UNKNOWN_SOURCE_REFERENCE" in error_codes(report)


def test_source_type_cannot_resolve_against_another_source_collection() -> None:
    payload = valid_payload()
    point = payload["test_points"][0]  # type: ignore[index]
    point["source_references"][0] = {  # type: ignore[index]
        "source_type": "design_intent",
        "source_id": "R001",
    }
    report = validate(payload)
    assert report["passed"] is False


def test_missing_source_coverage_record_is_rejected() -> None:
    payload = valid_payload()
    payload["coverage_summary"]["source_coverage"].pop()  # type: ignore[index,union-attr]
    report = validate(payload)
    assert "SOURCE_COVERAGE_MISSING" in error_codes(report)


def test_fabricated_source_coverage_record_is_rejected() -> None:
    payload = valid_payload()
    payload["coverage_summary"]["source_coverage"].append(  # type: ignore[index,union-attr]
        {
            "source_type": "business_rule",
            "source_id": "R999",
            "coverage_status": "not_covered",
            "test_point_ids": [],
            "reason": "不存在于需求分析快照",
        }
    )
    report = validate(payload)
    assert "UNKNOWN_COVERAGE_SOURCE" in error_codes(report)


def test_coverage_must_list_every_test_point_that_references_source() -> None:
    payload = valid_payload()
    coverage = payload["coverage_summary"]["source_coverage"][0]  # type: ignore[index]
    coverage["test_point_ids"] = []
    coverage["coverage_status"] = "not_covered"
    coverage["reason"] = "错误声明"
    report = validate(payload)
    assert "COVERAGE_OMITS_REFERENCING_TEST_POINT" in error_codes(report)


def test_coverage_cannot_list_test_point_that_does_not_reference_source() -> None:
    payload = valid_payload()
    point = payload["test_points"][0]  # type: ignore[index]
    point["source_references"] = [
        {"source_type": "design_intent", "source_id": "DI001"},
        {"source_type": "design_risk", "source_id": "DR001"},
    ]
    report = validate(payload)
    assert "COVERAGE_REFERENCE_MISMATCH" in error_codes(report)


def test_coverage_cannot_reference_unknown_test_point() -> None:
    payload = valid_payload()
    coverage = payload["coverage_summary"]["source_coverage"][0]  # type: ignore[index]
    coverage["test_point_ids"] = ["TP999"]
    report = validate(payload)
    assert "UNKNOWN_COVERAGE_TEST_POINT" in error_codes(report)


def test_duplicate_ids_in_frozen_context_are_rejected() -> None:
    context = requirement_context()
    context["analysis_result"]["business_rules"].append(  # type: ignore[index,union-attr]
        {"rule_id": "R001", "rule_text": "重复规则"}
    )
    report = TestPointV1ContentValidator().validate(valid_payload(), context)
    assert "DUPLICATE_CONTEXT_SOURCE_ID" in error_codes(report)


def test_incomplete_frozen_context_is_rejected() -> None:
    context = requirement_context()
    del context["analysis_result"]["design_risks"]  # type: ignore[index]
    report = TestPointV1ContentValidator().validate(valid_payload(), context)
    assert "REQUIREMENT_CONTEXT_INVALID" in error_codes(report)


def test_legacy_payload_is_not_accepted_by_v1_validator() -> None:
    v1_payload = {"module": "养成系统", "points": []}
    report = TestPointV1ContentValidator().validate(v1_payload, requirement_context())
    assert report["passed"] is False
    assert "SCHEMA_VALIDATION_FAILED" in error_codes(report)


def test_similar_v1_points_produce_quality_warning_not_failure() -> None:
    payload = valid_payload()
    second = deepcopy(payload["test_points"][0])  # type: ignore[index]
    second["point_id"] = "TP002"
    second["title"] = "养成收益计算2"
    second["input_conditions"] = ["低投入玩家配置"]
    payload["test_points"].append(second)  # type: ignore[index]
    for item in payload["coverage_summary"]["source_coverage"]:  # type: ignore[index]
        item["test_point_ids"].append("TP002")
    report = validate(payload)
    assert report["passed"] is True
    assert report["warning_count"] + len(report["parameterized_candidates"]) > 0
