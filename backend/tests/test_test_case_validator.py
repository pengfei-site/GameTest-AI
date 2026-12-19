from __future__ import annotations

from app.test_cases.validator import TestCaseContentValidator
from app.test_points.service import _sha256


def _source() -> tuple[dict[str, object], dict[str, object]]:
    """构造具备真实 G6 字段语义的不可变来源 Snapshot 与业务规则上下文。"""
    context: dict[str, object] = {
        "business_rules": [{"rule_id": "R-LOGIN", "rule_text": "User can sign in"}]
    }
    content: dict[str, object] = {
        "module": "Account",
        "point_id": "TP-LOGIN",
        "requirement_id": "R-LOGIN",
        "category": "positive",
        "title": "User sign-in",
        "test_objective": "Verify a user can sign in",
        "coverage_description": "Valid credentials are accepted",
        "priority": "P1",
        "source_rule": "User can sign in",
    }
    snapshot: dict[str, object] = {
        "snapshot_id": "snapshot-1",
        "source_test_point_id": "point-1",
        "source_test_point_version_id": "version-1",
        "point_key": "TP-0001",
        "content_snapshot": content,
        "content_sha256": _sha256(content),
    }
    return snapshot, context


def _case() -> dict[str, object]:
    return {
        "title": "Sign in with valid credentials",
        "objective": "Verify that valid credentials authenticate the account",
        "steps": [
            {
                "step_no": 1,
                "action": "Open the sign-in page",
                "expected_result": "The sign-in page is displayed",
            },
            {
                "step_no": 2,
                "action": "Submit valid credentials",
                "expected_result": "The account is authenticated",
            },
        ],
        "postconditions": [],
        "priority": "P1",
    }


def _validate(output: object) -> dict[str, object]:
    snapshot, context = _source()
    return TestCaseContentValidator().validate(
        output,
        source_snapshot=snapshot,
        requirement_context=context,
    )


def _print_test_point(nodeid: str) -> None:
    print("测试点：G7-07 TestCase 确定性内容校验")
    print(f"pytest nodeid：{nodeid}")


def test_valid_case_is_normalized_with_defaults_and_stable_key() -> None:
    """合法 TestCase 应补齐默认字段并按 Item 内顺序生成稳定 case_key。"""
    nodeid = (
        "tests/test_test_case_validator.py::"
        "test_valid_case_is_normalized_with_defaults_and_stable_key"
    )
    _print_test_point(nodeid)
    report = _validate({"candidates": [_case()]})

    assert report["passed"] is True
    assert report["generated_count"] == 1
    cases = report["validated_cases"]
    assert isinstance(cases, list)
    assert cases[0] == {
        "case_key": "TC-0001",
        "content": {
            **_case(),
            "preconditions": [],
            "test_data": {},
        },
    }


def test_unknown_case_fields_are_rejected() -> None:
    """TestCase 顶层未定义字段必须被拒绝，不能静默写入 JSONB。"""
    nodeid = "tests/test_test_case_validator.py::test_unknown_case_fields_are_rejected"
    _print_test_point(nodeid)
    invalid = {**_case(), "untrusted_source_id": "forged"}
    report = _validate({"candidates": [invalid]})

    assert report["passed"] is False
    assert any(error["code"] == "CASE_UNKNOWN_FIELDS" for error in report["errors"])


def test_ai_cannot_forge_module_ownership_fields() -> None:
    """AI 不得输出模块 ID、Key、名称、OTHER 标记或旧式 module 展示字段。"""
    nodeid = "tests/test_test_case_validator.py::test_ai_cannot_forge_module_ownership_fields"
    _print_test_point(nodeid)
    forged_fields = {
        "module": "Refund",
        "module_id": "00000000-0000-0000-0000-000000000001",
        "module_key": "M-002",
        "module_name": "订单退款模块",
        "is_other": False,
    }
    report = _validate({"candidates": [{**_case(), **forged_fields}]})

    assert report["passed"] is False
    unknown_errors = [error for error in report["errors"] if error["code"] == "CASE_UNKNOWN_FIELDS"]
    assert len(unknown_errors) == 1
    assert set(unknown_errors[0]["fields"]) == set(forged_fields)
    assert report["validated_cases"] == []


def test_step_numbers_must_be_contiguous_and_start_at_one() -> None:
    """步骤编号必须从 1 连续递增，重复或跳号均应拒绝。"""
    nodeid = (
        "tests/test_test_case_validator.py::test_step_numbers_must_be_contiguous_and_start_at_one"
    )
    _print_test_point(nodeid)
    invalid = _case()
    invalid["steps"] = [
        {"step_no": 2, "action": "Submit credentials", "expected_result": "Rejected"}
    ]
    report = _validate({"candidates": [invalid]})

    assert report["passed"] is False
    assert any(error["code"] == "CASE_STEP_SEQUENCE_INVALID" for error in report["errors"])


def test_empty_model_result_is_valid_with_warning() -> None:
    """旧版语义：空候选属于合法结果，产生警告但不伪造用例。"""
    nodeid = "tests/test_test_case_validator.py::test_empty_model_result_is_valid_with_warning"
    _print_test_point(nodeid)
    report = _validate({"candidates": []})

    assert report["passed"] is True
    assert report["result"] == "passed_with_warnings"
    assert report["generated_count"] == 0
    assert any(warning["code"] == "TEST_CASES_EMPTY" for warning in report["warnings"])


def test_duplicate_case_content_within_item_is_rejected() -> None:
    """同一 Item 内重复的规范化 TestCase 内容必须拒绝。"""
    nodeid = (
        "tests/test_test_case_validator.py::test_duplicate_case_content_within_item_is_rejected"
    )
    _print_test_point(nodeid)
    report = _validate({"candidates": [_case(), _case()]})

    assert report["passed"] is False
    assert report["generated_count"] == 0
    assert any(error["code"] == "DUPLICATE_CASE" for error in report["errors"])


def test_snapshot_hash_mismatch_is_rejected() -> None:
    """来源 Snapshot 内容与冻结 SHA-256 不一致时不得通过校验。"""
    nodeid = "tests/test_test_case_validator.py::test_snapshot_hash_mismatch_is_rejected"
    _print_test_point(nodeid)
    snapshot, context = _source()
    snapshot["content_sha256"] = "0" * 64
    report = TestCaseContentValidator().validate(
        {"candidates": [_case()]},
        source_snapshot=snapshot,
        requirement_context=context,
    )

    assert report["passed"] is False
    assert any(error["code"] == "SOURCE_SNAPSHOT_HASH_MISMATCH" for error in report["errors"])


def test_snapshot_source_rule_must_match_frozen_business_rules() -> None:
    """来源 TestPoint 的 requirement_id 与 source_rule 必须匹配冻结 business_rules。"""
    nodeid = (
        "tests/test_test_case_validator.py::"
        "test_snapshot_source_rule_must_match_frozen_business_rules"
    )
    _print_test_point(nodeid)
    snapshot, context = _source()
    content = dict(snapshot["content_snapshot"])
    content["source_rule"] = "Different rule"
    snapshot["content_snapshot"] = content
    snapshot["content_sha256"] = _sha256(content)
    report = TestCaseContentValidator().validate(
        {"candidates": [_case()]},
        source_snapshot=snapshot,
        requirement_context=context,
    )

    assert report["passed"] is False
    assert any(error["code"] == "SOURCE_TEST_POINT_INVALID" for error in report["errors"])


def test_each_step_requires_its_own_expected_result() -> None:
    invalid = _case()
    invalid["steps"] = [
        {"step_no": 1, "action": "Open the sign-in page", "expected_result": "Page shown"},
        {"step_no": 2, "action": "Submit valid credentials"},
    ]
    report = _validate({"candidates": [invalid]})
    assert report["passed"] is False
    assert any(
        error["code"] == "CASE_STEP_EXPECTED_RESULT_INVALID" and error.get("step_index") == 2
        for error in report["errors"]
    )


def test_objective_and_postconditions_are_preserved() -> None:
    case = _case()
    case["postconditions"] = ["The authenticated session remains active"]
    report = _validate({"candidates": [case]})
    assert report["passed"] is True
    normalized = report["validated_cases"][0]["content"]
    assert normalized["objective"] == case["objective"]
    assert normalized["postconditions"] == case["postconditions"]
