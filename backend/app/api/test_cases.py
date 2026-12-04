from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.identity import AuthenticatedPrincipal, get_current_principal
from app.core.config import Settings, get_settings
from app.identity.service import IdentityRepository
from app.ai_platform.secrets import SecretStoreError, create_secret_store
from app.infrastructure.db.session import get_session
from app.projects.models import Project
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

    generation_profile: str = Field(
        default="default", min_length=1, max_length=60, pattern=r"^\\S(?:.*\\S)?$"
    )
    options: TestCaseGenerationOptions = Field(default_factory=TestCaseGenerationOptions)
    selection: TestCaseGenerationSelection = Field(default_factory=TestCaseGenerationSelection)


async def _project_organization(
    *,
    project_id: UUID,
    principal: AuthenticatedPrincipal,
    session: AsyncSession,
) -> UUID:
    organization_id = await session.scalar(
        select(Project.organization_id).where(
            Project.id == project_id,
            Project.deleted_at.is_(None),
        )
    )
    if organization_id is None or not await IdentityRepository(session).has_permission(
        principal.user.id, organization_id, "test_case.generate"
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
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=16, max_length=160)
    ],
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
