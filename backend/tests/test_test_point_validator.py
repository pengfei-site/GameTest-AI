from __future__ import annotations

import pytest

from app.test_points.validator import TestPointContentValidator


@pytest.fixture
def validator() -> TestPointContentValidator:
    return TestPointContentValidator()


@pytest.fixture
def requirement_context() -> dict[str, object]:
    return {
        "business_rules": [
            {
                "rule_id": "R1",
                "rule_text": "A player can claim a daily reward once per day.",
            },
            {
                "rule_id": "R2",
                "rule_text": "A reward cannot be claimed before reset.",
            },
        ]
    }


def _point(
    point_id: str = "TP001",
    *,
    requirement_id: str = "R1",
    title: str = "Claim daily reward",
    objective: str = "Verify a player can claim the daily reward",
    coverage: str = "Claim one reward during the current day",
    source_rule: str = "A player can claim a daily reward once per day.",
    category: str = "positive",
    priority: str = "P1",
) -> dict[str, str]:
    return {
        "point_id": point_id,
        "requirement_id": requirement_id,
        "category": category,
        "title": title,
        "test_objective": objective,
        "coverage_description": coverage,
        "priority": priority,
        "source_rule": source_rule,
    }


def _content(*points: dict[str, str]) -> dict[str, object]:
    return {"module": "Daily reward", "points": list(points)}


def test_valid_content_passes(
    validator: TestPointContentValidator,
    requirement_context: dict[str, object],
) -> None:
    report = validator.validate(_content(_point()), requirement_context)

    assert report["result"] == "passed"
    assert report["passed"] is True
    assert report["error_count"] == 0
    assert report["validator_name"] == "test_point_content"
    assert report["validator_version"] == "1.0.0"


@pytest.mark.parametrize(
    ("content", "error_code"),
    [
        (None, "CONTENT_NOT_OBJECT"),
        ({}, "MODULE_REQUIRED"),
        ({"module": "Daily reward"}, "POINTS_NOT_ARRAY"),
        ({"module": "Daily reward", "points": []}, "POINTS_EMPTY"),
        ({"module": "Daily reward", "points": ["not-an-object"]}, "POINT_NOT_OBJECT"),
    ],
)
def test_invalid_collection_shape_fails(
    validator: TestPointContentValidator,
    requirement_context: dict[str, object],
    content: object,
    error_code: str,
) -> None:
    report = validator.validate(content, requirement_context)

    assert report["result"] == "failed"
    assert report["passed"] is False
    assert error_code in {issue["code"] for issue in report["errors"]}


def test_missing_required_field_fails(
    validator: TestPointContentValidator,
    requirement_context: dict[str, object],
) -> None:
    point = _point()
    del point["test_objective"]

    report = validator.validate(_content(point), requirement_context)

    assert report["result"] == "failed"
    assert any(
        issue["code"] == "POINT_FIELD_REQUIRED" and issue["field"] == "test_objective"
        for issue in report["errors"]
    )


@pytest.mark.parametrize(
    ("field", "value", "error_code"),
    [
        ("category", "unsupported", "INVALID_CATEGORY"),
        ("priority", "P4", "INVALID_PRIORITY"),
    ],
)
def test_enum_values_are_enforced(
    validator: TestPointContentValidator,
    requirement_context: dict[str, object],
    field: str,
    value: str,
    error_code: str,
) -> None:
    point = _point()
    point[field] = value

    report = validator.validate(_content(point), requirement_context)

    assert error_code in {issue["code"] for issue in report["errors"]}


def test_duplicate_point_ids_fail(
    validator: TestPointContentValidator,
    requirement_context: dict[str, object],
) -> None:
    report = validator.validate(_content(_point("TP001"), _point("TP001")), requirement_context)

    assert "DUPLICATE_POINT_ID" in {issue["code"] for issue in report["errors"]}


def test_unknown_requirement_and_mismatched_source_rule_fail(
    validator: TestPointContentValidator,
    requirement_context: dict[str, object],
) -> None:
    unknown = _point("TP001", requirement_id="R404")
    mismatch = _point("TP002", source_rule="A different source rule")

    report = validator.validate(_content(unknown, mismatch), requirement_context)
    codes = {issue["code"] for issue in report["errors"]}

    assert "UNKNOWN_REQUIREMENT" in codes
    assert "SOURCE_RULE_MISMATCH" in codes


def test_invalid_requirement_context_fails(
    validator: TestPointContentValidator,
) -> None:
    report = validator.validate(_content(_point()), {"business_rules": "invalid"})

    assert "REQUIREMENT_CONTEXT_INVALID" in {
        issue["code"] for issue in report["errors"]
    }


def test_similar_points_produce_warning_without_failing(
    validator: TestPointContentValidator,
    requirement_context: dict[str, object],
) -> None:
    first = _point("TP001")
    second = _point("TP002")

    report = validator.validate(_content(first, second), requirement_context)

    assert report["result"] == "passed_with_warnings"
    assert report["passed"] is True
    assert report["warning_count"] == 1
    assert report["warnings"][0]["code"] == "POSSIBLE_DUPLICATE"


def test_different_numeric_inputs_are_reported_as_parameterized_candidate(
    validator: TestPointContentValidator,
    requirement_context: dict[str, object],
) -> None:
    first = _point(
        "TP001",
        title="Claim 1 daily reward",
        objective="Verify player claims 1 daily reward",
        coverage="Claim reward after 1 daily reset",
    )
    second = _point(
        "TP002",
        title="Claim 2 daily reward",
        objective="Verify player claims 2 daily reward",
        coverage="Claim reward after 2 daily reset",
    )

    report = validator.validate(_content(first, second), requirement_context)

    assert report["result"] in {"passed", "passed_with_warnings"}
    assert report["parameterized_candidates"]


def test_context_can_be_supplied_as_full_effective_snapshot(
    validator: TestPointContentValidator,
) -> None:
    context = {
        "analysis_result": {
            "business_rules": [
                {
                    "rule_id": "R1",
                    "rule_text": "A player can claim a daily reward once per day.",
                }
            ]
        },
        "document_version_id": "source-version",
    }

    report = validator.validate(_content(_point()), context)

    assert report["result"] == "passed"
