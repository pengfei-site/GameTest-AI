from __future__ import annotations

import json
from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai_platform.execution import RequirementAnalysisTaskExecutor
from app.ai_platform.provider_adapters import ProviderCompletion
from app.ai_platform.secrets import SecretStore


class _SessionContext:
    async def __aenter__(self) -> _SessionContext:
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None


class _SessionFactory:
    def __call__(self) -> _SessionContext:
        return _SessionContext()


class _SequenceCompletionService:
    calls: list[list[dict[str, object]]] = []
    responses: list[ProviderCompletion] = []

    def __init__(self, *_args: object) -> None:
        pass

    async def complete_snapshot(
        self,
        *,
        organization_id: object,
        execution_snapshot: dict[str, object],
        messages: list[dict[str, object]],
    ) -> ProviderCompletion:
        self.calls.append(messages)
        return self.responses.pop(0)


def _completion(content: str) -> ProviderCompletion:
    return ProviderCompletion(
        content=content,
        usage={"prompt_tokens": 5, "completion_tokens": 8, "total_tokens": 13},
        request_id=f"request-{len(_SequenceCompletionService.calls)}",
        finish_reason="stop",
    )


def _valid_payload() -> dict[str, object]:
    return {
        "analysis_result": {
            "modules": [{"module_key": "DAILY_REWARD", "module_name": "每日奖励"}],
            "summary": "A player can claim one daily reward.",
            "business_rules": [
                {
                    "rule_id": "R1",
                    "module_key": "DAILY_REWARD",
                    "rule_text": "A player can claim one daily reward.",
                    "source_text": "A player can claim one daily reward.",
                    "status": "confirmed",
                }
            ],
            "preconditions": [],
            "states": [],
            "numeric_constraints": [],
            "exception_cases": [],
        },
        "questions": [],
    }


@pytest.mark.asyncio
async def test_execute_repairs_invalid_requirement_analysis_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """需求分析输出未通过严格 Schema 时应反馈错误并在修复成功后停止重试。"""
    from app.ai_platform import execution

    _SequenceCompletionService.calls = []
    _SequenceCompletionService.responses = [
        _completion('{"analysis_result":{"module":"Daily reward"}}'),
        _completion(json.dumps(_valid_payload(), ensure_ascii=False)),
    ]
    monkeypatch.setattr(execution, "AIModelExecutionService", _SequenceCompletionService)
    executor = RequirementAnalysisTaskExecutor(
        cast(async_sessionmaker[AsyncSession], _SessionFactory()),
        cast(SecretStore, object()),
    )
    snapshot: dict[str, object] = {
        "prompt_text": "Analyze {{requirement}}",
        "requirement_text": "A player can claim one daily reward.",
        "provider_config_id": str(uuid4()),
        "provider_adapter_key": "openai_compatible",
        "provider_base_url": "https://provider.example/v1",
        "model_code": "test-model",
        "model_parameters": {},
        "model_capabilities": {},
    }

    result = await executor.execute(
        organization_id=uuid4(),
        execution_snapshot=snapshot,
    )

    assert result["analysis_result"]["business_rules"][0]["rule_id"] == "R1"
    assert result["analysis_result"]["business_rules"][0]["module_key"] == "DAILY_REWARD"
    assert result["analysis_result"]["modules"][-1]["module_key"] == "OTHER"
    assert result["generation_attempt_count"] == 2
    assert len(result["generation_attempts"]) == 2
    assert len(_SequenceCompletionService.calls) == 2
    assert "校验错误" in str(_SequenceCompletionService.calls[1][-1]["content"])
