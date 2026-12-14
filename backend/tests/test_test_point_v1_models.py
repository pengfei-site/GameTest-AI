from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.test_points.models_v1 import TestPointV1Payload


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
                    "coverage_status": "not_covered",
                    "test_point_ids": [],
                    "reason": "缺少可验证的配置数据",
                },
            ]
        },
    }


def test_valid_test_point_v1_payload_is_accepted() -> None:
    parsed = TestPointV1Payload.model_validate(valid_payload())
    assert parsed.schema_version == "1.0"
    assert len(parsed.test_points) == 1


def test_unknown_fields_are_rejected() -> None:
    payload = valid_payload()
    payload["unexpected"] = True
    with pytest.raises(ValidationError):
        TestPointV1Payload.model_validate(payload)


def test_wrong_source_id_prefix_is_rejected() -> None:
    payload = valid_payload()
    point = payload["test_points"][0]  # type: ignore[index]
    point["source_references"][0]["source_id"] = "DI001"  # type: ignore[index]
    with pytest.raises(ValidationError):
        TestPointV1Payload.model_validate(payload)


def test_duplicate_classification_tags_are_rejected() -> None:
    payload = valid_payload()
    point = payload["test_points"][0]  # type: ignore[index]
    point["classification_tags"] = ["numerical", "numerical"]  # type: ignore[index]
    with pytest.raises(ValidationError):
        TestPointV1Payload.model_validate(payload)


def test_duplicate_source_references_are_rejected() -> None:
    payload = valid_payload()
    point = payload["test_points"][0]  # type: ignore[index]
    point["source_references"].append(  # type: ignore[index]
        {"source_type": "business_rule", "source_id": "R001"}
    )
    with pytest.raises(ValidationError):
        TestPointV1Payload.model_validate(payload)


def test_unknown_module_reference_is_rejected() -> None:
    payload = valid_payload()
    point = payload["test_points"][0]  # type: ignore[index]
    point["module_id"] = "MOD999"  # type: ignore[index]
    with pytest.raises(ValidationError):
        TestPointV1Payload.model_validate(payload)


def test_duplicate_module_ids_are_rejected() -> None:
    payload = valid_payload()
    payload["modules"].append(payload["modules"][0])  # type: ignore[index]
    with pytest.raises(ValidationError):
        TestPointV1Payload.model_validate(payload)


def test_duplicate_point_ids_are_rejected() -> None:
    payload = valid_payload()
    payload["test_points"].append(payload["test_points"][0])  # type: ignore[index]
    with pytest.raises(ValidationError):
        TestPointV1Payload.model_validate(payload)


@pytest.mark.parametrize(
    ("status", "point_ids", "reason"),
    [
        ("covered", ["TP001"], ""),
        ("partially_covered", ["TP001"], "未覆盖部分"),
        ("not_covered", [], "缺少验证数据"),
        ("not_applicable", [], "该来源不适用于当前模块"),
    ],
)
def test_coverage_status_semantics(
    status: str,
    point_ids: list[str],
    reason: str,
) -> None:
    payload = valid_payload()
    coverage = payload["coverage_summary"]["source_coverage"][0]  # type: ignore[index]
    coverage["coverage_status"] = status
    coverage["test_point_ids"] = point_ids
    coverage["reason"] = reason
    TestPointV1Payload.model_validate(payload)


def test_covered_requires_at_least_one_test_point() -> None:
    payload = valid_payload()
    coverage = payload["coverage_summary"]["source_coverage"][0]  # type: ignore[index]
    coverage["test_point_ids"] = []
    with pytest.raises(ValidationError):
        TestPointV1Payload.model_validate(payload)


def test_not_covered_requires_reason_and_no_test_points() -> None:
    payload = valid_payload()
    coverage = payload["coverage_summary"]["source_coverage"][0]  # type: ignore[index]
    coverage["coverage_status"] = "not_covered"
    coverage["test_point_ids"] = []
    coverage["reason"] = ""
    with pytest.raises(ValidationError):
        TestPointV1Payload.model_validate(payload)


def test_duplicate_coverage_sources_are_rejected() -> None:
    payload = valid_payload()
    coverage = payload["coverage_summary"]["source_coverage"]
    coverage.append(coverage[0])  # type: ignore[union-attr]
    with pytest.raises(ValidationError):
        TestPointV1Payload.model_validate(payload)


def test_legacy_fields_are_not_accepted_in_v1_point() -> None:
    payload = valid_payload()
    point = payload["test_points"][0]  # type: ignore[index]
    point["category"] = "positive"  # type: ignore[index]
    with pytest.raises(ValidationError):
        TestPointV1Payload.model_validate(payload)
