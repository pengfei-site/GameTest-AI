import asyncio
import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.models import AITask, AITaskAttempt, AITaskEvent
from app.ai_platform.task_service import AITaskService
from app.api.identity import (
    AuthenticatedPrincipal,
    get_current_principal,
    require_org_permission,
)
from app.identity.service import IdentityRepository
from app.infrastructure.db.session import get_session
from app.requirements.models import RequirementAnalysis
from app.test_cases.models import TestCaseGenerationBatch
from app.test_points.models import TestPointGenerationBatch

router = APIRouter(tags=["Tasks"])


def _meta(request: Request) -> dict[str, object]:
    return {"request_id": getattr(request.state, "request_id", None)}


def _relaunch_context(item: AITask, has_result_resource: bool) -> dict[str, object] | None:
    """仅为可重新发起且存在真实业务资源的终态任务暴露最小必要上下文。"""
    if not has_result_resource or item.status not in {"failed", "partial", "cancelled"}:
        return None

    if item.task_type == "requirement_analysis" and item.business_type == "requirement_analysis":
        return {"type": "requirement_analysis"}

    if item.task_type == "test_point_generation" and item.business_type == "test_point_generation":
        snapshot = item.execution_snapshot
        if not isinstance(snapshot, dict):
            return None
        generation_profile = snapshot.get("generation_profile")
        options = snapshot.get("options")
        if (
            not isinstance(generation_profile, str)
            or not generation_profile.strip()
            or not isinstance(options, dict)
        ):
            return None
        return {
            "type": "test_point_generation",
            "generation_profile": generation_profile,
            "options": options,
        }

    return None


async def _task(item: AITask, session: AsyncSession) -> dict[str, object]:
    result_resource: dict[str, str] | None = None
    if item.project_id is not None and item.business_id is not None:
        if item.business_type == "requirement_analysis":
            analysis = await session.scalar(
                select(RequirementAnalysis).where(
                    RequirementAnalysis.id == item.business_id,
                    RequirementAnalysis.ai_task_id == item.id,
                    RequirementAnalysis.organization_id == item.organization_id,
                    RequirementAnalysis.project_id == item.project_id,
                )
            )
            if analysis is not None:
                result_resource = {
                    "type": "requirement_analysis",
                    "id": str(analysis.id),
                    "href": (
                        f"/requirements?projectId={item.project_id}"
                        f"&documentId={analysis.requirement_document_id}"
                        f"&versionId={analysis.document_version_id}"
                        f"&analysisId={analysis.id}"
                    ),
                }
        elif item.business_type == "test_point_generation":
            batch = await session.scalar(
                select(TestPointGenerationBatch).where(
                    TestPointGenerationBatch.id == item.business_id,
                    TestPointGenerationBatch.ai_task_id == item.id,
                    TestPointGenerationBatch.organization_id == item.organization_id,
                    TestPointGenerationBatch.project_id == item.project_id,
                )
            )
            if batch is not None:
                result_resource = {
                    "type": "test_point_generation_batch",
                    "id": str(batch.id),
                    "href": f"/test-points?projectId={item.project_id}&batchId={batch.id}",
                }
        elif item.business_type == "test_case_generation":
            batch = await session.scalar(
                select(TestCaseGenerationBatch).where(
                    TestCaseGenerationBatch.id == item.business_id,
                    TestCaseGenerationBatch.ai_task_id == item.id,
                    TestCaseGenerationBatch.organization_id == item.organization_id,
                    TestCaseGenerationBatch.project_id == item.project_id,
                )
            )
            if batch is not None:
                result_resource = {
                    "type": "test_case_generation_batch",
                    "id": str(batch.id),
                    "href": f"/test-cases?projectId={item.project_id}&batchId={batch.id}",
                }

    return {
        "id": item.id,
        "organization_id": item.organization_id,
        "project_id": item.project_id,
        "task_type": item.task_type,
        "status": item.status,
        "business_type": item.business_type,
        "business_id": item.business_id,
        "model_config_id": item.model_config_id,
        "prompt_version_id": item.prompt_version_id,
        "progress": {"current": item.progress_current, "total": item.progress_total},
        "result_resource": result_resource,
        "relaunch": _relaunch_context(item, result_resource is not None),
        "error": (
            {"code": item.error_code, "message": item.error_message}
            if item.error_code or item.error_message
            else None
        ),
        "error_code": item.error_code,
        "error_message": item.error_message,
        "created_by": item.created_by,
        "created_at": item.created_at,
        "started_at": item.started_at,
        "finished_at": item.finished_at,
    }


def _event(item: AITaskEvent) -> dict[str, object]:
    return {
        "id": item.id,
        "task_id": item.task_id,
        "sequence_no": item.sequence_no,
        "event_type": item.event_type,
        "payload": item.payload,
        "created_at": item.created_at,
    }


@router.get("/organizations/{org_id}/ai-tasks")
async def list_tasks(
    org_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_org_permission("ai_task.read"))],
    session: Annotated[AsyncSession, Depends(get_session)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, object]:
    from sqlalchemy import func

    total = int(
        await session.scalar(select(func.count(AITask.id)).where(AITask.organization_id == org_id))
        or 0
    )
    result = await session.execute(
        select(AITask)
        .where(AITask.organization_id == org_id)
        .order_by(AITask.created_at.desc(), AITask.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    meta = _meta(request)
    meta.update({"page": page, "page_size": page_size, "total": total})
    items = [await _task(item, session) for item in result.scalars()]
    return {"data": items, "meta": meta}


async def _authorized_task(
    task_id: UUID,
    principal: AuthenticatedPrincipal,
    session: AsyncSession,
    permission: str,
) -> AITask:
    task = await session.get(AITask, task_id)
    if task is None or not await IdentityRepository(session).has_permission(
        principal.user.id, task.organization_id, permission
    ):
        raise HTTPException(status_code=404, detail="AI task not found")
    return task


@router.get("/ai-tasks/{task_id}")
async def get_task(
    task_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    task = await _authorized_task(task_id, principal, session, "ai_task.read")
    return {"data": await _task(task, session), "meta": _meta(request)}


@router.get("/ai-tasks/{task_id}/events")
async def list_task_events(
    task_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    task = await _authorized_task(task_id, principal, session, "ai_task.read")
    result = await session.execute(
        select(AITaskEvent).where(AITaskEvent.task_id == task.id).order_by(AITaskEvent.sequence_no)
    )
    return {"data": [_event(item) for item in result.scalars()], "meta": _meta(request)}


@router.post("/ai-tasks/{task_id}/cancel")
async def cancel_task(
    task_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    await _authorized_task(task_id, principal, session, "ai_task.cancel")
    task = await AITaskService(session).request_cancel(task_id)
    return {"data": await _task(task, session), "meta": _meta(request)}


async def _authorized_project_task(
    project_id: UUID,
    task_id: UUID,
    principal: AuthenticatedPrincipal,
    session: AsyncSession,
    permission: str,
) -> AITask:
    from app.projects.models import Project

    project = await session.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.deleted_at.is_(None),
        )
    )
    if project is None or not await IdentityRepository(session).has_permission(
        principal.user.id, project.organization_id, permission
    ):
        raise HTTPException(status_code=404, detail="Project not found")
    task = await session.scalar(
        select(AITask).where(
            AITask.id == task_id,
            AITask.organization_id == project.organization_id,
            AITask.project_id == project_id,
        )
    )
    if task is None:
        raise HTTPException(status_code=404, detail="AI task not found")
    return task


@router.get("/projects/{project_id}/tasks")
async def list_project_tasks(
    project_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: Literal[
        "queued", "running", "succeeded", "partial", "failed", "cancel_requested", "cancelled"
    ]
    | None = Query(default=None),
) -> dict[str, object]:
    from sqlalchemy import func

    from app.projects.models import Project

    project = await session.scalar(
        select(Project).where(Project.id == project_id, Project.deleted_at.is_(None))
    )
    if project is None or not await IdentityRepository(session).has_permission(
        principal.user.id, project.organization_id, "ai_task.read"
    ):
        raise HTTPException(status_code=404, detail="Project not found")
    filters = [
        AITask.organization_id == project.organization_id,
        AITask.project_id == project_id,
    ]
    if status is not None:
        filters.append(AITask.status == status)
    total = int(await session.scalar(select(func.count(AITask.id)).where(*filters)) or 0)
    result = await session.execute(
        select(AITask)
        .where(*filters)
        .order_by(AITask.created_at.desc(), AITask.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    meta = _meta(request)
    meta.update({"page": page, "page_size": page_size, "total": total})
    items = [await _task(item, session) for item in result.scalars()]
    return {"data": items, "meta": meta}


@router.get("/projects/{project_id}/tasks/{task_id}")
async def get_project_task(
    project_id: Annotated[UUID, Path()],
    task_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    task = await _authorized_project_task(project_id, task_id, principal, session, "ai_task.read")
    return {"data": await _task(task, session), "meta": _meta(request)}


@router.get("/projects/{project_id}/tasks/{task_id}/attempts")
async def list_project_task_attempts(
    project_id: Annotated[UUID, Path()],
    task_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    """Return the public execution history without exposing worker lease internals."""
    task = await _authorized_project_task(project_id, task_id, principal, session, "ai_task.read")
    result = await session.execute(
        select(AITaskAttempt)
        .where(AITaskAttempt.task_id == task.id)
        .order_by(AITaskAttempt.attempt_no)
    )
    attempts = [
        {
            "id": item.id,
            "task_id": item.task_id,
            "attempt_no": item.attempt_no,
            "status": item.status,
            "started_at": item.started_at,
            "finished_at": item.finished_at,
            "error_code": item.error_code,
            "error_message": item.error_message,
        }
        for item in result.scalars()
    ]
    return {"data": attempts, "meta": _meta(request)}


@router.get("/projects/{project_id}/tasks/{task_id}/events")
async def list_project_task_events(
    project_id: Annotated[UUID, Path()],
    task_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
    after_sequence: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, object]:
    task = await _authorized_project_task(project_id, task_id, principal, session, "ai_task.read")
    result = await session.execute(
        select(AITaskEvent)
        .where(
            AITaskEvent.task_id == task.id,
            AITaskEvent.sequence_no > after_sequence,
        )
        .order_by(AITaskEvent.sequence_no)
        .limit(limit)
    )
    return {"data": [_event(item) for item in result.scalars()], "meta": _meta(request)}


@router.get("/projects/{project_id}/tasks/{task_id}/events/stream")
async def stream_project_task_events(
    project_id: Annotated[UUID, Path()],
    task_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
    after_sequence: int = Query(default=0, ge=0),
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    await _authorized_project_task(project_id, task_id, principal, session, "ai_task.read")
    await session.rollback()
    cursor = after_sequence
    if last_event_id is not None:
        try:
            cursor = max(cursor, int(last_event_id))
        except ValueError:
            raise HTTPException(
                status_code=400, detail="Last-Event-ID must be an integer"
            ) from None
    session_factory = request.app.state.session_factory

    async def event_stream():
        nonlocal cursor
        heartbeat_ticks = 0
        while not await request.is_disconnected():
            async with session_factory() as stream_session:
                rows = await stream_session.execute(
                    select(AITaskEvent)
                    .where(
                        AITaskEvent.task_id == task_id,
                        AITaskEvent.sequence_no > cursor,
                    )
                    .order_by(AITaskEvent.sequence_no)
                    .limit(100)
                )
                events = [
                    (item.sequence_no, item.event_type, _event(item)) for item in rows.scalars()
                ]
                current_status = await stream_session.scalar(
                    select(AITask.status).where(AITask.id == task_id)
                )
                await stream_session.rollback()

            for sequence_no, event_type, event_payload in events:
                cursor = sequence_no
                payload = json.dumps(event_payload, ensure_ascii=False, default=str)
                yield (f"id: {cursor}\nevent: {event_type}\ndata: {payload}\n\n")

            if current_status in {"succeeded", "partial", "failed", "cancelled"}:
                if not events:
                    break
            if not events:
                heartbeat_ticks += 1
                if heartbeat_ticks >= 15:
                    yield ": keep-alive\n\n"
                    heartbeat_ticks = 0
                await asyncio.sleep(1)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.post("/projects/{project_id}/tasks/{task_id}/cancel")
async def cancel_project_task(
    project_id: Annotated[UUID, Path()],
    task_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    await _authorized_project_task(project_id, task_id, principal, session, "ai_task.cancel")
    task = await AITaskService(session).request_cancel(task_id)
    return {"data": await _task(task, session), "meta": _meta(request)}
