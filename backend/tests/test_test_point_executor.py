from __future__ import annotations

from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai_platform.provider_adapters import ProviderCompletion, ProviderExecutionError
from app.ai_platform.secrets import SecretStore
from app.test_points.execution import TestPointTaskExecutor


class _SessionContext:
    async def __aenter__(self) -> object:
        return object()

    async def __aexit__(self, *_args: object) -> None:
        return None


class _SessionFactory:
    def __call__(self) -> _SessionContext:
        return _SessionContext()


class _CompletionService:
    completion: ProviderCompletion

    def __init__(self, *_args: object) -> None:
        pass

    async def complete_snapshot(
        self,
        *,
        organization_id: object,
        execution_snapshot: dict[str, object],
        messages: list[dict[str, object]],
    ) -> ProviderCompletion:
        assert messages[0]["role"] == "system"
        assert messages[1]["role"] == "user"
        assert "daily reward" in str(messages[1]["content"]).casefold()
        return self.completion


@pytest.fixture
def snapshot() -> dict[str, object]:
    context = {
        "business_rules": [
            {
                "rule_id": "R1",
                "rule_text": "A player can claim a daily reward once per day.",
            }
        ],
        "analysis_result": {
            "business_rules": [
                {
                    "rule_id": "R1",
                    "rule_text": "A player can claim a daily reward once per day.",
                }
            ]
        },
    }
    return {
        "business_type": "test_point_generation",
        "output_schema_version": "legacy",
        "provider_config_id": str(uuid4()),
        "provider_adapter_key": "openai_compatible",
        "provider_base_url": "https://provider.example/v1",
        "model_code": "test-model",
        "prompt_text": (
            "Generate TestPoints for {{generation_profile}}. "
            "Context: {{requirement_context}} Options: {{options}}"
        ),
        "context_snapshot": context,
        "context_sha256": "frozen-context-hash",
        "batch_id": str(uuid4()),
        "analysis_id": str(uuid4()),
        "generation_profile": "default",
        "options": {"include_negative": True},
        "prompt_version_id": str(uuid4()),
        "model_config_id": str(uuid4()),
    }


def _completion(payload: object) -> ProviderCompletion:
    import json

    return ProviderCompletion(
        content=json.dumps(payload),
        usage={"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
        request_id="request-123",
        finish_reason="stop",
    )


def _collection() -> dict[str, object]:
    return {
        "module": "Daily reward",
        "points": [
            {
                "point_id": "TP001",
                "requirement_id": "R1",
                "category": "positive",
                "title": "Claim daily reward",
                "test_objective": "Verify a player can claim the daily reward",
                "coverage_description": "Claim one reward during the current day",
                "priority": "P1",
                "source_rule": "A player can claim a daily reward once per day.",
            }
        ],
    }


def test_render_prompt_substitutes_frozen_context_and_options(
    snapshot: dict[str, object],
) -> None:
    """Prompt 模板变量应使用冻结上下文、生成配置与选项完成替换。"""
    rendered = TestPointTaskExecutor._render_prompt(str(snapshot["prompt_text"]), snapshot)

    assert "{{" not in rendered
    assert '"rule_id":"R1"' in rendered
    assert '"include_negative":true' in rendered
    assert "default" in rendered


def test_render_prompt_rejects_unknown_variable(snapshot: dict[str, object]) -> None:
    """Prompt 引用快照不支持的变量时应以不可重试错误拒绝执行。"""
    with pytest.raises(ProviderExecutionError) as exc_info:
        TestPointTaskExecutor._render_prompt("Unknown {{not_allowed}}", snapshot)

    assert exc_info.value.code == "PROVIDER_INVALID_RESPONSE"
    assert exc_info.value.retryable is False


def test_parse_completion_accepts_collection_wrapper() -> None:
    """Provider 响应包裹 TestPointCollection 时应解析集合并保留请求元数据。"""
    parsed = TestPointTaskExecutor._parse_completion(
        _completion({"test_point_collection": _collection()})
    )

    assert parsed["test_point_collection"] == _collection()
    assert parsed["provider_request_id"] == "request-123"


def test_parse_completion_reports_safe_json_failure_diagnostics() -> None:
    """JSON 解析失败应保留结束原因与结构化位置，但绝不回显模型正文。"""
    private_content = '{"private_payload":"DO_NOT_LOG"'
    completion = ProviderCompletion(
        content=private_content,
        usage={"completion_tokens": 1800},
        request_id="request-456",
        finish_reason="length",
    )

    with pytest.raises(ProviderExecutionError) as exc_info:
        TestPointTaskExecutor._parse_completion(completion, "1.0")

    message = str(exc_info.value)
    assert exc_info.value.code == "PROVIDER_INVALID_RESPONSE"
    assert exc_info.value.retryable is False
    assert "diagnostic_stage=model_content_invalid_json" in message
    assert "finish_reason=length" in message
    assert f"response_chars={len(private_content)}" in message
    assert f"json_error_pos={len(private_content)}" in message
    assert "json_error_line=1" in message
    assert "json_error_column=" in message
    assert "DO_NOT_LOG" not in message
    assert private_content not in message


@pytest.mark.parametrize("payload", [[], {"test_point_collection": []}, {"module": "x"}])
def test_parse_completion_rejects_invalid_collection(payload: object) -> None:
    """Provider 响应不是合法 TestPointCollection 时应拒绝解析。"""
    with pytest.raises(ProviderExecutionError) as exc_info:
        TestPointTaskExecutor._parse_completion(_completion(payload))

    assert exc_info.value.code == "PROVIDER_INVALID_RESPONSE"
    assert exc_info.value.retryable is False


@pytest.mark.asyncio
async def test_execute_calls_provider_and_validator(
    monkeypatch: pytest.MonkeyPatch,
    snapshot: dict[str, object],
) -> None:
    """Executor 应使用冻结快照调用模型并对返回集合执行 Validator。"""
    from app.test_points import execution

    _CompletionService.completion = _completion(_collection())
    monkeypatch.setattr(execution, "AIModelExecutionService", _CompletionService)
    executor = TestPointTaskExecutor(
        cast(async_sessionmaker[AsyncSession], _SessionFactory()),
        cast(SecretStore, object()),
    )

    result = await executor.execute(
        organization_id=uuid4(),
        execution_snapshot=snapshot,
    )

    assert result["test_point_collection"] == _collection()
    assert result["validation"]["result"] == "passed"
    assert result["batch_id"] == snapshot["batch_id"]
    assert result["context_sha256"] == "frozen-context-hash"
    assert result["usage"]["total_tokens"] == 30


@pytest.mark.asyncio
async def test_execute_rejects_validation_failure(
    monkeypatch: pytest.MonkeyPatch,
    snapshot: dict[str, object],
) -> None:
    """生成集合未通过 Validator 时应返回不可重试的校验失败。"""
    from app.test_points import execution

    invalid_collection = _collection()
    invalid_collection["points"] = []
    _CompletionService.completion = _completion(invalid_collection)
    monkeypatch.setattr(execution, "AIModelExecutionService", _CompletionService)
    executor = TestPointTaskExecutor(
        cast(async_sessionmaker[AsyncSession], _SessionFactory()),
        cast(object, object()),
    )

    with pytest.raises(ProviderExecutionError) as exc_info:
        await executor.execute(
            organization_id=uuid4(),
            execution_snapshot=snapshot,
        )

    assert exc_info.value.code == "TEST_POINT_VALIDATION_FAILED"
    assert exc_info.value.retryable is False


@pytest.mark.asyncio
async def test_execute_rejects_wrong_business_type(
    snapshot: dict[str, object],
) -> None:
    """执行快照业务类型不匹配时应拒绝按测试点生成任务执行。"""
    executor = TestPointTaskExecutor(
        cast(async_sessionmaker[AsyncSession], _SessionFactory()),
        cast(object, object()),
    )
    snapshot["business_type"] = "requirement_analysis"

    with pytest.raises(ProviderExecutionError) as exc_info:
        await executor.execute(
            organization_id=uuid4(),
            execution_snapshot=snapshot,
        )

    assert exc_info.value.code == "AI_EXECUTION_SNAPSHOT_INVALID"
    assert exc_info.value.retryable is False


def _generation_1_payload() -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "modules": [
            {
                "module_id": "MOD001",
                "module_name": "Daily reward",
                "description": "Daily reward claim behavior",
            }
        ],
        "test_points": [
            {
                "point_id": "TP001",
                "module_id": "MOD001",
                "title": "Claim daily reward once",
                "objective": "Verify a player can claim one daily reward per day",
                "source_references": [{"source_type": "business_rule", "source_id": "R001"}],
                "classification_tags": ["functional"],
                "test_dimensions": ["Daily claim limit"],
                "preconditions": ["The player has not claimed today's reward"],
                "input_conditions": ["The player submits a claim during the current day"],
                "expected_behavior": "The reward is granted and the claim is recorded",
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
                }
            ]
        },
    }


def test_generation_1_system_prompt_uses_frozen_snapshot_content() -> None:
    import hashlib

    frozen_text = "Frozen System Prompt from task creation"
    snapshot = {
        "system_prompt_text": frozen_text,
        "system_prompt_version": "1",
        "system_prompt_sha256": hashlib.sha256(frozen_text.encode("utf-8")).hexdigest(),
    }

    assert TestPointTaskExecutor._system_prompt(snapshot, "1.0") == frozen_text


def test_generation_1_system_prompt_rejects_hash_mismatch() -> None:
    snapshot = {
        "system_prompt_text": "Changed content",
        "system_prompt_version": "1",
        "system_prompt_sha256": "0" * 64,
    }

    with pytest.raises(ProviderExecutionError) as exc_info:
        TestPointTaskExecutor._system_prompt(snapshot, "1.0")

    assert exc_info.value.code == "AI_EXECUTION_SNAPSHOT_INVALID"
    assert exc_info.value.retryable is False


def test_generation_1_system_prompt_rejects_partial_snapshot() -> None:
    snapshot = {"system_prompt_text": "Only one field"}

    with pytest.raises(ProviderExecutionError) as exc_info:
        TestPointTaskExecutor._system_prompt(snapshot, "1.0")

    assert exc_info.value.code == "AI_EXECUTION_SNAPSHOT_INVALID"


def test_generation_1_system_prompt_preserves_pre_snapshot_task_compatibility() -> None:
    from app.test_points.execution import _HISTORICAL_GENERATION_1_SYSTEM_PROMPT

    assert TestPointTaskExecutor._system_prompt({}, "1.0") == _HISTORICAL_GENERATION_1_SYSTEM_PROMPT


def test_output_schema_version_uses_frozen_snapshot_value(
    snapshot: dict[str, object],
) -> None:
    assert TestPointTaskExecutor._output_schema_version(snapshot) == "legacy"
    snapshot["output_schema_version"] = "1.0"
    assert TestPointTaskExecutor._output_schema_version(snapshot) == "1.0"


def test_output_schema_version_resolves_older_snapshot_from_frozen_schema() -> None:
    snapshot = {
        "prompt_output_schema": {
            "type": "object",
            "properties": {"schema_version": {"const": "1.0"}},
        }
    }
    assert TestPointTaskExecutor._output_schema_version(snapshot) == "1.0"


def test_output_schema_version_rejects_unknown_frozen_version() -> None:
    snapshot = {"output_schema_version": "2.0"}
    with pytest.raises(ProviderExecutionError) as exc_info:
        TestPointTaskExecutor._output_schema_version(snapshot)
    assert exc_info.value.code == "AI_EXECUTION_SNAPSHOT_INVALID"


def test_parse_completion_accepts_generation_1_0_payload() -> None:
    parsed = TestPointTaskExecutor._parse_completion(
        _completion(_generation_1_payload()),
        "1.0",
    )
    assert parsed["test_point_collection"] == _generation_1_payload()


@pytest.mark.asyncio
async def test_execute_dispatches_generation_1_0_validator(
    monkeypatch: pytest.MonkeyPatch,
    snapshot: dict[str, object],
) -> None:
    from app.test_points import execution

    context = snapshot["context_snapshot"]
    assert isinstance(context, dict)
    context["analysis_result"] = {
        "business_rules": [
            {
                "rule_id": "R001",
                "rule_text": "A player can claim a daily reward once per day.",
            }
        ],
        "design_intents": [],
        "design_risks": [],
    }
    snapshot["output_schema_version"] = "1.0"
    _CompletionService.completion = _completion(_generation_1_payload())
    monkeypatch.setattr(execution, "AIModelExecutionService", _CompletionService)
    executor = TestPointTaskExecutor(
        cast(async_sessionmaker[AsyncSession], _SessionFactory()),
        cast(SecretStore, object()),
    )

    result = await executor.execute(
        organization_id=uuid4(),
        execution_snapshot=snapshot,
    )

    assert result["test_point_collection"] == _generation_1_payload()
    validation = result["validation"]
    assert isinstance(validation, dict)
    assert validation["validator_name"] == "test_point_content_v1"
    assert validation["passed"] is True
