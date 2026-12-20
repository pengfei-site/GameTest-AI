import builtins
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.projects.models import Project


class ProjectRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_page_for_organization(
        self, organization_id: UUID, *, page: int, page_size: int
    ) -> tuple[list[Project], int]:
        filters = (
            Project.organization_id == organization_id,
            Project.deleted_at.is_(None),
        )
        total_result = await self.session.execute(
            select(func.count()).select_from(Project).where(*filters)
        )
        total = total_result.scalar_one()

        offset = (page - 1) * page_size
        page_result = await self.session.execute(
            select(Project)
            .where(*filters)
            .order_by(Project.name.asc(), Project.id.asc())
            .limit(page_size)
            .offset(offset)
        )
        return list(page_result.scalars()), total

    async def list_for_organization(self, organization_id: UUID) -> list[Project]:
        result = await self.session.execute(
            select(Project)
            .where(
                Project.organization_id == organization_id,
                Project.deleted_at.is_(None),
            )
            .order_by(Project.name, Project.id)
        )
        return list(result.scalars())

    async def list_deleted_for_organization(self, organization_id: UUID) -> list[Project]:
        result = await self.session.execute(
            select(Project)
            .where(
                Project.organization_id == organization_id,
                Project.deleted_at.is_not(None),
            )
            .order_by(Project.deleted_at.desc(), Project.name, Project.id)
        )
        return list(result.scalars())

    async def get_scoped(
        self, organization_id: UUID, project_id: UUID, *, include_archived: bool = True
    ) -> Project | None:
        statement = select(Project).where(
            Project.organization_id == organization_id,
            Project.id == project_id,
            Project.deleted_at.is_(None),
        )
        if not include_archived:
            statement = statement.where(Project.status == "active")
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()


class ProjectService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = ProjectRepository(session)

    async def list_page(
        self, organization_id: UUID, *, page: int, page_size: int
    ) -> tuple[list[Project], int]:
        return await self.repository.list_page_for_organization(
            organization_id, page=page, page_size=page_size
        )

    async def list(self, organization_id: UUID) -> list[Project]:
        return await self.repository.list_for_organization(organization_id)

    async def list_deleted(self, organization_id: UUID) -> builtins.list[Project]:
        return await self.repository.list_deleted_for_organization(organization_id)

    async def get_deleted(self, organization_id: UUID, project_id: UUID) -> Project:
        result = await self.session.execute(
            select(Project)
            .where(
                Project.organization_id == organization_id,
                Project.id == project_id,
                Project.deleted_at.is_not(None),
            )
            .with_for_update()
        )
        project = result.scalar_one_or_none()
        if project is None:
            raise HTTPException(status_code=404, detail="Deleted project not found")
        return project

    async def get(self, organization_id: UUID, project_id: UUID) -> Project:
        project = await self.repository.get_scoped(organization_id, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        return project

    async def create(
        self,
        organization_id: UUID,
        actor_user_id: UUID,
        *,
        name: str,
        key: str,
        description: str | None,
    ) -> Project:
        project = Project(
            organization_id=organization_id,
            created_by=actor_user_id,
            name=name.strip(),
            key=key.upper(),
            description=description.strip() if description else None,
        )
        self.session.add(project)
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise HTTPException(
                status_code=409, detail="Project key already exists in organization"
            ) from exc
        await self.session.refresh(project)
        return project

    async def update(
        self,
        organization_id: UUID,
        project_id: UUID,
        *,
        name: str | None,
        description: str | None,
        status: str | None,
    ) -> Project:
        project = await self.get(organization_id, project_id)
        if name is not None:
            project.name = name.strip()
        if description is not None:
            project.description = description.strip() or None
        if status is not None:
            project.status = status
        await self.session.commit()
        await self.session.refresh(project)
        return project

    async def soft_delete(self, organization_id: UUID, project_id: UUID) -> None:
        result = await self.session.execute(
            select(Project)
            .where(
                Project.organization_id == organization_id,
                Project.id == project_id,
                Project.deleted_at.is_(None),
            )
            .with_for_update()
        )
        project = result.scalar_one_or_none()
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        project.deleted_previous_status = project.status
        project.deleted_at = datetime.now(UTC)
        project.status = "archived"
        await self.session.commit()

    async def restore(self, organization_id: UUID, project_id: UUID) -> Project:
        project = await self.get_deleted(organization_id, project_id)
        # Legacy rows were already soft-deleted before deleted_previous_status existed.
        # Their pre-delete status cannot be reconstructed; the migration marks them active.
        project.status = project.deleted_previous_status or "active"
        project.deleted_previous_status = None
        project.deleted_at = None
        await self.session.commit()
        await self.session.refresh(project)
        return project
