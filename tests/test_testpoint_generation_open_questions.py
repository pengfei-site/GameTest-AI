from unittest.mock import Mock

import pytest

from core import testpoint_generation_service


def _analysis_record(open_questions):
    return {
        "id": "analysis-1",
        "project_id": "project-1",
        "analysis_data": {
            "module": "账号登录",
            "summary": "验证账号登录功能。",
            "business_rules": [
                {
                    "rule_id": "R1",
                    "rule_text": "玩家输入正确账号和密码后可以登录成功。",
                    "source_text": "玩家输入正确账号和密码后可以登录成功。",
                    "status": "confirmed",
                }
            ],
            "open_questions": open_questions,
        },
    }


def test_generation_is_blocked_when_analysis_has_open_questions(monkeypatch):
    get_analysis = Mock(return_value=_analysis_record([
        "登录失败后是否允许立即重试？",
        "连续失败是否触发账号锁定？",
    ]))
    generate = Mock()
    create_batch = Mock()

    monkeypatch.setattr(
        testpoint_generation_service,
        "get_requirement_analysis",
        get_analysis,
    )
    monkeypatch.setattr(
        testpoint_generation_service,
        "generate_testpoints",
        generate,
    )
    monkeypatch.setattr(
        testpoint_generation_service,
        "create_generation_batch",
        create_batch,
    )

    with pytest.raises(ValueError, match="还有 2 个待确认问题"):
        testpoint_generation_service.run_testpoint_generation(
            project_id="project-1",
            requirement_analysis_id="analysis-1",
        )

    generate.assert_not_called()
    create_batch.assert_not_called()


def test_generation_is_not_blocked_when_analysis_has_no_open_questions(monkeypatch):
    from core.generation_schemas import (
        TestPointGenerationResult,
        TestPointValidationReport,
    )
    from core.schemas import TestPointCollection

    generation_result = TestPointGenerationResult(
        testpoints=TestPointCollection(module="账号登录", points=[]),
        validation_report=TestPointValidationReport(
            passed=True,
            total=0,
            error_count=0,
            warning_count=0,
            errors=[],
            warnings=[],
        ),
        review_report=None,
        final_status="ready_for_manual_review",
    )
    monkeypatch.setattr(
        testpoint_generation_service,
        "get_requirement_analysis",
        Mock(return_value=_analysis_record([])),
    )
    monkeypatch.setattr(
        testpoint_generation_service,
        "generate_testpoints",
        Mock(return_value=generation_result),
    )
    monkeypatch.setattr(
        testpoint_generation_service,
        "create_generation_batch",
        Mock(return_value={"id": "batch-1"}),
    )

    result = testpoint_generation_service.run_testpoint_generation(
        project_id="project-1",
        requirement_analysis_id="analysis-1",
    )

    assert result["batch_id"] == "batch-1"
    assert result["generated_count"] == 0
    assert result["saved_count"] == 0
