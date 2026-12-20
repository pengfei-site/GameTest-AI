from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.identity import AuthenticatedPrincipal, get_current_principal, require_org_permission
from app.identity.service import IdentityRepository
from app.infrastructure.db.session import get_session
from app.projects.service import ProjectService
from app.workbench.schemas import WorkbenchSummaryEnvelope
from app.workbench.service import ProjectWorkbenchService

router = APIRouter(tags=["Projects"])


class ProjectCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=160)
    key: str = Field(pattern=r"^[A-Za-z0-9_-]{2,32}$")
    description: str | None = None


class ProjectUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None
    status: str | None = Field(default=None, pattern=r"^(active|archived)$")


def _project(project) -> dict[str, object]:
    return {
        "id": project.id,
        "organization_id": project.organization_id,
        "name": project.name,
        "key": project.key,
        "description": project.description,
        "status": project.status,
        "created_by": project.created_by,
        "created_at": project.created_at,
        "updated_at": project.updated_at,
        "deleted_at": project.deleted_at,
        "deleted_previous_status": project.deleted_previous_status,
    }


def _meta(request: Request) -> dict[str, object]:
    return {"request_id": getattr(request.state, "request_id", None)}


async def _require_project_permission(
    project_id: UUID,
    permission: str,
    principal: AuthenticatedPrincipal,
    session: AsyncSession,
) -> UUID:
    from sqlalchemy import select

    from app.projects.models import Project

    result = await session.execute(
        select(Project.organization_id).where(
            Project.id == project_id, Project.deleted_at.is_(None)
        )
    )
    organization_id = result.scalar_one_or_none()
    if organization_id is None or not await IdentityRepository(session).has_permission(
        principal.user.id, organization_id, permission
    ):
        raise HTTPException(status_code=404, detail="Project not found")
    return organization_id


@router.get("/organizations/{org_id}/projects")
async def list_projects(
    org_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_org_permission("project.read"))],
    session: Annotated[AsyncSession, Depends(get_session)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, object]:
    projects = await ProjectService(session).list(org_id)
    start = (page - 1) * page_size
    meta = _meta(request)
    meta.update({"page": page, "page_size": page_size, "total": len(projects)})
    return {"data": [_project(item) for item in projects[start : start + page_size]], "meta": meta}


@router.get("/organizations/{org_id}/projects/deleted")
async def list_deleted_projects(
    org_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_org_permission("project.read"))],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    projects = await ProjectService(session).list_deleted(org_id)
    return {"data": [_project(item) for item in projects], "meta": _meta(request)}


@router.post("/organizations/{org_id}/projects", status_code=201)
async def create_project(
    org_id: Annotated[UUID, Path()],
    payload: ProjectCreateRequest,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(require_org_permission("project.create"))],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    project = await ProjectService(session).create(
        org_id,
        principal.user.id,
        name=payload.name,
        key=payload.key,
        description=payload.description,
    )
    return {"data": _project(project), "meta": _meta(request)}


@router.get("/projects/{project_id}")
async def get_project(
    project_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _require_project_permission(
        project_id, "project.read", principal, session
    )
    project = await ProjectService(session).get(organization_id, project_id)
    return {"data": _project(project), "meta": _meta(request)}


@router.patch("/projects/{project_id}")
async def update_project(
    project_id: UUID,
    payload: ProjectUpdateRequest,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _require_project_permission(
        project_id, "project.update", principal, session
    )
    project = await ProjectService(session).update(
        organization_id,
        project_id,
        name=payload.name,
        description=payload.description,
        status=payload.status,
    )
    return {"data": _project(project), "meta": _meta(request)}


@router.post("/projects/{project_id}/restore")
async def restore_project(
    project_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    from sqlalchemy import select

    from app.projects.models import Project

    result = await session.execute(
        select(Project.organization_id).where(
            Project.id == project_id, Project.deleted_at.is_not(None)
        )
    )
    organization_id = result.scalar_one_or_none()
    if organization_id is None or not await IdentityRepository(session).has_permission(
        principal.user.id, organization_id, "project.update"
    ):
        raise HTTPException(status_code=404, detail="Project not found")
    project = await ProjectService(session).restore(organization_id, project_id)
    return {"data": _project(project), "meta": _meta(request)}


@router.delete("/projects/{project_id}", status_code=204)
async def delete_project(
    project_id: UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> None:
    organization_id = await _require_project_permission(
        project_id, "project.delete", principal, session
    )
    await ProjectService(session).soft_delete(organization_id, project_id)


@router.get(
    "/projects/{project_id}/workbench/summary",
    response_model=WorkbenchSummaryEnvelope,
    response_model_exclude_unset=True,
)
async def get_project_workbench_summary(
    project_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _require_project_permission(
        project_id, "project.read", principal, session
    )
    identity = IdentityRepository(session)
    permissions = {
        "requirements": await identity.has_permission(
            principal.user.id, organization_id, "requirement.read"
        ),
        "test_points": await identity.has_permission(
            principal.user.id, organization_id, "test_point.read"
        ),
        "test_cases": await identity.has_permission(
            principal.user.id, organization_id, "test_case.read"
        ),
        "ai_tasks": await identity.has_permission(
            principal.user.id, organization_id, "ai_task.read"
        ),
    }
    data = await ProjectWorkbenchService(session).summary(
        project_id=project_id,
        organization_id=organization_id,
        permissions=permissions,
    )
    return {"data": data, "meta": _meta(request)}
