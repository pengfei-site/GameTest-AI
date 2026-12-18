from __future__ import annotations

import json
from pathlib import Path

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
        lambda payload: payload["analysis_result"]["modules"][0].update(module_name="其他模块"),
        lambda payload: payload["analysis_result"]["modules"][0].update(module_key="bad key"),
        lambda payload: payload["questions"][0].pop("module_key"),
        lambda payload: payload["analysis_result"].update(
            open_questions=["Duplicate clarification source"]
        ),
        lambda payload: payload.pop("questions"),
        lambda payload: payload["analysis_result"]["modules"][0].update(module_name="   "),
        lambda payload: payload["questions"].append(dict(payload["questions"][0])),
        lambda payload: payload["analysis_result"]["modules"].extend(
            [
                {"module_key": "other", "module_name": "其他模块"},
                {"module_key": "OTHER", "module_name": "重复 OTHER"},
            ]
        ),
    ],
)
def test_requirement_analysis_rejects_invalid_module_references_or_unknown_fields(mutate) -> None:
    payload = _payload()
    mutate(payload)

    with pytest.raises(ProviderResponseError):
        RequirementAnalysisTaskExecutor._parse_completion(_completion(payload))


def test_g5_prompt_pack_matches_module_aware_schema_v2() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    prompt_pack = json.loads(
        (repository_root / "config" / "ai-prompts" / "g5-g6-g7-signin-v5.json").read_text(
            encoding="utf-8"
        )
    )
    g5_prompt = next(prompt for prompt in prompt_pack["prompts"] if prompt["stage"] == "G5")
    output_schema = g5_prompt["output_schema"]
    analysis_schema = output_schema["properties"]["analysis_result"]
    rule_schema = analysis_schema["properties"]["business_rules"]["items"]
    question_schema = output_schema["properties"]["questions"]["items"]

    assert prompt_pack["schema_version"] == "2.0.0"
    assert "modules" in analysis_schema["required"]
    assert "module" not in analysis_schema["properties"]
    assert "open_questions" not in analysis_schema["properties"]
    assert "module_key" in rule_schema["required"]
    assert "module_key" in question_schema["required"]
    assert "module_id" not in analysis_schema["properties"]["modules"]["items"]["properties"]
    assert "OTHER" in g5_prompt["template_text"]
    assert "不要额外输出 open_questions" in g5_prompt["template_text"]


def test_requirement_analysis_normalizes_whitespace_and_case_for_module_references() -> None:
    payload = _payload()
    payload["analysis_result"]["modules"][0]["module_key"] = "  reward  "
    payload["analysis_result"]["business_rules"][0]["module_key"] = " reward "
    payload["questions"][0]["module_key"] = " other "

    result = RequirementAnalysisTaskExecutor._parse_completion(_completion(payload))

    analysis = result["analysis_result"]
    assert analysis["modules"][0]["module_key"] == "REWARD"
    assert analysis["business_rules"][0]["module_key"] == "REWARD"
    assert result["questions"][0]["module_key"] == "OTHER"


def test_requirement_analysis_requires_questions_even_when_empty() -> None:
    payload = _payload()
    payload["questions"] = []

    result = RequirementAnalysisTaskExecutor._parse_completion(_completion(payload))

    assert result["questions"] == []
