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
        "context_snapshot": {"business_rules": [{"rule_id": "R1"}]},
        "context_sha256": "frozen-context-hash",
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
    from app.test_cases import execution

    content = {"title": "Daily reward", "test_objective": "Claim once"}
    row = _SnapshotRow(content)
    snapshot = _snapshot(content)
    source_snapshots = cast(list[dict[str, object]], snapshot["source_snapshots"])
    snapshot["source_snapshots"] = [
        {**source_snapshots[0], "content_sha256": row.content_sha256}
    ]
    _CompletionService.completion = _completion({"test_cases": [{"title": "Claim reward"}]})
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
    assert len(result["snapshot_results"]) == 1
    assert (
        result["snapshot_results"][0]["snapshot_id"]
        == snapshot["source_snapshots"][0]["snapshot_id"]
    )
    assert result["snapshot_results"][0]["raw_output"] == {
        "test_cases": [{"title": "Claim reward"}]
    }
    assert len(_CompletionService.rendered_messages) == 1


@pytest.mark.asyncio
async def test_execute_rejects_wrong_business_type() -> None:
    """执行快照业务类型不匹配时应拒绝按测试用例任务执行。"""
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
