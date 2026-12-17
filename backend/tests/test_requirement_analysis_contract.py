import json

import pytest

from app.ai_platform.execution import RequirementAnalysisTaskExecutor
from app.ai_platform.provider_adapters import ProviderCompletion, ProviderResponseError


def completion(payload: dict[str, object]) -> ProviderCompletion:
    return ProviderCompletion(
        content=json.dumps(payload, ensure_ascii=False),
        usage={},
        request_id=None,
        finish_reason="stop",
    )


def valid_payload() -> dict[str, object]:
    return {
        "analysis_result": {
            "module": "邀请成员",
            "summary": "管理员可通过邮箱邀请成员，邀请具有有效期。",
            "business_rules": [
                {
                    "rule_id": "R1",
                    "rule_text": "项目管理员可以通过邮箱邀请成员。",
                    "source_text": "项目管理员可以通过邮箱邀请成员。",
                    "status": "confirmed",
                },
                {
                    "rule_id": "R2",
                    "rule_text": "邀请有效期为72小时。",
                    "source_text": "邀请必须在72小时后过期。",
                    "status": "confirmed",
                },
            ],
            "preconditions": ["操作者具有项目管理员身份。"],
            "states": ["待接受", "已过期", "已接受"],
            "numeric_constraints": [
                {
                    "name": "邀请有效期",
                    "value": 72,
                    "unit": "小时",
                    "description": "邀请在发出72小时后过期。",
                }
            ],
            "exception_cases": ["已过期的邀请不能被接受。"],
            "open_questions": ["重新发出的邀请是否重新计算完整的72小时有效期？"],
        },
        "questions": [
            {
                "question_text": "重新发出的邀请是否重新计算完整的72小时有效期？",
                "question_key": "Q-001",
                "source_text": "管理员可以发出替代邀请。",
            }
        ],
    }


def test_legacy_game_requirement_contract_is_accepted() -> None:
    result = RequirementAnalysisTaskExecutor._parse_completion(completion(valid_payload()))

    assert result["analysis_result"]["module"] == "邀请成员"
    assert len(result["analysis_result"]["business_rules"]) == 2
    assert result["analysis_result"]["numeric_constraints"][0]["value"] == 72
    assert result["questions"][0]["question_key"] == "Q-001"


def test_generic_summary_contract_is_rejected() -> None:
    with pytest.raises(ProviderResponseError):
        RequirementAnalysisTaskExecutor._parse_completion(
            completion({"analysis_result": {"summary": "generic"}, "questions": []})
        )


def test_questions_must_match_open_questions() -> None:
    payload = valid_payload()
    payload["questions"] = []
    with pytest.raises(ProviderResponseError, match="open_questions"):
        RequirementAnalysisTaskExecutor._parse_completion(completion(payload))


def test_business_rule_status_must_be_explicit() -> None:
    payload = valid_payload()
    payload["analysis_result"]["business_rules"][0]["status"] = "maybe"
    with pytest.raises(ProviderResponseError, match="business rule"):
        RequirementAnalysisTaskExecutor._parse_completion(completion(payload))
