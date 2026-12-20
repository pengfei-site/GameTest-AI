from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api import projects as projects_api
from app.workbench.schemas import WorkbenchSummaryEnvelope
from app.workbench.service import ProjectWorkbenchService
from app.workbench.service import (
    AI_TASK_STATUSES,
    ANALYSIS_STATUSES,
    GENERATION_BATCH_STATUSES,
    REQUIREMENT_PARSE_STATUSES,
    _zero_counts,
)


def test_workbench_status_dictionaries_are_complete_and_zero_filled() -> None:
    """状态字典必须保留完整契约键，并将无记录状态补零。"""
    assert _zero_counts(REQUIREMENT_PARSE_STATUSES) == {
        "pending": 0,
        "queued": 0,
        "running": 0,
        "succeeded": 0,
        "failed": 0,
    }
    assert _zero_counts(ANALYSIS_STATUSES) == {
        "queued": 0,
        "running": 0,
        "succeeded": 0,
        "failed": 0,
        "cancelled": 0,
    }
    assert _zero_counts(GENERATION_BATCH_STATUSES) == {
        "queued": 0,
        "running": 0,
        "succeeded": 0,
        "partial": 0,
        "failed": 0,
        "cancelled": 0,
    }
    assert _zero_counts(AI_TASK_STATUSES) == {
        "queued": 0,
        "running": 0,
        "succeeded": 0,
        "partial": 0,
        "failed": 0,
        "cancel_requested": 0,
        "cancelled": 0,
    }


@pytest.mark.asyncio
async def test_workbench_summary_uses_independent_region_permissions(monkeypatch) -> None:
    """项目可读时，各业务区域权限应独立传递给只读聚合服务。"""
    project_id = uuid4()
    organization_id = uuid4()
    principal = SimpleNamespace(user=SimpleNamespace(id=uuid4()))
    request = SimpleNamespace(state=SimpleNamespace(request_id="req-workbench"))
    session = object()
    permissions = {
        "requirement.read": True,
        "test_point.read": False,
        "test_case.read": True,
        "ai_task.read": False,
    }
    summary = {
        "project": {
            "id": project_id,
            "organization_id": organization_id,
            "name": "Project",
            "key": "PROJECT",
            "description": None,
            "status": "active",
            "created_at": datetime.now(UTC),
            "updated_at": datetime.now(UTC),
        },
        "requirements": {
            "available": True,
            "document_count": 0,
            "documents_without_version_count": 0,
            "latest_version_parse_status_counts": _zero_counts(REQUIREMENT_PARSE_STATUSES),
            "current_analysis_status_counts": _zero_counts(ANALYSIS_STATUSES),
            "documents_without_current_analysis_count": 0,
            "pending_confirmation_count": 0,
        },
        "test_points": {"available": False},
        "test_cases": {
            "available": True,
            "active_count": 0,
            "generation_batch_status_counts": _zero_counts(GENERATION_BATCH_STATUSES),
            "latest_batch": None,
        },
        "ai_tasks": {"available": False},
        "generated_at": datetime.now(UTC),
    }
    require_project = AsyncMock(return_value=organization_id)
    has_permission = AsyncMock(
        side_effect=lambda user_id, org_id, permission: permissions[permission]
    )
    service_summary = AsyncMock(return_value=summary)
    monkeypatch.setattr(projects_api, "_require_project_permission", require_project)
    monkeypatch.setattr(projects_api.IdentityRepository, "has_permission", has_permission)
    monkeypatch.setattr(projects_api.ProjectWorkbenchService, "summary", service_summary)

    response = await projects_api.get_project_workbench_summary(
        project_id=project_id,
        request=request,
        principal=principal,
        session=session,
    )

    require_project.assert_awaited_once_with(project_id, "project.read", principal, session)
    service_summary.assert_awaited_once_with(
        project_id=project_id,
        organization_id=organization_id,
        permissions={
            "requirements": True,
            "test_points": False,
            "test_cases": True,
            "ai_tasks": False,
        },
    )
    assert response["meta"] == {"request_id": "req-workbench"}
    assert response["data"]["test_points"] == {"available": False}
    assert response["data"]["ai_tasks"] == {"available": False}
    serialized = WorkbenchSummaryEnvelope.model_validate(response).model_dump(exclude_unset=True)
    assert serialized["data"]["test_points"] == {"available": False}
    assert serialized["data"]["test_cases"]["latest_batch"] is None


@pytest.mark.asyncio
async def test_workbench_summary_returns_not_found_without_project_read(monkeypatch) -> None:
    """项目不可见时，摘要接口必须沿用项目资源的统一 404 语义。"""
    project_id = uuid4()
    principal = SimpleNamespace(user=SimpleNamespace(id=uuid4()))
    request = SimpleNamespace(state=SimpleNamespace(request_id=None))
    monkeypatch.setattr(
        projects_api,
        "_require_project_permission",
        AsyncMock(side_effect=HTTPException(status_code=404, detail="Project not found")),
    )
    service_summary = AsyncMock()
    monkeypatch.setattr(projects_api.ProjectWorkbenchService, "summary", service_summary)

    with pytest.raises(HTTPException) as exc_info:
        await projects_api.get_project_workbench_summary(
            project_id=project_id,
            request=request,
            principal=principal,
            session=object(),
        )

    assert exc_info.value.status_code == 404
    service_summary.assert_not_awaited()



@pytest.mark.asyncio
async def test_requirements_summary_returns_zero_counts_when_no_requirement_data() -> None:
    """没有需求文档、版本、分析或确认事件时，需求摘要应完整返回零值。"""
    session = AsyncMock()
    session.scalar.side_effect = [0, 0, 0, 0]
    empty_rows = SimpleNamespace(all=lambda: [])
    session.execute.side_effect = [empty_rows, empty_rows]

    result = await ProjectWorkbenchService(session)._requirements_summary(uuid4(), uuid4())

    assert result == {
        "available": True,
        "document_count": 0,
        "documents_without_version_count": 0,
        "latest_version_parse_status_counts": {
            "pending": 0,
            "queued": 0,
            "running": 0,
            "succeeded": 0,
            "failed": 0,
        },
        "current_analysis_status_counts": {
            "queued": 0,
            "running": 0,
            "succeeded": 0,
            "failed": 0,
            "cancelled": 0,
        },
        "documents_without_current_analysis_count": 0,
        "pending_confirmation_count": 0,
    }
    assert session.scalar.await_count == 4
    assert session.execute.await_count == 2


@pytest.mark.asyncio
async def test_requirements_summary_query_keeps_unresolved_questions_without_events_pending() -> None:
    """成功分析中的问题没有确认事件时，查询必须保留无事件问题的待确认判定。"""
    session = AsyncMock()
    session.scalar.side_effect = [0, 0, 0, 2]
    empty_rows = SimpleNamespace(all=lambda: [])
    session.execute.side_effect = [empty_rows, empty_rows]

    result = await ProjectWorkbenchService(session)._requirements_summary(uuid4(), uuid4())

    pending_query = session.scalar.await_args_list[-1].args[0]
    query_sql = str(pending_query)
    assert result["pending_confirmation_count"] == 2
    assert "workbench_successful_analyses" in query_sql
    assert "workbench_latest_question_events" in query_sql
    assert "LEFT OUTER JOIN" in query_sql
    assert "event_id IS NULL" in query_sql


@pytest.mark.asyncio
async def test_test_points_summary_returns_empty_asset_and_batch_values() -> None:
    """没有测试点和生成批次时，测试点摘要应补零并返回空的最新批次。"""
    session = AsyncMock()
    session.scalar.return_value = 0
    session.execute.side_effect = [
        SimpleNamespace(all=lambda: []),
        SimpleNamespace(first=lambda: None),
    ]

    result = await ProjectWorkbenchService(session)._test_points_summary(uuid4(), uuid4())

    assert result == {
        "available": True,
        "active_count": 0,
        "generation_batch_status_counts": {
            "queued": 0,
            "running": 0,
            "succeeded": 0,
            "partial": 0,
            "failed": 0,
            "cancelled": 0,
        },
        "latest_batch": None,
    }
    assert session.scalar.await_count == 1
    assert session.execute.await_count == 2


@pytest.mark.asyncio
async def test_test_cases_summary_returns_empty_asset_and_batch_values() -> None:
    """没有测试用例和生成批次时，Case 摘要应补零并返回空的最新批次。"""
    session = AsyncMock()
    session.scalar.return_value = 0
    session.execute.side_effect = [
        SimpleNamespace(all=lambda: []),
        SimpleNamespace(first=lambda: None),
    ]

    result = await ProjectWorkbenchService(session)._test_cases_summary(uuid4(), uuid4())

    assert result == {
        "available": True,
        "active_count": 0,
        "generation_batch_status_counts": {
            "queued": 0,
            "running": 0,
            "succeeded": 0,
            "partial": 0,
            "failed": 0,
            "cancelled": 0,
        },
        "latest_batch": None,
    }
    assert session.scalar.await_count == 1
    assert session.execute.await_count == 2


@pytest.mark.asyncio
async def test_ai_tasks_summary_returns_zero_for_every_status_without_tasks() -> None:
    """项目没有 AI 任务时，所有任务状态都应补零。"""
    session = AsyncMock()
    session.execute.return_value = SimpleNamespace(all=lambda: [])

    result = await ProjectWorkbenchService(session)._ai_tasks_summary(uuid4(), uuid4())

    assert result == {
        "available": True,
        "status_counts": {
            "queued": 0,
            "running": 0,
            "succeeded": 0,
            "partial": 0,
            "failed": 0,
            "cancel_requested": 0,
            "cancelled": 0,
        },
    }
    session.execute.assert_awaited_once()
