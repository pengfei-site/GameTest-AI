from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.test_cases.result_writer import TestCaseTaskResultWriter


def _batch() -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        organization_id=uuid4(),
        project_id=uuid4(),
        ai_task_id=uuid4(),
        status="queued",
        started_at=None,
        result_summary={},
        prompt_version_id=uuid4(),
        model_config_id=uuid4(),
    )


def _task(batch: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(
        id=batch.ai_task_id,
        business_id=batch.id,
        organization_id=batch.organization_id,
        project_id=batch.project_id,
        started_at=datetime.now(UTC),
        error_code=None,
        execution_snapshot={
            "context_sha256": "frozen-context-sha",
            "prompt_version_id": str(batch.prompt_version_id),
            "model_config_id": str(batch.model_config_id),
        },
    )


def _item(batch: SimpleNamespace, snapshot_id: object) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        organization_id=batch.organization_id,
        project_id=batch.project_id,
        test_case_generation_batch_id=batch.id,
        test_point_snapshot_id=snapshot_id,
        status="queued",
        started_at=None,
        generated_count=0,
        validation_summary={},
    )


def _session(batch: SimpleNamespace, items: list[SimpleNamespace]) -> Mock:
    session = Mock()
    session.scalar = AsyncMock(return_value=batch)
    session.scalars = AsyncMock(return_value=SimpleNamespace(all=lambda: items))
    return session


def _result(batch: SimpleNamespace, items: list[SimpleNamespace]) -> dict[str, object]:
    return {
        "business_type": "test_case_generation",
        "batch_id": str(batch.id),
        "context_sha256": "frozen-context-sha",
        "prompt_version_id": str(batch.prompt_version_id),
        "model_config_id": str(batch.model_config_id),
        "snapshot_results": [
            {
                "snapshot_id": str(item.test_point_snapshot_id),
                "raw_output": {"test_cases": [{"title": f"Case {index}"}]},
                "raw_content": f'{{"test_cases":[{{"title":"Case {index}"}}]}}',
                "usage": {"total_tokens": 30},
                "provider_request_id": f"provider-{index}",
                "finish_reason": "stop",
            }
            for index, item in enumerate(items, start=1)
        ],
    }


@pytest.mark.asyncio
async def test_on_claim_marks_batch_and_items_running() -> None:
    """Worker claim 时应在同一事务内推进 Batch 与排队 Item 的运行状态。"""
    batch = _batch()
    items = [_item(batch, uuid4()), _item(batch, uuid4())]
    session = _session(batch, items)

    await TestCaseTaskResultWriter().on_claim(session, _task(batch))

    assert batch.status == "running"
    assert batch.started_at is not None
    assert all(item.status == "running" for item in items)
    assert all(item.started_at is not None for item in items)


@pytest.mark.asyncio
async def test_apply_stages_raw_output_by_snapshot_without_marking_success() -> None:
    """ResultWriter 应将未经验证的原始结果精确写入对应 Snapshot Item。"""
    batch = _batch()
    items = [_item(batch, uuid4()), _item(batch, uuid4())]
    session = _session(batch, items)

    await TestCaseTaskResultWriter().apply(
        session, _task(batch), outcome="succeeded", result=_result(batch, items)
    )

    for index, item in enumerate(items, start=1):
        assert item.validation_summary["stage"] == "raw_pending_validation"
        assert item.validation_summary["raw_output"] == {"test_cases": [{"title": f"Case {index}"}]}
        assert item.validation_summary["provider_request_id"] == f"provider-{index}"
        assert item.generated_count == 0
        assert item.status == "queued"
    assert batch.status == "queued"
    assert batch.result_summary["stage"] == "raw_results_staged"
    assert batch.result_summary["validation_pending"] is True
    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_apply_rejects_missing_snapshot_result_before_staging() -> None:
    """Provider 结果缺少来源 Snapshot 时不得部分写入 Item。"""
    batch = _batch()
    items = [_item(batch, uuid4()), _item(batch, uuid4())]
    result = _result(batch, items)
    result["snapshot_results"] = result["snapshot_results"][:1]
    session = _session(batch, items)

    with pytest.raises(RuntimeError, match="exactly one result per Snapshot"):
        await TestCaseTaskResultWriter().apply(
            session, _task(batch), outcome="succeeded", result=result
        )

    assert all(item.validation_summary == {} for item in items)
    assert all(item.status == "queued" for item in items)


@pytest.mark.asyncio
async def test_apply_records_task_failure_without_premature_item_aggregation() -> None:
    """任务执行失败时应记录失败上下文但将 Item 终态聚合留给 G7-07。"""
    batch = _batch()
    items = [_item(batch, uuid4())]
    task = _task(batch)
    task.error_code = "PROVIDER_UNAVAILABLE"
    session = _session(batch, items)

    await TestCaseTaskResultWriter().apply(session, task, outcome="failed", result=None)

    assert batch.result_summary["stage"] == "execution_failed"
    assert batch.result_summary["error_code"] == "PROVIDER_UNAVAILABLE"
    assert batch.status == "queued"
    assert items[0].status == "queued"


@pytest.mark.asyncio
async def test_apply_rejects_result_from_different_frozen_context() -> None:
    """Provider 结果的 context hash 不匹配当前任务快照时应拒绝暂存。"""
    batch = _batch()
    items = [_item(batch, uuid4())]
    result = _result(batch, items)
    result["context_sha256"] = "different-context-sha"
    session = _session(batch, items)

    with pytest.raises(RuntimeError, match="context hash"):
        await TestCaseTaskResultWriter().apply(
            session, _task(batch), outcome="succeeded", result=result
        )

    assert items[0].validation_summary == {}


@pytest.mark.asyncio
async def test_apply_rejects_result_from_different_model_config() -> None:
    """Provider 结果的 Model Config 不匹配 Batch 时应拒绝暂存。"""
    batch = _batch()
    items = [_item(batch, uuid4())]
    result = _result(batch, items)
    result["model_config_id"] = str(uuid4())
    session = _session(batch, items)

    with pytest.raises(RuntimeError, match="Model Config"):
        await TestCaseTaskResultWriter().apply(
            session, _task(batch), outcome="succeeded", result=result
        )

    assert items[0].validation_summary == {}
