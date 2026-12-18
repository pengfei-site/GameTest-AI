from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.test_points.models import TestPoint, TestPointVersion
from app.test_points.result_writer import TestPointTaskResultWriter


def _batch() -> SimpleNamespace:
    analysis_id, module_id = uuid4(), uuid4()
    return SimpleNamespace(
        id=uuid4(),
        analysis_id=analysis_id,
        module_id=module_id,
        context_snapshot={
            "analysis_id": str(analysis_id),
            "analysis_result": {
                "modules": [
                    {
                        "module_id": str(module_id),
                        "module_key": "REFUND",
                        "module_name": "Refund",
                    }
                ]
            },
            "business_rules": [
                {
                    "rule_id": "R-001",
                    "rule_text": "A refund may be submitted within 30 days.",
                    "module_id": str(module_id),
                    "module_key": "REFUND",
                    "status": "confirmed",
                }
            ],
        },
        organization_id=uuid4(),
        project_id=uuid4(),
        ai_task_id=uuid4(),
        batch_no=2,
        status="queued",
        started_at=None,
        finished_at=None,
        context_sha256="a" * 64,
        prompt_version_id=uuid4(),
        model_config_id=uuid4(),
        requested_by=uuid4(),
        result_summary={},
    )


def _task(batch: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(
        id=batch.ai_task_id,
        business_id=batch.id,
        organization_id=batch.organization_id,
        project_id=batch.project_id,
        started_at=datetime.now(UTC),
        error_code=None,
    )


def _point(point_id: str = "TP-001") -> dict[str, str]:
    return {
        "point_id": point_id,
        "requirement_id": "R-001",
        "category": "positive",
        "title": "Submit a valid refund",
        "test_objective": "Verify that a valid refund can be submitted",
        "coverage_description": "Submit a refund within the allowed period",
        "priority": "P1",
        "source_rule": "A refund may be submitted within 30 days.",
    }


def _result(batch: SimpleNamespace, *, validation_result: str = "passed") -> dict[str, object]:
    return {
        "batch_id": str(batch.id),
        "context_sha256": batch.context_sha256,
        "test_point_collection": {"points": [_point()]},
        "validation": {
            "validator_name": "test_point_content",
            "validator_version": "1.0.0",
            "result": validation_result,
            "passed": True,
            "total": 1,
            "error_count": 0,
            "warning_count": 1 if validation_result == "passed_with_warnings" else 0,
            "warnings": [{"code": "POSSIBLE_DUPLICATE", "point_ids": ["TP-001", "TP-002"]}]
            if validation_result == "passed_with_warnings"
            else [],
            "parameterized_candidates": [],
            "metrics": {"total_points": 1},
        },
        "usage": {"prompt_tokens": 12, "completion_tokens": 18, "total_tokens": 30},
        "provider_request_id": "provider-request-1",
        "finish_reason": "stop",
    }


def _session(batch: SimpleNamespace) -> Mock:
    session = Mock()
    session.scalar = AsyncMock(return_value=batch)
    session.add = Mock()
    module = SimpleNamespace(
        id=batch.module_id,
        analysis_id=batch.analysis_id,
        organization_id=batch.organization_id,
        project_id=batch.project_id,
        module_key="REFUND",
        module_name="Refund",
    )
    session.scalars = AsyncMock(return_value=[module])
    return session


@pytest.mark.asyncio
async def test_on_claim_moves_batch_to_running_in_claim_transaction() -> None:
    """Worker claim 时应在同一事务内将生成批次推进为 running。"""
    batch = _batch()
    task = _task(batch)
    session = _session(batch)

    await TestPointTaskResultWriter().on_claim(session, task)

    assert batch.status == "running"
    assert batch.started_at == task.started_at
    session.scalar.assert_awaited_once()


@pytest.mark.asyncio
async def test_apply_success_creates_point_and_v1_with_matching_content_hash() -> None:
    """成功结果应创建 TestPoint 与内容 hash 匹配的 V1 版本。"""
    batch = _batch()
    task = _task(batch)
    session = _session(batch)

    await TestPointTaskResultWriter().apply(
        session, task, outcome="succeeded", result=_result(batch)
    )

    added = [call.args[0] for call in session.add.call_args_list]
    points = [item for item in added if isinstance(item, TestPoint)]
    versions = [item for item in added if isinstance(item, TestPointVersion)]
    assert len(points) == 1
    assert len(versions) == 1
    assert points[0].point_key == "TP-0001"
    assert points[0].analysis_id == batch.analysis_id
    assert points[0].module_id == batch.module_id
    assert versions[0].content["point_id"] == "TP-001"
    assert points[0].current_version_no == 1
    assert points[0].current_version_id == versions[0].id
    assert points[0].current_content == versions[0].content
    assert versions[0].test_point_id == points[0].id
    assert versions[0].version_no == 1
    assert versions[0].change_source == "generated"
    assert versions[0].created_by == batch.requested_by
    assert len(versions[0].content_sha256) == 64
    assert versions[0].content["module"] == "Refund"
    assert batch.status == "succeeded"
    assert batch.finished_at is not None
    assert batch.result_summary["generated_count"] == 1
    assert batch.result_summary["validation"]["result"] == "passed"


@pytest.mark.asyncio
async def test_apply_accepts_passed_with_warnings_and_preserves_warnings() -> None:
    """Validator 警告不阻断可接受结果，且警告应保存在批次摘要中。"""
    batch = _batch()
    session = _session(batch)

    await TestPointTaskResultWriter().apply(
        session,
        _task(batch),
        outcome="succeeded",
        result=_result(batch, validation_result="passed_with_warnings"),
    )

    assert batch.status == "succeeded"
    assert batch.result_summary["validation"]["result"] == "passed_with_warnings"
    assert batch.result_summary["validation"]["warning_count"] == 1
    assert len(batch.result_summary["validation"]["warnings"]) == 1


@pytest.mark.parametrize(
    ("outcome", "expected_code"),
    [("failed", "PROVIDER_ERROR"), ("cancelled", "TASK_CANCELLED")],
)
@pytest.mark.asyncio
async def test_terminal_failure_or_cancellation_updates_batch_without_points(
    outcome: str,
    expected_code: str,
) -> None:
    """任务失败或取消时只更新批次终态，不创建测试点及版本。"""
    batch = _batch()
    task = _task(batch)
    task.error_code = "PROVIDER_ERROR" if outcome == "failed" else None
    session = _session(batch)

    await TestPointTaskResultWriter().apply(session, task, outcome=outcome, result=None)

    assert batch.status == outcome
    assert batch.finished_at is not None
    assert batch.result_summary["error_code"] == expected_code
    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_apply_rejects_validation_failure_without_inserting_points() -> None:
    """Validator 未通过时 ResultWriter 不得写入测试点或版本。"""
    batch = _batch()
    result = _result(batch)
    result["validation"] = {"passed": False, "result": "failed"}
    session = _session(batch)

    with pytest.raises(RuntimeError, match="did not pass content validation"):
        await TestPointTaskResultWriter().apply(
            session, _task(batch), outcome="succeeded", result=result
        )

    session.add.assert_not_called()
    assert batch.status == "queued"


@pytest.mark.asyncio
async def test_apply_rejects_result_from_another_context() -> None:
    """结果上下文 hash 与批次快照不一致时应拒绝持久化。"""
    batch = _batch()
    result = _result(batch)
    result["context_sha256"] = "b" * 64
    session = _session(batch)

    with pytest.raises(RuntimeError, match="context hash"):
        await TestPointTaskResultWriter().apply(
            session, _task(batch), outcome="succeeded", result=result
        )

    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_apply_rejects_duplicate_point_ids_before_inserting() -> None:
    """AI 返回重复 point_id 时应拒绝整批写入，不能生成重复内容标识。"""
    batch = _batch()
    result = _result(batch)
    collection = result["test_point_collection"]
    assert isinstance(collection, dict)
    collection["points"] = [_point(), _point()]
    session = _session(batch)

    with pytest.raises(RuntimeError, match="duplicate point identifiers"):
        await TestPointTaskResultWriter().apply(
            session, _task(batch), outcome="succeeded", result=result
        )

    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_apply_rejects_overlong_point_id_before_inserting() -> None:
    """超出 point_id 内容字段长度限制时应在写入前拒绝。"""
    batch = _batch()
    result = _result(batch)
    collection = result["test_point_collection"]
    assert isinstance(collection, dict)
    collection["points"] = [_point("X" * 81)]
    session = _session(batch)

    with pytest.raises(RuntimeError, match="1 to 80"):
        await TestPointTaskResultWriter().apply(
            session, _task(batch), outcome="succeeded", result=result
        )

    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_apply_assigns_different_modules_from_each_source_rule() -> None:
    """同一批次中的测试点必须分别继承各自来源业务规则的模块。"""
    batch = _batch()
    second_module_id = uuid4()
    batch.context_snapshot["analysis_result"]["modules"].append(
        {
            "module_id": str(second_module_id),
            "module_key": "LOGIN",
            "module_name": "Account login",
        }
    )
    batch.context_snapshot["business_rules"].append(
        {
            "rule_id": "R-LOGIN",
            "rule_text": "A player can log in with valid credentials.",
            "module_id": str(second_module_id),
            "module_key": "LOGIN",
            "status": "confirmed",
        }
    )
    second_point = {
        **_point("TP-002"),
        "requirement_id": "R-LOGIN",
        "source_rule": "A player can log in with valid credentials.",
    }
    result = _result(batch)
    result["test_point_collection"] = {"points": [_point(), second_point]}
    session = _session(batch)
    session.scalars = AsyncMock(
        return_value=[
            SimpleNamespace(
                id=batch.module_id,
                analysis_id=batch.analysis_id,
                organization_id=batch.organization_id,
                project_id=batch.project_id,
                module_key="REFUND",
                module_name="Refund",
            ),
            SimpleNamespace(
                id=second_module_id,
                analysis_id=batch.analysis_id,
                organization_id=batch.organization_id,
                project_id=batch.project_id,
                module_key="LOGIN",
                module_name="Account login",
            ),
        ]
    )
    await TestPointTaskResultWriter().apply(
        session, _task(batch), outcome="succeeded", result=result
    )
    points = [
        call.args[0] for call in session.add.call_args_list if isinstance(call.args[0], TestPoint)
    ]
    assert [point.module_id for point in points] == [batch.module_id, second_module_id]
    assert [point.current_content["module"] for point in points] == ["Refund", "Account login"]


@pytest.mark.asyncio
async def test_apply_rejects_ai_supplied_module_fields_before_inserting() -> None:
    """AI 不得通过集合级或测试点级模块字段指定归属。"""
    batch = _batch()
    result = _result(batch)
    collection = result["test_point_collection"]
    assert isinstance(collection, dict)
    collection["module"] = "Forged"
    session = _session(batch)
    with pytest.raises(RuntimeError, match="unsupported fields"):
        await TestPointTaskResultWriter().apply(
            session, _task(batch), outcome="succeeded", result=result
        )
    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_apply_rejects_source_rule_without_valid_module_mapping() -> None:
    """来源业务规则没有有效模块映射时必须 fail-closed。"""
    batch = _batch()
    batch.context_snapshot["business_rules"][0]["module_id"] = str(uuid4())
    session = _session(batch)
    with pytest.raises(RuntimeError, match="invalid analysis module"):
        await TestPointTaskResultWriter().apply(
            session, _task(batch), outcome="succeeded", result=_result(batch)
        )
    session.add.assert_not_called()



@pytest.mark.asyncio
async def test_apply_rejects_source_rule_without_explicit_confirmation_status() -> None:
    """缺少规则确认状态时不得将其默认视为已确认。"""
    batch = _batch()
    del batch.context_snapshot["business_rules"][0]["status"]
    session = _session(batch)
    with pytest.raises(RuntimeError, match="invalid confirmation status"):
        await TestPointTaskResultWriter().apply(
            session, _task(batch), outcome="succeeded", result=_result(batch)
        )
    session.add.assert_not_called()
