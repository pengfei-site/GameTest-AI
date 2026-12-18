from __future__ import annotations

import json

import pytest

from app.ai_platform.execution import RequirementAnalysisTaskExecutor
from app.ai_platform.provider_adapters import ProviderCompletion, ProviderResponseError


def _payload() -> dict[str, object]:
    return {
        "analysis_result": {
            "modules": [{"module_key": "REWARD", "module_name": "奖励系统"}],
            "summary": "A player may claim a daily reward once per day.",
            "business_rules": [
                {
                    "rule_id": "R1",
                    "module_key": "REWARD",
                    "rule_text": "A player may claim one reward per day.",
                    "source_text": "Each player can claim one reward every day.",
                    "status": "confirmed",
                }
            ],
            "preconditions": ["The player is logged in."],
            "states": ["available", "claimed"],
            "numeric_constraints": [
                {"name": "daily_claim_limit", "value": 1, "unit": "time", "description": "Per day"}
            ],
            "exception_cases": ["The reward has already been claimed."],
        },
        "questions": [
            {
                "question_key": "Q1",
                "module_key": "OTHER",
                "question_text": "Which timezone defines the daily reset?",
                "source_text": "Daily reset behavior is unspecified.",
            }
        ],
    }


def _completion(payload: object) -> ProviderCompletion:
    return ProviderCompletion(
        content=json.dumps(payload, ensure_ascii=False),
        usage={"total_tokens": 10},
        request_id="schema-test",
        finish_reason="stop",
    )


def test_requirement_analysis_accepts_module_aware_contract_and_adds_other() -> None:
    result = RequirementAnalysisTaskExecutor._parse_completion(_completion(_payload()))

    analysis = result["analysis_result"]
    assert isinstance(analysis, dict)
    assert analysis["business_rules"][0]["status"] == "confirmed"
    assert analysis["business_rules"][0]["module_key"] == "REWARD"
    assert analysis["numeric_constraints"][0]["value"] == 1
    assert [module["module_key"] for module in analysis["modules"]] == ["REWARD", "OTHER"]
    assert analysis["modules"][1]["module_name"] == "其他模块"
    assert result["questions"][0]["question_key"] == "Q1"
    assert result["questions"][0]["module_key"] == "OTHER"


def test_requirement_analysis_normalizes_module_keys_and_other_name() -> None:
    payload = _payload()
    payload["analysis_result"]["modules"] = [
        {"module_key": "reward", "module_name": "奖励系统"},
        {"module_key": "other", "module_name": "未归类"},
    ]
    payload["analysis_result"]["business_rules"][0]["module_key"] = "reward"
    payload["questions"][0]["module_key"] = "other"

    result = RequirementAnalysisTaskExecutor._parse_completion(_completion(payload))
    modules = result["analysis_result"]["modules"]

    assert modules[0]["module_key"] == "REWARD"
    assert modules[1] == {"module_key": "OTHER", "module_name": "其他模块"}


@pytest.mark.parametrize(
    "mutate",
    [
        lambda payload: payload["analysis_result"].pop("modules"),
        lambda payload: payload["analysis_result"]["business_rules"][0].pop("module_key"),
        lambda payload: payload["analysis_result"]["business_rules"][0].update(status="guessed"),
        lambda payload: payload["analysis_result"].update(unrecognized_field=True),
        lambda payload: payload["questions"][0].update(unrecognized_field=True),
        lambda payload: payload["analysis_result"]["business_rules"][0].update(
            module_key="UNKNOWN"
        ),
        lambda payload: payload["questions"][0].update(module_key="UNKNOWN"),
        lambda payload: payload["analysis_result"]["modules"].append(
            {"module_key": "reward", "module_name": "重复模块"}
        ),
        lambda payload: payload["analysis_result"]["business_rules"].append(
            dict(payload["analysis_result"]["business_rules"][0])
        ),
        lambda payload: payload["analysis_result"]["modules"][0].update(
            module_name="其他模块"
        ),
        lambda payload: payload["analysis_result"]["modules"][0].update(module_key="bad key"),
        lambda payload: payload["questions"][0].pop("module_key"),
        lambda payload: payload["analysis_result"].update(
            open_questions=["Duplicate clarification source"]
        ),
    ],
)
def test_requirement_analysis_rejects_invalid_module_references_or_unknown_fields(mutate) -> None:
    payload = _payload()
    mutate(payload)

    with pytest.raises(ProviderResponseError):
        RequirementAnalysisTaskExecutor._parse_completion(_completion(payload))
