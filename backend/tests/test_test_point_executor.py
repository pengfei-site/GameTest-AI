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
    module_id = str(uuid4())
    rule = {
        "rule_id": "R1",
        "rule_text": "A player can claim a daily reward once per day.",
        "module_id": module_id,
        "module_key": "DAILY",
        "status": "confirmed",
    }
    context = {
        "analysis_id": str(uuid4()),
        "business_rules": [rule],
        "analysis_result": {
            "business_rules": [rule],
            "modules": [
                {
                    "module_id": module_id,
                    "module_key": "DAILY",
                    "module_name": "Daily reward",
                    "is_other": False,
                }
            ],
        },
    }
    return {
        "business_type": "test_point_generation",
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


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"test_point_collection": []},
        {"test_point_collection": {"points": []}, "module": "forged"},
        {"module": "x", "points": []},
        {"points": [], "unexpected": True},
    ],
)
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


@pytest.mark.asyncio
async def test_execute_repairs_invalid_collection_and_stops_after_success(
    monkeypatch: pytest.MonkeyPatch,
    snapshot: dict[str, object],
) -> None:
    """测试点校验失败时应定向反馈错误，修复通过后不再额外请求模型。"""
    from app.test_points import execution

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

    _SequenceCompletionService.calls = []
    _SequenceCompletionService.responses = [
        _completion({"points": []}),
        _completion(_collection()),
    ]
    monkeypatch.setattr(execution, "AIModelExecutionService", _SequenceCompletionService)
    executor = TestPointTaskExecutor(
        cast(async_sessionmaker[AsyncSession], _SessionFactory()),
        cast(SecretStore, object()),
    )

    result = await executor.execute(organization_id=uuid4(), execution_snapshot=snapshot)

    assert result["validation"]["passed"] is True
    assert result["generation_attempt_count"] == 2
    assert len(result["generation_attempts"]) == 2
    assert len(_SequenceCompletionService.calls) == 2
    assert "校验错误" in str(_SequenceCompletionService.calls[1][-1]["content"])
