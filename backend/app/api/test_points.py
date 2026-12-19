from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.identity import AuthenticatedPrincipal, get_current_principal
from app.identity.service import IdentityRepository
from app.infrastructure.db.session import get_session
from app.projects.models import Project
from app.requirements.models import (
    QuestionResolutionEvent,
    RequirementAnalysis,
    RequirementAnalysisModule,
    RequirementQuestion,
)
from app.test_points.assets import TestPointAssetService
from app.test_points.models import TestPoint, TestPointGenerationBatch, TestPointVersion
from app.test_points.service import TestPointGenerationService

router = APIRouter(tags=["TestPoints"])


class VersionedContentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version_no: int = Field(ge=1)
    content: dict[str, object]
    change_summary: str | None = Field(default=None, max_length=500)


class TestPointGenerationOptionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    include_boundary_cases: bool = True
    include_negative_cases: bool = True


class TestPointGenerationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generation_profile: str = Field(default="default", max_length=60)
    expected_clarification_revision: int = Field(ge=0)
    options: TestPointGenerationOptionsRequest | None = None


async def _project_scope(
    project_id: UUID,
    principal: AuthenticatedPrincipal,
    session: AsyncSession,
    permission: str,
) -> UUID:
    organization_id = await session.scalar(
        select(Project.organization_id).where(
            Project.id == project_id,
            Project.deleted_at.is_(None),
        )
    )
    if organization_id is None or not await IdentityRepository(session).has_permission(
        principal.user.id, organization_id, permission
    ):
        raise HTTPException(status_code=404, detail="Project not found")
    return organization_id


def _meta(request: Request) -> dict[str, object]:
    return {"request_id": getattr(request.state, "request_id", None)}


def _batch(item: TestPointGenerationBatch) -> dict[str, object]:
    return {
        "id": item.id,
        "organization_id": item.organization_id,
        "project_id": item.project_id,
        "document_id": item.document_id,
        "document_version_id": item.document_version_id,
        "analysis_id": item.analysis_id,
        "ai_task_id": item.ai_task_id,
        "batch_no": item.batch_no,
        "status": item.status,
        "clarification_revision": item.clarification_revision,
        "context_schema_version": item.context_schema_version,
        "context_sha256": item.context_sha256,
        "prompt_version_id": item.prompt_version_id,
        "model_config_id": item.model_config_id,
        "requested_by": item.requested_by,
        "started_at": item.started_at,
        "finished_at": item.finished_at,
        "result_summary": item.result_summary,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def _point(item: TestPoint, module: RequirementAnalysisModule) -> dict[str, object]:
    return {
        "analysis_id": item.analysis_id,
        "module_id": item.module_id,
        "module_key": module.module_key,
        "module_name": module.module_name,
        "is_other": module.is_other,
        "id": item.id,
        "generation_batch_id": item.generation_batch_id,
        "point_key": item.point_key,
        "current_version_no": item.current_version_no,
        "content": item.current_content,
        "status": item.status,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


async def _point_module(
    session: AsyncSession, item: TestPoint
) -> RequirementAnalysisModule:
    module = await session.scalar(
        select(RequirementAnalysisModule).where(
            RequirementAnalysisModule.id == item.module_id,
            RequirementAnalysisModule.analysis_id == item.analysis_id,
            RequirementAnalysisModule.organization_id == item.organization_id,
            RequirementAnalysisModule.project_id == item.project_id,
        )
    )
    if module is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "TEST_POINT_MODULE_UNAVAILABLE",
                "message": "The authoritative TestPoint module record is unavailable",
            },
        )
    return module


def _version(item: TestPointVersion) -> dict[str, object]:
    return {
        "id": item.id,
        "test_point_id": item.test_point_id,
        "version_no": item.version_no,
        "content": item.content,
        "content_sha256": item.content_sha256,
        "change_source": item.change_source,
        "change_summary": item.change_summary,
        "created_by": item.created_by,
        "created_at": item.created_at,
    }


@router.get("/projects/{project_id}/analyses/{analysis_id}/generation-readiness")
async def get_generation_readiness(
    project_id: UUID,
    analysis_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "test_point.read")
    analysis = await session.scalar(
        select(RequirementAnalysis).where(
            RequirementAnalysis.id == analysis_id,
            RequirementAnalysis.organization_id == organization_id,
            RequirementAnalysis.project_id == project_id,
        )
    )
    if analysis is None:
        raise HTTPException(status_code=404, detail="Requirement analysis not found")

    blockers: list[dict[str, object]] = []
    if analysis.status != "succeeded":
        blockers.append(
            {
                "code": "ANALYSIS_NOT_READY",
                "message": "Only a succeeded requirement analysis can generate TestPoints",
            }
        )

    question_result = await session.scalars(
        select(RequirementQuestion)
        .where(
            RequirementQuestion.analysis_id == analysis_id,
            RequirementQuestion.organization_id == organization_id,
            RequirementQuestion.project_id == project_id,
        )
        .order_by(RequirementQuestion.question_no)
    )
    questions = list(question_result)
    event_result = await session.scalars(
        select(QuestionResolutionEvent)
        .where(
            QuestionResolutionEvent.analysis_id == analysis_id,
            QuestionResolutionEvent.organization_id == organization_id,
            QuestionResolutionEvent.project_id == project_id,
        )
        .order_by(QuestionResolutionEvent.revision_no)
    )
    latest_events: dict[UUID, QuestionResolutionEvent] = {}
    for event in event_result:
        latest_events[event.question_id] = event
    unresolved_ids = [
        question.id
        for question in questions
        if latest_events.get(question.id) is None
        or latest_events[question.id].action not in {"resolved", "revised"}
        or not latest_events[question.id].resolution_text
    ]
    if unresolved_ids:
        blockers.append(
            {
                "code": "UNRESOLVED_QUESTIONS",
                "message": (
                    "All clarification questions must be resolved before TestPoint generation"
                ),
                "question_ids": [str(question_id) for question_id in unresolved_ids],
            }
        )

    return {
        "data": {
            "analysis_id": analysis.id,
            "can_generate_test_points": not blockers,
            "blockers": blockers,
            "clarification_revision": analysis.clarification_revision,
        },
        "meta": _meta(request),
    }


@router.post(
    "/projects/{project_id}/analyses/{analysis_id}/test-point-generation-batches",
    status_code=202,
)
async def create_test_point_generation_batch(
    project_id: UUID,
    analysis_id: UUID,
    payload: TestPointGenerationCreateRequest,
    request: Request,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "test_point.generate")
    options = payload.options.model_dump() if payload.options is not None else {}
    batch, task = await TestPointGenerationService(session).create_batch(
        organization_id=organization_id,
        project_id=project_id,
        analysis_id=analysis_id,
        actor_user_id=principal.user.id,
        idempotency_key=idempotency_key,
        expected_clarification_revision=payload.expected_clarification_revision,
        generation_profile=payload.generation_profile,
        options=options,
    )
    return {
        "data": {
            "task_id": task.id,
            "resource_type": "test_point_generation_batch",
            "resource_id": batch.id,
            "status": "queued",
            "status_url": f"/api/v1/ai-tasks/{task.id}",
            "events_url": f"/api/v1/ai-tasks/{task.id}/events",
        },
        "meta": _meta(request),
    }


@router.get("/projects/{project_id}/test-point-generation-batches")
async def list_test_point_generation_batches(
    project_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "test_point.read")
    items = await TestPointAssetService(session).list_batches(organization_id, project_id)
    return {"data": [_batch(item) for item in items], "meta": _meta(request)}


@router.get("/projects/{project_id}/test-point-generation-batches/{batch_id}")
async def get_test_point_generation_batch(
    project_id: UUID,
    batch_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "test_point.read")
    item = await TestPointAssetService(session).get_batch(organization_id, project_id, batch_id)
    return {"data": _batch(item), "meta": _meta(request)}


@router.get("/projects/{project_id}/test-point-generation-batches/{batch_id}/source-context")
async def get_test_point_generation_batch_source_context(
    project_id: UUID,
    batch_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "test_point.read")
    batch = await TestPointAssetService(session).get_batch(organization_id, project_id, batch_id)
    snapshot = batch.context_snapshot
    if not isinstance(snapshot, dict):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "TEST_POINT_SOURCE_CONTEXT_UNAVAILABLE",
                "message": "The frozen generation context is unavailable",
            },
        )
    analysis_result = snapshot.get("analysis_result")
    analysis_result = analysis_result if isinstance(analysis_result, dict) else {}
    modules = analysis_result.get("modules")
    if not isinstance(modules, list):
        modules = []
    analysis_business_rules = analysis_result.get("business_rules")
    business_rules = (
        analysis_business_rules
        if isinstance(analysis_business_rules, list)
        else snapshot.get("business_rules", [])
    )
    return {
        "data": {
            "batch_id": batch.id,
            "analysis_id": batch.analysis_id,
            "document_id": batch.document_id,
            "document_version_id": batch.document_version_id,
            "clarification_revision": batch.clarification_revision,
            "context_schema_version": batch.context_schema_version,
            "context_sha256": batch.context_sha256,
            "document_version_sha256": snapshot.get("document_version_sha256"),
            "modules": modules,
            "business_rules": business_rules,
            "resolved_questions": snapshot.get("resolved_questions", []),
        },
        "meta": _meta(request),
    }


@router.get("/projects/{project_id}/test-point-generation-batches/{batch_id}/test-points")
async def list_test_points(
    project_id: UUID,
    batch_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "test_point.read")
    items = await TestPointAssetService(session).list_points(organization_id, project_id, batch_id)
    data = []
    for item in items:
        module = await _point_module(session, item)
        data.append(_point(item, module))
    return {"data": data, "meta": _meta(request)}


@router.get("/projects/{project_id}/test-points/{test_point_id}")
async def get_test_point(
    project_id: UUID,
    test_point_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "test_point.read")
    item = await TestPointAssetService(session).get_point(
        organization_id, project_id, test_point_id
    )
    module = await _point_module(session, item)
    return {"data": _point(item, module), "meta": _meta(request)}


@router.get("/projects/{project_id}/test-points/{test_point_id}/versions")
async def list_test_point_versions(
    project_id: UUID,
    test_point_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "test_point.read")
    items = await TestPointAssetService(session).list_versions(
        organization_id, project_id, test_point_id
    )
    point = await TestPointAssetService(session).get_point(
        organization_id, project_id, test_point_id
    )
    module = await _point_module(session, point)
    data = [
        {
            **_version(item),
            "analysis_id": point.analysis_id,
            "module_id": point.module_id,
            "module_key": module.module_key,
            "module_name": module.module_name,
            "is_other": module.is_other,
        }
        for item in items
    ]
    return {"data": data, "meta": _meta(request)}


@router.patch("/projects/{project_id}/test-points/{test_point_id}")
async def update_test_point(
    project_id: UUID,
    test_point_id: UUID,
    payload: VersionedContentUpdateRequest,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "test_point.update")
    item = await TestPointAssetService(session).update_point(
        organization_id=organization_id,
        project_id=project_id,
        test_point_id=test_point_id,
        actor_user_id=principal.user.id,
        expected_version_no=payload.expected_version_no,
        content=payload.content,
        change_summary=payload.change_summary,
    )
    module = await _point_module(session, item)
    return {"data": _point(item, module), "meta": _meta(request)}
