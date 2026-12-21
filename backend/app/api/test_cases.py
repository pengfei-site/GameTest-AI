from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.secrets import SecretStoreError, create_secret_store
from app.api.identity import AuthenticatedPrincipal, get_current_principal
from app.core.config import Settings, get_settings
from app.identity.service import IdentityRepository
from app.infrastructure.db.session import get_session
from app.projects.models import Project
from app.requirements.models import RequirementAnalysisModule
from app.test_cases.assets import TestCaseAssetService
from app.test_cases.export import XLSX_CONTENT_TYPE, TestCaseBatchExportService
from app.test_cases.models import (
    TestCase,
    TestCaseGenerationBatch,
    TestCaseGenerationItem,
    TestCaseVersion,
    TestPointSnapshot,
)
from app.test_cases.repository import TestCaseGenerationRepository
from app.test_cases.service import TestCaseGenerationService

router = APIRouter(tags=["TestCases"])


class TestCaseGenerationOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    include_test_data: bool = True
    include_preconditions: bool = True


class TestCaseGenerationSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["all_eligible"] = "all_eligible"


class TestCaseGenerationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generation_profile: str = Field(default="default", min_length=1, max_length=60)
    options: TestCaseGenerationOptions = Field(default_factory=TestCaseGenerationOptions)
    selection: TestCaseGenerationSelection = Field(default_factory=TestCaseGenerationSelection)


async def _project_organization(
    *,
    project_id: UUID,
    principal: AuthenticatedPrincipal,
    session: AsyncSession,
    permission: str = "test_case.generate",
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


@router.post(
    "/projects/{project_id}/test-point-generation-batches/{batch_id}/test-case-generation-batches",
    status_code=202,
)
async def create_test_case_generation_batch(
    project_id: UUID,
    batch_id: UUID,
    payload: TestCaseGenerationCreate,
    request: Request,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=16, max_length=160)],
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    organization_id = await _project_organization(
        project_id=project_id,
        principal=principal,
        session=session,
    )
    try:
        secret_store = create_secret_store(settings)
    except SecretStoreError:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "G7_SECRET_STORE_UNAVAILABLE",
                "message": "Provider credentials cannot be validated",
            },
        ) from None

    service = TestCaseGenerationService(
        TestCaseGenerationRepository(session),
        secret_store=secret_store,
    )
    try:
        batch, task = await service.create_batch(
            organization_id=organization_id,
            project_id=project_id,
            source_test_point_batch_id=batch_id,
            actor_user_id=principal.user.id,
            idempotency_key=idempotency_key,
            generation_profile=payload.generation_profile,
            options=payload.options.model_dump(mode="json"),
        )
        # Authentication and project-scope reads may have autobegun this Session.
        # This endpoint owns the complete create transaction and commits only here.
        await session.commit()
    except BaseException:
        await session.rollback()
        raise

    return {
        "data": {
            "task_id": task.id,
            "resource_type": "test_case_generation_batch",
            "resource_id": batch.id,
            "status": "queued",
            "status_url": f"/api/v1/ai-tasks/{task.id}",
            "events_url": f"/api/v1/ai-tasks/{task.id}/events",
        },
        "meta": {"request_id": getattr(request.state, "request_id", None)},
    }


class TestCaseStepPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_no: int = Field(ge=1)
    action: str = Field(min_length=1, max_length=2000)
    expected_result: str = Field(min_length=1, max_length=2000)


class TestCaseContentPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    objective: str = Field(min_length=1, max_length=2000)
    preconditions: list[str] = Field(default_factory=list)
    steps: list[TestCaseStepPayload] = Field(min_length=1)
    postconditions: list[str] = Field(default_factory=list)
    priority: Literal["P0", "P1", "P2", "P3"]
    test_data: dict[str, object] = Field(default_factory=dict)


class TestCaseVersionedContentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version_no: int = Field(ge=1)
    content: TestCaseContentPayload
    change_summary: str | None = Field(default=None, max_length=2000)


def _meta(request: Request) -> dict[str, object]:
    return {"request_id": getattr(request.state, "request_id", None)}


def _generation_batch(
    item: TestCaseGenerationBatch, *, can_export: bool | None = None
) -> dict[str, object]:
    payload: dict[str, object] = {
        "id": item.id,
        "organization_id": item.organization_id,
        "project_id": item.project_id,
        "document_id": item.document_id,
        "document_version_id": item.document_version_id,
        "analysis_id": item.analysis_id,
        "source_test_point_batch_id": item.source_test_point_batch_id,
        "ai_task_id": item.ai_task_id,
        "batch_no": item.batch_no,
        "status": item.status,
        "prompt_version_id": item.prompt_version_id,
        "model_config_id": item.model_config_id,
        "requested_by": item.requested_by,
        "started_at": item.started_at,
        "finished_at": item.finished_at,
        "result_summary": item.result_summary,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }
    if can_export is not None:
        payload["can_export"] = can_export
    return payload


async def _module_metadata_for_snapshot(
    session: AsyncSession, snapshot: TestPointSnapshot
) -> dict[str, object]:
    module = await session.scalar(
        select(RequirementAnalysisModule).where(
            RequirementAnalysisModule.id == snapshot.module_id,
            RequirementAnalysisModule.analysis_id == snapshot.analysis_id,
            RequirementAnalysisModule.organization_id == snapshot.organization_id,
            RequirementAnalysisModule.project_id == snapshot.project_id,
        )
    )
    if module is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "TEST_CASE_MODULE_METADATA_UNAVAILABLE",
                "message": "The source Snapshot module is unavailable in its analysis scope",
            },
        )
    return {
        "analysis_id": snapshot.analysis_id,
        "module_id": snapshot.module_id,
        "module_key": module.module_key,
        "module_name": module.module_name,
        "is_other": module.is_other,
    }


async def _case_module_metadata(item: TestCase, session: AsyncSession) -> dict[str, object]:
    snapshot = await session.scalar(
        select(TestPointSnapshot).where(
            TestPointSnapshot.id == item.test_point_snapshot_id,
            TestPointSnapshot.test_case_generation_batch_id == item.test_case_generation_batch_id,
            TestPointSnapshot.organization_id == item.organization_id,
            TestPointSnapshot.project_id == item.project_id,
        )
    )
    if snapshot is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "TEST_CASE_SOURCE_SNAPSHOT_UNAVAILABLE",
                "message": "The TestCase source Snapshot is unavailable in its project scope",
            },
        )
    return await _module_metadata_for_snapshot(session, snapshot)


async def _generation_item(
    item: TestCaseGenerationItem, session: AsyncSession
) -> dict[str, object]:
    snapshot = await session.scalar(
        select(TestPointSnapshot).where(
            TestPointSnapshot.id == item.test_point_snapshot_id,
            TestPointSnapshot.test_case_generation_batch_id == item.test_case_generation_batch_id,
            TestPointSnapshot.organization_id == item.organization_id,
            TestPointSnapshot.project_id == item.project_id,
        )
    )
    if snapshot is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "TEST_CASE_SOURCE_SNAPSHOT_UNAVAILABLE",
                "message": (
                    "The generation Item source Snapshot is unavailable in its project scope"
                ),
            },
        )
    module_metadata = await _module_metadata_for_snapshot(session, snapshot)
    return {
        "id": item.id,
        "organization_id": item.organization_id,
        "project_id": item.project_id,
        "test_case_generation_batch_id": item.test_case_generation_batch_id,
        "test_point_snapshot_id": item.test_point_snapshot_id,
        "source_snapshot": {
            "id": snapshot.id,
            "organization_id": snapshot.organization_id,
            "project_id": snapshot.project_id,
            "test_case_generation_batch_id": snapshot.test_case_generation_batch_id,
            "source_test_point_batch_id": snapshot.source_test_point_batch_id,
            "source_test_point_id": snapshot.source_test_point_id,
            "source_test_point_version_id": snapshot.source_test_point_version_id,
            "point_key": snapshot.point_key,
            "content_snapshot": snapshot.content_snapshot,
            "content_sha256": snapshot.content_sha256,
            "created_at": snapshot.created_at,
            **module_metadata,
        },
        "status": item.status,
        "generated_count": item.generated_count,
        "validation_summary": item.validation_summary,
        "error_code": item.error_code,
        "error_message": item.error_message,
        "started_at": item.started_at,
        "finished_at": item.finished_at,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


async def _test_case(item: TestCase, session: AsyncSession) -> dict[str, object]:
    module_metadata = await _case_module_metadata(item, session)
    return {
        "id": item.id,
        "organization_id": item.organization_id,
        "project_id": item.project_id,
        "test_case_generation_batch_id": item.test_case_generation_batch_id,
        "generation_item_id": item.generation_item_id,
        "test_point_snapshot_id": item.test_point_snapshot_id,
        "case_key": item.case_key,
        "current_version_id": item.current_version_id,
        "current_version_no": item.current_version_no,
        "current_content": item.current_content,
        "status": item.status,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
        "deleted_at": item.deleted_at,
        **module_metadata,
    }


def _test_case_version(
    item: TestCaseVersion, module_metadata: dict[str, object]
) -> dict[str, object]:
    return {
        "id": item.id,
        "organization_id": item.organization_id,
        "project_id": item.project_id,
        "test_case_id": item.test_case_id,
        "version_no": item.version_no,
        "content": item.content,
        "content_sha256": item.content_sha256,
        "change_source": item.change_source,
        "change_summary": item.change_summary,
        "created_by": item.created_by,
        "created_at": item.created_at,
        **module_metadata,
    }


@router.get("/projects/{project_id}/test-case-generation-batches")
async def list_test_case_generation_batches(
    project_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, object]:
    organization_id = await _project_organization(
        project_id=project_id, principal=principal, session=session, permission="test_case.read"
    )
    items = await TestCaseAssetService(session).list_batches(
        organization_id, project_id, page=page, page_size=page_size
    )
    return {"data": [_generation_batch(item) for item in items], "meta": _meta(request)}


@router.get("/projects/{project_id}/test-case-generation-batches/{batch_id}")
async def get_test_case_generation_batch(
    project_id: UUID,
    batch_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_organization(
        project_id=project_id, principal=principal, session=session, permission="test_case.read"
    )
    item = await TestCaseAssetService(session).get_batch(organization_id, project_id, batch_id)
    can_export = await IdentityRepository(session).has_permission(
        principal.user.id, organization_id, "test_case.export"
    )
    return {
        "data": _generation_batch(item, can_export=can_export),
        "meta": _meta(request),
    }


@router.get("/projects/{project_id}/test-case-generation-batches/{batch_id}/items")
async def list_test_case_generation_items(
    project_id: UUID,
    batch_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, object]:
    organization_id = await _project_organization(
        project_id=project_id, principal=principal, session=session, permission="test_case.read"
    )
    items = await TestCaseAssetService(session).list_items(
        organization_id, project_id, batch_id, page=page, page_size=page_size
    )
    return {
        "data": [await _generation_item(item, session) for item in items],
        "meta": _meta(request),
    }


@router.get("/projects/{project_id}/test-case-generation-batches/{batch_id}/items/{item_id}")
async def get_test_case_generation_item(
    project_id: UUID,
    batch_id: UUID,
    item_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_organization(
        project_id=project_id, principal=principal, session=session, permission="test_case.read"
    )
    item = await TestCaseAssetService(session).get_item(
        organization_id, project_id, batch_id, item_id
    )
    return {"data": await _generation_item(item, session), "meta": _meta(request)}


@router.get("/projects/{project_id}/test-case-generation-batches/{batch_id}/test-cases")
async def list_generated_test_cases(
    project_id: UUID,
    batch_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, object]:
    organization_id = await _project_organization(
        project_id=project_id, principal=principal, session=session, permission="test_case.read"
    )
    items = await TestCaseAssetService(session).list_cases(
        organization_id, project_id, batch_id, page=page, page_size=page_size
    )
    return {"data": [await _test_case(item, session) for item in items], "meta": _meta(request)}


@router.get("/projects/{project_id}/test-case-generation-batches/{batch_id}/test-cases/export")
async def export_generated_test_cases(
    project_id: UUID,
    batch_id: UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    organization_id = await _project_organization(
        project_id=project_id,
        principal=principal,
        session=session,
        permission="test_case.export",
    )
    content = await TestCaseBatchExportService(session).export_batch(
        organization_id,
        project_id,
        batch_id,
        max_cases=settings.test_case_export_max_cases,
        max_file_bytes=settings.test_case_export_max_file_bytes,
    )
    return Response(
        content=content,
        media_type=XLSX_CONTENT_TYPE,
        headers={
            "Content-Disposition": f'attachment; filename="test-cases-{batch_id}.xlsx"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/projects/{project_id}/test-cases/{test_case_id}")
async def get_test_case(
    project_id: UUID,
    test_case_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_organization(
        project_id=project_id, principal=principal, session=session, permission="test_case.read"
    )
    item = await TestCaseAssetService(session).get_case(organization_id, project_id, test_case_id)
    return {"data": await _test_case(item, session), "meta": _meta(request)}


@router.get("/projects/{project_id}/test-cases/{test_case_id}/versions")
async def list_test_case_versions(
    project_id: UUID,
    test_case_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, object]:
    organization_id = await _project_organization(
        project_id=project_id, principal=principal, session=session, permission="test_case.read"
    )
    service = TestCaseAssetService(session)
    case = await service.get_case(organization_id, project_id, test_case_id)
    module_metadata = await _case_module_metadata(case, session)
    items = await service.list_versions(
        organization_id, project_id, test_case_id, page=page, page_size=page_size
    )
    return {
        "data": [_test_case_version(item, module_metadata) for item in items],
        "meta": _meta(request),
    }


@router.patch("/projects/{project_id}/test-cases/{test_case_id}")
async def update_test_case(
    project_id: UUID,
    test_case_id: UUID,
    payload: TestCaseVersionedContentUpdate,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_organization(
        project_id=project_id, principal=principal, session=session, permission="test_case.update"
    )
    try:
        item = await TestCaseAssetService(session).update_case(
            organization_id=organization_id,
            project_id=project_id,
            case_id=test_case_id,
            actor_user_id=principal.user.id,
            expected_version_no=payload.expected_version_no,
            content=payload.content.model_dump(mode="json"),
            change_summary=payload.change_summary,
        )
    except BaseException:
        await session.rollback()
        raise
    return {"data": await _test_case(item, session), "meta": _meta(request)}
