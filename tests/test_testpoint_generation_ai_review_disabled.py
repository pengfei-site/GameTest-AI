import json
from unittest.mock import Mock

from core.schemas import BusinessRule, RequirementAnalysis
from core import testpoint_generator


def test_testpoint_generation_skips_ai_reviewer_when_disabled(monkeypatch):
    requirement = RequirementAnalysis(
        module="账号登录",
        summary="验证账号登录功能。",
        business_rules=[
            BusinessRule(
                rule_id="R1",
                rule_text="玩家输入正确账号和密码后可以登录成功。",
                source_text="玩家输入正确账号和密码后可以登录成功。",
                status="confirmed",
            )
        ],
    )

    generated_data = {
        "module": "账号登录",
        "points": [
            {
                "point_id": "TP001",
                "requirement_id": "R1",
                "category": "positive",
                "title": "正确账号密码登录成功",
                "test_objective": "验证有效账号可以成功登录。",
                "coverage_description": "输入正确账号和密码并提交登录。",
                "priority": "P1",
                "source_rule": "玩家输入正确账号和密码后可以登录成功。",
            }
        ],
    }

    monkeypatch.setattr(testpoint_generator, "AI_REVIEW_ENABLED", False)
    monkeypatch.setattr(
        testpoint_generator.ai_client,
        "chat_json",
        lambda *args, **kwargs: json.dumps(generated_data, ensure_ascii=False),
    )
    monkeypatch.setattr(
        testpoint_generator,
        "validate_testpoints",
        lambda *args, **kwargs: {
            "passed": True,
            "total": 1,
            "error_count": 0,
            "warning_count": 0,
            "errors": [],
            "warnings": [],
            "parameterized_candidates": [],
        },
    )
    reviewer_mock = Mock()
    monkeypatch.setattr(
        testpoint_generator,
        "review_testpoints",
        reviewer_mock,
    )

    result = testpoint_generator.generate_testpoints(requirement)

    assert result.validation_report.passed is True
    assert result.review_report is None
    assert result.final_status == "ready_for_manual_review"
    reviewer_mock.assert_not_called()
