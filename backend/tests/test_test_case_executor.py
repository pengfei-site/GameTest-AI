from __future__ import annotations

import hashlib
import json
from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai_platform.provider_adapters import ProviderCompletion, ProviderExecutionError
from app.ai_platform.secrets import SecretStore
from app.test_cases.execution import TestCaseTaskExecutor
from app.test_points.service import _sha256


def _print_test_point(test_name: str) -> None:
    print("测试点：G7-07 Executor 单 Item 错误隔离与 G5 重试边界")
    print(f"pytest nodeid：tests/test_test_case_executor.py::{test_name}")


class _SessionContext:
    def __init__(self, row: object) -> None:
        self.row = row

    async def __aenter__(self) -> _SessionContext:
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    async def scalar(self, _statement: object) -> object:
        return self.row


class _SessionFactory:
    def __init__(self, row: object) -> None:
        self.row = row

    def __call__(self) -> _SessionContext:
        return _SessionContext(self.row)


class _SnapshotRow:
    def __init__(self, content: dict[str, object]) -> None:
        self.content_snapshot = content
        encoded = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.content_sha256 = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        self.context_snapshot = {
            "business_rules": [{"rule_id": "R1", "rule_text": "User can claim a daily reward"}]
        }
        self.context_sha256 = _sha256(self.context_snapshot)


class _CompletionService:
    completion: ProviderCompletion
    rendered_messages: list[list[dict[str, object]]] = []

    def __init__(self, *_args: object) -> None:
        pass

    async def complete_snapshot(
        self,
        *,
        organization_id: object,
        execution_snapshot: dict[str, object],
        messages: list[dict[str, object]],
    ) -> ProviderCompletion:
        self.rendered_messages.append(messages)
        return self.completion


def _completion(payload: object) -> ProviderCompletion:
    return ProviderCompletion(
        content=json.dumps(payload, ensure_ascii=False),
        usage={"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
        request_id="request-123",
        finish_reason="stop",
    )


def _snapshot(content: dict[str, object]) -> dict[str, object]:
    row = _SnapshotRow(content)
    return {
        "business_type": "test_case_generation",
        "provider_config_id": str(uuid4()),
        "provider_adapter_key": "openai_compatible",
        "provider_base_url": "https://provider.example/v1",
        "model_code": "test-model",
        "model_parameters": {},
        "model_capabilities": {},
        "prompt_text": (
            "Generate cases for {{point_key}} from {{test_point}} "
            "with context {{requirement_context}} and options {{options}}"
        ),
        "context_snapshot": row.context_snapshot,
        "context_sha256": row.context_sha256,
        "source_context_sha256": row.context_sha256,
        "source_test_point_batch_id": str(uuid4()),
        "batch_id": str(uuid4()),
        "project_id": str(uuid4()),
        "generation_profile": "default",
        "options": {"include_negative": True},
        "prompt_version_id": str(uuid4()),
        "model_config_id": str(uuid4()),
        "source_snapshots": [
            {
                "snapshot_id": str(uuid4()),
                "source_test_point_id": str(uuid4()),
                "source_test_point_version_id": str(uuid4()),
                "point_key": "TP-0001",
                "content_sha256": row.content_sha256,
            }
        ],
    }


def test_render_prompt_uses_only_frozen_snapshot_values() -> None:
    """Prompt 模板应从冻结的来源 Snapshot 与执行上下文替换变量。"""
    _print_test_point("test_render_prompt_uses_only_frozen_snapshot_values")
    execution = _snapshot({"title": "Daily reward", "test_objective": "Claim once"})
    source_snapshots = cast(list[dict[str, object]], execution["source_snapshots"])
    source = {
        **source_snapshots[0],
        "content_snapshot": {"title": "Daily reward", "test_objective": "Claim once"},
    }

    rendered = TestCaseTaskExecutor._render_prompt(
        str(execution["prompt_text"]),
        execution_snapshot=execution,
        source_snapshot=source,
    )

    assert "{{" not in rendered
    assert "Daily reward" in rendered
    assert '"include_negative":true' in rendered
    assert "TP-0001" in rendered


def test_render_prompt_rejects_unknown_variable() -> None:
    """Prompt 使用未支持的变量时应以不可重试错误拒绝执行。"""
    _print_test_point("test_render_prompt_rejects_unknown_variable")
    with pytest.raises(ProviderExecutionError) as exc_info:
        TestCaseTaskExecutor._render_prompt(
            "Unsupported {{not_allowed}}",
            execution_snapshot={},
            source_snapshot={},
        )

    assert exc_info.value.code == "PROVIDER_INVALID_RESPONSE"
    assert exc_info.value.retryable is False


@pytest.mark.asyncio
async def test_execute_stages_unvalidated_raw_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Executor 应按 Snapshot 调用 Provider 并返回未经业务校验的原始输出。"""
    _print_test_point("test_execute_stages_unvalidated_raw_output")
    from app.test_cases import execution

    content = {"title": "Daily reward", "test_objective": "Claim once"}
    row = _SnapshotRow(content)
    snapshot = _snapshot(content)
    source_snapshots = cast(list[dict[str, object]], snapshot["source_snapshots"])
    snapshot["source_snapshots"] = [{**source_snapshots[0], "content_sha256": row.content_sha256}]
    _CompletionService.completion = _completion({"candidates": [{"title": "Claim reward"}]})
    _CompletionService.rendered_messages = []
    monkeypatch.setattr(execution, "AIModelExecutionService", _CompletionService)
    executor = TestCaseTaskExecutor(
        cast(async_sessionmaker[AsyncSession], _SessionFactory(row)),
        cast(SecretStore, object()),
    )

    result = await executor.execute(
        organization_id=uuid4(),
        execution_snapshot=snapshot,
    )

    assert result["business_type"] == "test_case_generation"
    assert result["batch_id"] == snapshot["batch_id"]
    assert len(result["snapshot_results"]) == 1
    assert (
        result["snapshot_results"][0]["snapshot_id"]
        == snapshot["source_snapshots"][0]["snapshot_id"]
    )
    assert result["snapshot_results"][0]["raw_output"] == {
        "candidates": [{"title": "Claim reward"}]
    }
    assert len(_CompletionService.rendered_messages) == 3
    assert result["snapshot_results"][0]["generation_attempt_count"] == 3
    assert len(result["snapshot_results"][0]["generation_attempts"]) == 3


@pytest.mark.asyncio
async def test_execute_rejects_wrong_business_type() -> None:
    """执行快照业务类型不匹配时应拒绝按测试用例任务执行。"""
    _print_test_point("test_execute_rejects_wrong_business_type")
    executor = TestCaseTaskExecutor(
        cast(async_sessionmaker[AsyncSession], _SessionFactory(object())),
        cast(SecretStore, object()),
    )

    with pytest.raises(ProviderExecutionError) as exc_info:
        await executor.execute(
            organization_id=uuid4(),
            execution_snapshot={"business_type": "test_point_generation"},
        )

    assert exc_info.value.code == "AI_EXECUTION_SNAPSHOT_INVALID"
    assert exc_info.value.retryable is False


@pytest.mark.asyncio
async def test_execute_keeps_invalid_json_as_item_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """单个 Snapshot 返回非法 JSON 时应保留原文并交由 Validator 隔离该 Item。"""
    _print_test_point("test_execute_keeps_invalid_json_as_item_result")
    from app.test_cases import execution

    content = {"title": "Daily reward", "test_objective": "Claim once"}
    row = _SnapshotRow(content)
    snapshot = _snapshot(content)
    source_snapshots = cast(list[dict[str, object]], snapshot["source_snapshots"])
    snapshot["source_snapshots"] = [{**source_snapshots[0], "content_sha256": row.content_sha256}]
    _CompletionService.completion = ProviderCompletion(
        content="not-json",
        usage={"total_tokens": 1},
        request_id="invalid-json",
        finish_reason="stop",
    )
    monkeypatch.setattr(execution, "AIModelExecutionService", _CompletionService)
    executor = TestCaseTaskExecutor(
        cast(async_sessionmaker[AsyncSession], _SessionFactory(row)),
        cast(SecretStore, object()),
    )

    result = await executor.execute(organization_id=uuid4(), execution_snapshot=snapshot)

    entry = result["snapshot_results"][0]
    assert entry["raw_output"] == {"_invalid_json": True}
    assert entry["raw_content"] == "not-json"


@pytest.mark.asyncio
async def test_execute_isolates_non_retryable_provider_error_by_snapshot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """不可重试的单 Snapshot Provider 错误应记录为 Item 错误并继续任务结果封装。"""
    from app.test_cases import execution

    content = {"title": "Daily reward", "test_objective": "Claim once"}
    row = _SnapshotRow(content)
    snapshot = _snapshot(content)
    source_snapshots = cast(list[dict[str, object]], snapshot["source_snapshots"])
    snapshot["source_snapshots"] = [{**source_snapshots[0], "content_sha256": row.content_sha256}]

    class _RejectedCompletionService:
        def __init__(self, *_args: object) -> None:
            pass

        async def complete_snapshot(self, **_kwargs: object) -> ProviderCompletion:
            raise ProviderExecutionError(
                "PROVIDER_AUTHENTICATION_FAILED",
                "Provider rejected the configured credentials",
                retryable=False,
            )

    _print_test_point("test_execute_isolates_non_retryable_provider_error_by_snapshot")
    monkeypatch.setattr(execution, "AIModelExecutionService", _RejectedCompletionService)
    executor = TestCaseTaskExecutor(
        cast(async_sessionmaker[AsyncSession], _SessionFactory(row)),
        cast(SecretStore, object()),
    )

    result = await executor.execute(organization_id=uuid4(), execution_snapshot=snapshot)

    entry = result["snapshot_results"][0]
    assert entry["execution_error"]["code"] == "PROVIDER_AUTHENTICATION_FAILED"
    assert entry["raw_output"] == {"_item_execution_error": "PROVIDER_AUTHENTICATION_FAILED"}


@pytest.mark.asyncio
async def test_execute_bubbles_retryable_provider_error_for_g5_attempt_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """可重试 Provider 错误必须交给既有 G5 Attempt 重试机制处理。"""
    from app.test_cases import execution

    content = {"title": "Daily reward", "test_objective": "Claim once"}
    row = _SnapshotRow(content)
    snapshot = _snapshot(content)
    source_snapshots = cast(list[dict[str, object]], snapshot["source_snapshots"])
    snapshot["source_snapshots"] = [{**source_snapshots[0], "content_sha256": row.content_sha256}]

    class _UnavailableCompletionService:
        def __init__(self, *_args: object) -> None:
            pass

        async def complete_snapshot(self, **_kwargs: object) -> ProviderCompletion:
            raise ProviderExecutionError(
                "PROVIDER_UNAVAILABLE",
                "Provider is temporarily unavailable",
                retryable=True,
            )

    _print_test_point("test_execute_bubbles_retryable_provider_error_for_g5_attempt_retry")
    monkeypatch.setattr(execution, "AIModelExecutionService", _UnavailableCompletionService)
    executor = TestCaseTaskExecutor(
        cast(async_sessionmaker[AsyncSession], _SessionFactory(row)),
        cast(SecretStore, object()),
    )

    with pytest.raises(ProviderExecutionError) as exc_info:
        await executor.execute(organization_id=uuid4(), execution_snapshot=snapshot)

    assert exc_info.value.retryable is True


@pytest.mark.asyncio
async def test_execute_rejects_changed_frozen_g6_context_before_provider_call() -> None:
    """Worker 必须读取 G6 不可变上下文并核对摘要，不能信任被篡改的 Task JSON。"""
    from app.test_cases import execution

    _print_test_point("test_execute_rejects_changed_frozen_g6_context_before_provider_call")
    content = {"title": "Daily reward", "test_objective": "Claim once"}
    row = _SnapshotRow(content)
    snapshot = _snapshot(content)
    snapshot["context_sha256"] = "0" * 64
    _CompletionService.completion = ProviderCompletion(
        content=json.dumps({"candidates": []}),
        usage={},
        request_id="must-not-be-called",
        finish_reason="stop",
    )
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(execution, "AIModelExecutionService", _CompletionService)
    executor = TestCaseTaskExecutor(
        cast(async_sessionmaker[AsyncSession], _SessionFactory(row)),
        cast(SecretStore, object()),
    )

    try:
        with pytest.raises(ProviderExecutionError) as exc_info:
            await executor.execute(organization_id=uuid4(), execution_snapshot=snapshot)
    finally:
        monkeypatch.undo()

    assert exc_info.value.code == "SOURCE_CONTEXT_INTEGRITY_FAILED"


@pytest.mark.asyncio
async def test_execute_repairs_invalid_output_and_stops_after_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """校验失败后应把具体错误反馈给模型，并在修复成功后停止重试。"""
    from app.test_cases import execution

    context = {"business_rules": [{"rule_id": "R1", "rule_text": "User can claim a daily reward"}]}
    content = {
        "module": "Daily reward",
        "point_id": "TP001",
        "requirement_id": "R1",
        "category": "positive",
        "title": "Claim daily reward",
        "test_objective": "Verify a player can claim a daily reward",
        "coverage_description": "Claim one reward",
        "priority": "P1",
        "source_rule": "User can claim a daily reward",
    }
    row = _SnapshotRow(content)
    row.context_snapshot = context
    row.context_sha256 = _sha256(context)
    snapshot = _snapshot(content)
    snapshot["context_snapshot"] = context
    snapshot["context_sha256"] = row.context_sha256
    source_snapshots = cast(list[dict[str, object]], snapshot["source_snapshots"])
    snapshot["source_snapshots"] = [{**source_snapshots[0], "content_sha256": row.content_sha256}]

    valid_case = {
        "title": "Claim daily reward",
        "objective": "Verify the player can claim the daily reward",
        "priority": "P1",
        "preconditions": [],
        "steps": [
            {
                "step_no": 1,
                "action": "Claim the daily reward",
                "expected_result": "The daily reward is granted",
            }
        ],
        "postconditions": [],
    }

    class _SequenceCompletionService:
        calls: list[list[dict[str, object]]] = []
        responses = [_completion({}), _completion({"candidates": [valid_case]})]

        def __init__(self, *_args: object) -> None:
            pass

        async def complete_snapshot(self, **kwargs: object) -> ProviderCompletion:
            messages = cast(list[dict[str, object]], kwargs["messages"])
            self.calls.append(messages)
            return self.responses.pop(0)

    _SequenceCompletionService.calls = []
    _SequenceCompletionService.responses = [
        _completion({}),
        _completion({"candidates": [valid_case]}),
    ]
    monkeypatch.setattr(execution, "AIModelExecutionService", _SequenceCompletionService)
    executor = TestCaseTaskExecutor(
        cast(async_sessionmaker[AsyncSession], _SessionFactory(row)),
        cast(SecretStore, object()),
    )

    result = await executor.execute(organization_id=uuid4(), execution_snapshot=snapshot)
    entry = result["snapshot_results"][0]

    assert entry["generation_attempt_count"] == 2
    assert entry["executor_validation"]["passed"] is True
    assert entry["raw_output"] == {"candidates": [valid_case]}
    assert len(_SequenceCompletionService.calls) == 2
    assert "校验错误" in str(_SequenceCompletionService.calls[1][-1]["content"])
