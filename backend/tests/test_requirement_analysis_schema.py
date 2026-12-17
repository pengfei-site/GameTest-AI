from __future__ import annotations

import json

import pytest

from app.ai_platform.execution import RequirementAnalysisTaskExecutor
from app.ai_platform.provider_adapters import ProviderCompletion, ProviderResponseError


def _payload() -> dict[str, object]:
    return {
        "analysis_result": {
            "module": "Reward",
            "summary": "A player may claim a daily reward once per day.",
            "business_rules": [
                {
                    "rule_id": "R1",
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
            "open_questions": ["Does the daily reset use server time?"],
        },
        "questions": [
            {
                "question_key": "Q1",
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


def test_requirement_analysis_accepts_complete_legacy_contract() -> None:
    result = RequirementAnalysisTaskExecutor._parse_completion(_completion(_payload()))

    analysis = result["analysis_result"]
    assert isinstance(analysis, dict)
    assert analysis["business_rules"][0]["status"] == "confirmed"
    assert analysis["numeric_constraints"][0]["value"] == 1
    assert result["questions"][0]["question_key"] == "Q1"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda payload: payload["analysis_result"].pop("module"),
        lambda payload: payload["analysis_result"]["business_rules"][0].pop("source_text"),
        lambda payload: payload["analysis_result"]["business_rules"][0].update(status="guessed"),
        lambda payload: payload["analysis_result"].update(unrecognized_field=True),
        lambda payload: payload["questions"][0].update(unrecognized_field=True),
    ],
)
def test_requirement_analysis_rejects_incomplete_or_unknown_fields(mutate) -> None:
    payload = _payload()
    mutate(payload)

    with pytest.raises(ProviderResponseError):
        RequirementAnalysisTaskExecutor._parse_completion(_completion(payload))
