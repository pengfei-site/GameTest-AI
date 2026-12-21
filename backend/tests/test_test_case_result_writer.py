from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.test_cases.models import TestCase as _TestCase
from app.test_cases.models import TestCaseVersion as _TestCaseVersion
from app.test_cases.result_writer import (
    TestCaseTaskResultWriter,
)
from app.test_cases.result_writer import (
    TestCaseTaskResultWriterRouter as _TestCaseTaskResultWriterRouter,
)
from app.test_points.service import _sha256


@pytest.mark.asyncio
async def test_router_applies_test_point_results() -> None:
    """共享结果路由器必须将测试点终态结果交给 G6 Writer 持久化。"""
    router = _TestCaseTaskResultWriterRouter()
    router.test_point_generation.apply = AsyncMock()
    session = Mock()
    task = SimpleNamespace(business_type="test_point_generation")
    result = {"test_point_collection": {"points": []}}

    await router.apply(session, task, outcome="succeeded", result=result)

    router.test_point_generation.apply.assert_awaited_once_with(
        session,
        task,
        outcome="succeeded",
        result=result,
    )


def _batch() -> SimpleNamespace:
    source_batch_id = uuid4()
    context = {"business_rules": [{"rule_id": "R-LOGIN", "rule_text": "User can sign in"}]}
    return SimpleNamespace(
        id=uuid4(),
        organization_id=uuid4(),
        project_id=uuid4(),
        source_test_point_batch_id=source_batch_id,
        ai_task_id=uuid4(),
        status="queued",
        started_at=None,
        finished_at=None,
        result_summary={},
        prompt_version_id=uuid4(),
        model_config_id=uuid4(),
        requested_by=uuid4(),
        context_snapshot=context,
        context_sha256=_sha256(context),
    )


def _task(batch: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(
        id=batch.ai_task_id,
        business_id=batch.id,
        organization_id=batch.organization_id,
        project_id=batch.project_id,
        started_at=datetime.now(UTC),
        error_code=None,
        error_message=None,
        execution_snapshot={
            "context_sha256": batch.context_sha256,
            "context_snapshot": batch.context_snapshot,
            "source_test_point_batch_id": str(batch.source_test_point_batch_id),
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
        status="running",
        started_at=datetime.now(UTC),
        finished_at=None,
        generated_count=0,
        validation_summary={},
        error_code=None,
        error_message=None,
    )


def _source(
    batch: SimpleNamespace, item: SimpleNamespace
) -> tuple[SimpleNamespace, SimpleNamespace]:
    content = {
        "module": "Account",
        "point_id": "TP-LOGIN",
        "requirement_id": "R-LOGIN",
        "category": "positive",
        "title": "User sign-in",
        "test_objective": "Verify a user can sign in",
        "coverage_description": "Valid credentials are accepted",
        "priority": "P1",
        "source_rule": "User can sign in",
    }
    snapshot = SimpleNamespace(
        id=item.test_point_snapshot_id,
        source_test_point_id=uuid4(),
        source_test_point_version_id=uuid4(),
        module_id=uuid4(),
        module_order=0,
        point_key="TP-0001",
        content_snapshot=content,
        content_sha256=_sha256(content),
    )
    source_batch = SimpleNamespace(
        id=batch.source_test_point_batch_id,
        organization_id=batch.organization_id,
        project_id=batch.project_id,
        context_snapshot=batch.context_snapshot,
        context_sha256=batch.context_sha256,
    )
    return snapshot, source_batch


def _result(batch: SimpleNamespace, items: list[SimpleNamespace]) -> dict[str, object]:
    return {
        "business_type": "test_case_generation",
        "batch_id": str(batch.id),
        "context_sha256": batch.context_sha256,
        "prompt_version_id": str(batch.prompt_version_id),
        "model_config_id": str(batch.model_config_id),
        "snapshot_results": [
            {
                "snapshot_id": str(item.test_point_snapshot_id),
                "raw_output": {
                    "candidates": [
                        {
                            "title": f"Case {index}",
                            "objective": "Verify successful authentication",
                            "steps": [
                                {
                                    "step_no": 1,
                                    "action": "Submit valid credentials",
                                    "expected_result": "The user is authenticated",
                                }
                            ],
                            "postconditions": [],
                            "priority": "P1",
                        }
                    ]
                },
                "raw_content": json.dumps(
                    {
                        "candidates": [
                            {
                                "title": f"Case {index}",
                                "objective": "Verify successful authentication",
                                "postconditions": [],
                                "steps": [
                                    {
                                        "step_no": 1,
                                        "action": "Submit valid credentials",
                                        "expected_result": "The user is authenticated",
                                    }
                                ],
                                "priority": "P1",
                            }
                        ]
                    }
                ),
                "usage": {"total_tokens": 30},
                "provider_request_id": f"provider-{index}",
                "finish_reason": "stop",
            }
            for index, item in enumerate(items, start=1)
        ],
    }


def _apply_session(
    batch: SimpleNamespace,
    items: list[SimpleNamespace],
    snapshots: list[SimpleNamespace],
    source_batch: SimpleNamespace,
) -> Mock:
    session = Mock()
    session.flush = AsyncMock()
    session.scalar = AsyncMock(side_effect=[batch, source_batch])
    session.scalars = AsyncMock(
        side_effect=[
            SimpleNamespace(all=lambda: items),
            SimpleNamespace(all=lambda: snapshots),
        ]
    )
    return session


def _print_test_point(test_name: str) -> None:
    print("测试点：G7-07 ResultWriter Item 校验、失败隔离与 Batch 聚合")
    print(f"pytest nodeid：tests/test_test_case_result_writer.py::{test_name}")


@pytest.mark.asyncio
async def test_on_claim_marks_batch_and_queued_items_running() -> None:
    """Worker claim 时应在同一事务内推进 Batch 与排队 Item 的运行状态。"""
    _print_test_point("test_on_claim_marks_batch_and_queued_items_running")
    batch = _batch()
    items = [_item(batch, uuid4()), _item(batch, uuid4())]
    session = Mock()
    session.scalar = AsyncMock(return_value=batch)
    session.scalars = AsyncMock(return_value=SimpleNamespace(all=lambda: items))

    await TestCaseTaskResultWriter().on_claim(session, _task(batch))

    assert batch.status == "running"
    assert batch.started_at is not None
    assert all(item.status == "running" for item in items)


@pytest.mark.asyncio
async def test_apply_validates_each_snapshot_and_aggregates_success() -> None:
    """全部 Item 校验通过时应记录规范化结果并将 Batch 聚合为 succeeded。"""
    _print_test_point("test_apply_validates_each_snapshot_and_aggregates_success")
    batch = _batch()
    items = [_item(batch, uuid4())]
    snapshot, source_batch = _source(batch, items[0])
    session = _apply_session(batch, items, [snapshot], source_batch)

    result = _result(batch, items)
    raw_cases = result["snapshot_results"][0]["raw_output"]["candidates"]
    raw_cases.append(
        {
            "title": "Case 1 additional path",
            "objective": "Verify invalid credentials are rejected",
            "steps": [
                {
                    "step_no": 1,
                    "action": "Submit invalid credentials",
                    "expected_result": "The user remains unauthenticated",
                }
            ],
            "postconditions": [],
            "priority": "P2",
        }
    )
    result["snapshot_results"][0]["raw_content"] = json.dumps(
        result["snapshot_results"][0]["raw_output"]
    )

    await TestCaseTaskResultWriter().apply(
        session, _task(batch), outcome="succeeded", result=result
    )

    inserted = [row for call in session.add_all.call_args_list for row in call.args[0]]
    cases = [row for row in inserted if isinstance(row, _TestCase)]
    versions = [row for row in inserted if isinstance(row, _TestCaseVersion)]
    assert batch.status == "succeeded"
    assert items[0].status == "succeeded"
    assert items[0].generated_count == 2
    assert items[0].validation_summary["stage"] == "validated"
    assert [case.case_key for case in cases] == ["TC-0001", "TC-0002"]
    assert [case.case_no for case in cases] == [1, 2]
    assert items[0].validation_summary["validated_cases"][0]["case_key"] == "TC-0001"
    assert batch.result_summary["case_numbering"] == {"start": "TC-0001", "end": "TC-0002"}
    assert len(versions) == 2
    assert {version.version_no for version in versions} == {1}
    assert all(case.current_version_no == 1 for case in cases)
    assert {case.current_version_id for case in cases} == {version.id for version in versions}
    assert all(version.content_sha256 == _sha256(version.content) for version in versions)
    assert all(version.change_source == "generated" for version in versions)
    assert batch.result_summary["succeeded_item_count"] == 1
    assert batch.result_summary["failed_item_count"] == 0
    assert session.add.assert_not_called() is None


@pytest.mark.asyncio
async def test_apply_inherits_module_from_each_snapshot_in_mixed_module_batch() -> None:
    """混合模块批次中的每条 Case 必须继承各自来源 Snapshot 的 module_id。"""
    _print_test_point("test_apply_inherits_module_from_each_snapshot_in_mixed_module_batch")
    batch = _batch()
    items = [_item(batch, uuid4()) for _ in range(3)]
    module_ids = [uuid4(), uuid4(), uuid4()]
    snapshots_and_source = [_source(batch, item) for item in items]
    for (snapshot, _source_batch), module_id in zip(snapshots_and_source, module_ids, strict=True):
        snapshot.module_id = module_id

    snapshots = [row[0] for row in snapshots_and_source]
    session = _apply_session(batch, items, snapshots, snapshots_and_source[0][1])
    await TestCaseTaskResultWriter().apply(
        session, _task(batch), outcome="succeeded", result=_result(batch, items)
    )

    inserted = [row for call in session.add_all.call_args_list for row in call.args[0]]
    cases = [row for row in inserted if isinstance(row, _TestCase)]
    versions = [row for row in inserted if isinstance(row, _TestCaseVersion)]
    assert len(cases) == len(versions) == 3
    assert {case.test_point_snapshot_id: case.module_id for case in cases} == {
        snapshot.id: snapshot.module_id for snapshot in snapshots
    }
    assert all("module_id" not in case.current_content for case in cases)
    assert all("module_id" not in version.content for version in versions)
    assert batch.status == "succeeded"
    assert [item.status for item in items] == ["succeeded", "succeeded", "succeeded"]


@pytest.mark.asyncio
async def test_apply_numbers_cases_by_module_order_then_point_key_across_items() -> None:
    """跨 Item 编号必须先按模块原始顺序，再按模块内测试点编号排序。"""
    batch = _batch()
    items = [_item(batch, uuid4()) for _ in range(3)]
    sources = [_source(batch, item) for item in items]
    snapshots = [row[0] for row in sources]
    snapshots[0].module_order = 1
    snapshots[0].point_key = "TP-0001"
    snapshots[1].module_order = 0
    snapshots[1].point_key = "TP-0002"
    snapshots[2].module_order = 0
    snapshots[2].point_key = "TP-0001"
    ordered_snapshots = [snapshots[2], snapshots[1], snapshots[0]]
    session = _apply_session(batch, items, ordered_snapshots, sources[0][1])

    await TestCaseTaskResultWriter().apply(
        session, _task(batch), outcome="succeeded", result=_result(batch, items)
    )

    inserted = [row for call in session.add_all.call_args_list for row in call.args[0]]
    cases = [row for row in inserted if isinstance(row, _TestCase)]
    by_snapshot = {case.test_point_snapshot_id: case for case in cases}
    assert by_snapshot[snapshots[2].id].case_no == 1
    assert by_snapshot[snapshots[1].id].case_no == 2
    assert by_snapshot[snapshots[0].id].case_no == 3
    assert [case.case_key for case in sorted(cases, key=lambda row: row.case_no)] == [
        "TC-0001",
        "TC-0002",
        "TC-0003",
    ]


@pytest.mark.asyncio
async def test_apply_isolates_invalid_item_and_aggregates_partial() -> None:
    """单个 Item 内容不合法时只隔离该 Item，其他有效 Item 应保留成功结果。"""
    _print_test_point("test_apply_isolates_invalid_item_and_aggregates_partial")
    batch = _batch()
    items = [_item(batch, uuid4()), _item(batch, uuid4())]
    snapshots_and_source = [_source(batch, item) for item in items]
    result = _result(batch, items)
    raw_results = result["snapshot_results"]
    assert isinstance(raw_results, list)
    raw_results[1]["raw_output"]["candidates"][0]["unexpected"] = True
    session = _apply_session(
        batch,
        items,
        [row[0] for row in snapshots_and_source],
        snapshots_and_source[0][1],
    )

    await TestCaseTaskResultWriter().apply(
        session, _task(batch), outcome="succeeded", result=result
    )

    inserted = [row for call in session.add_all.call_args_list for row in call.args[0]]
    assert sum(isinstance(row, _TestCase) for row in inserted) == 1
    assert sum(isinstance(row, _TestCaseVersion) for row in inserted) == 1
    generated_cases = [row for row in inserted if isinstance(row, _TestCase)]
    assert [case.case_no for case in generated_cases] == [1]
    assert [case.case_key for case in generated_cases] == ["TC-0001"]
    assert [item.status for item in items] == ["succeeded", "failed"]
    assert [item.generated_count for item in items] == [1, 0]
    assert batch.status == "partial"
    assert batch.result_summary["succeeded_item_count"] == 1
    assert batch.result_summary["failed_item_count"] == 1


@pytest.mark.asyncio
async def test_apply_rejects_missing_snapshot_result_before_any_item_write() -> None:
    """Provider 结果缺少 Snapshot 时必须整体拒绝，不能留下部分 Item 写入。"""
    _print_test_point("test_apply_rejects_missing_snapshot_result_before_any_item_write")
    batch = _batch()
    items = [_item(batch, uuid4()), _item(batch, uuid4())]
    snapshots_and_source = [_source(batch, item) for item in items]
    result = _result(batch, items)
    result["snapshot_results"] = result["snapshot_results"][:1]
    session = _apply_session(
        batch,
        items,
        [row[0] for row in snapshots_and_source],
        snapshots_and_source[0][1],
    )

    with pytest.raises(RuntimeError, match="exactly one result per Snapshot"):
        await TestCaseTaskResultWriter().apply(
            session, _task(batch), outcome="succeeded", result=result
        )

    assert all(item.validation_summary == {} for item in items)
    assert all(item.status == "running" for item in items)


@pytest.mark.asyncio
async def test_apply_marks_all_items_failed_when_task_execution_fails() -> None:
    """G5 Attempt 最终失败时应将尚未终态的 Item 隔离为 failed。"""
    _print_test_point("test_apply_marks_all_items_failed_when_task_execution_fails")
    batch = _batch()
    items = [_item(batch, uuid4()), _item(batch, uuid4())]
    task = _task(batch)
    task.error_code = "PROVIDER_UNAVAILABLE"
    task.error_message = "Provider is unavailable"
    session = Mock()
    session.scalar = AsyncMock(return_value=batch)
    session.scalars = AsyncMock(return_value=SimpleNamespace(all=lambda: items))

    await TestCaseTaskResultWriter().apply(session, task, outcome="failed", result=None)

    assert batch.status == "failed"
    assert all(item.status == "failed" for item in items)
    assert all(item.error_code == "PROVIDER_UNAVAILABLE" for item in items)


@pytest.mark.asyncio
async def test_apply_fails_item_when_frozen_context_digest_does_not_match() -> None:
    """冻结 G6 context hash 不一致时应失败隔离 Item，而不是使用新上下文替代。"""
    _print_test_point("test_apply_fails_item_when_frozen_context_digest_does_not_match")
    batch = _batch()
    items = [_item(batch, uuid4())]
    snapshot, source_batch = _source(batch, items[0])
    result = _result(batch, items)
    result["context_sha256"] = "0" * 64
    session = _apply_session(batch, items, [snapshot], source_batch)

    await TestCaseTaskResultWriter().apply(
        session, _task(batch), outcome="succeeded", result=result
    )

    assert batch.status == "failed"
    assert items[0].status == "failed"
    assert any(
        error["code"] == "SOURCE_CONTEXT_INTEGRITY_FAILED"
        for error in items[0].validation_summary["validation"]["errors"]
    )


@pytest.mark.asyncio
async def test_apply_rejects_result_from_different_prompt_or_model() -> None:
    """结果使用不同 PromptVersion 或 Model Config 时不得写入 Item。"""
    _print_test_point("test_apply_rejects_result_from_different_prompt_or_model")
    batch = _batch()
    items = [_item(batch, uuid4())]
    snapshot, source_batch = _source(batch, items[0])
    result = _result(batch, items)
    result["model_config_id"] = str(uuid4())
    session = _apply_session(batch, items, [snapshot], source_batch)

    with pytest.raises(RuntimeError, match="Model Config"):
        await TestCaseTaskResultWriter().apply(
            session, _task(batch), outcome="succeeded", result=result
        )

    assert items[0].validation_summary == {}
    assert items[0].status == "running"


@pytest.mark.asyncio
async def test_apply_replays_same_terminal_result_without_overwriting() -> None:
    """相同任务结果重复提交时应幂等返回，不重写已终态 Item。"""
    _print_test_point("test_apply_replays_same_terminal_result_without_overwriting")
    batch = _batch()
    items = [_item(batch, uuid4())]
    snapshot, source_batch = _source(batch, items[0])
    result = _result(batch, items)
    session = _apply_session(batch, items, [snapshot], source_batch)
    task = _task(batch)
    writer = TestCaseTaskResultWriter()

    await writer.apply(session, task, outcome="succeeded", result=result)
    inserted_count = sum(len(call.args[0]) for call in session.add_all.call_args_list)
    summary = dict(items[0].validation_summary)
    session.scalar = AsyncMock(return_value=batch)
    session.scalars = AsyncMock(return_value=SimpleNamespace(all=lambda: items))

    await writer.apply(session, task, outcome="succeeded", result=result)

    assert batch.status == "succeeded"
    assert items[0].validation_summary == summary
    assert sum(len(call.args[0]) for call in session.add_all.call_args_list) == inserted_count


@pytest.mark.asyncio
async def test_apply_persists_empty_candidate_result_as_success_with_warning() -> None:
    batch = _batch()
    items = [_item(batch, uuid4())]
    snapshot, source_batch = _source(batch, items[0])
    session = _apply_session(batch, items, [snapshot], source_batch)
    result = _result(batch, items)
    result["snapshot_results"][0]["raw_output"] = {"candidates": []}
    result["snapshot_results"][0]["raw_content"] = json.dumps({"candidates": []})

    await TestCaseTaskResultWriter().apply(
        session, _task(batch), outcome="succeeded", result=result
    )

    assert batch.status == "succeeded"
    assert items[0].status == "succeeded"
    assert items[0].generated_count == 0
    assert items[0].validation_summary["validation"]["result"] == "passed_with_warnings"
    assert items[0].validation_summary["validation"]["warnings"][0]["code"] == "TEST_CASES_EMPTY"
    session.add_all.assert_not_called()
