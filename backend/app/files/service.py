from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.files.models import StoredFile
from app.files.storage import StorageBackend
from app.identity.service import IdentityRepository
from app.projects.models import Project


class StoredFileRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_scoped(
        self, organization_id: UUID, file_id: UUID, project_id: UUID | None = None
    ) -> StoredFile | None:
        statement = select(StoredFile).where(
            StoredFile.organization_id == organization_id,
            StoredFile.id == file_id,
            StoredFile.status == "available",
        )
        if project_id is not None:
            statement = statement.where(StoredFile.project_id == project_id)
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()


class StoredFileService:
    def __init__(self, session: AsyncSession, storage: StorageBackend) -> None:
        self.session = session
        self.storage = storage

    async def get(
        self,
        organization_id: UUID,
        actor_user_id: UUID,
        file_id: UUID,
        project_id: UUID | None = None,
    ) -> StoredFile:
        if not await IdentityRepository(self.session).has_permission(
            actor_user_id, organization_id, "file.read"
        ):
            raise HTTPException(status_code=404, detail="File not found")
        record = await StoredFileRepository(self.session).get_scoped(
            organization_id, file_id, project_id
        )
        if record is None:
            raise HTTPException(status_code=404, detail="File not found")
        return record

    async def upload(
        self,
        organization_id: UUID,
        actor_user_id: UUID,
        *,
        filename: str,
        content_type: str,
        content: bytes,
        project_id: UUID | None = None,
        max_size_bytes: int = 25 * 1024 * 1024,
    ) -> StoredFile:
        if not await IdentityRepository(self.session).has_permission(
            actor_user_id, organization_id, "file.upload"
        ):
            raise HTTPException(status_code=404, detail="Organization not found")
        safe_name = Path(filename.replace(chr(92), "/")).name.strip()
        if not safe_name or len(safe_name) > 255:
            raise HTTPException(status_code=422, detail="Invalid filename")
        if not content or len(content) > max_size_bytes:
            raise HTTPException(status_code=413, detail="File is empty or exceeds size limit")
        content_type = content_type.strip()
        if not content_type or len(content_type) > 160:
            raise HTTPException(status_code=422, detail="Invalid content type")
        if project_id is not None:
            result = await self.session.execute(
                select(Project.id).where(
                    Project.id == project_id,
                    Project.organization_id == organization_id,
                    Project.deleted_at.is_(None),
                    Project.status == "active",
                )
            )
            if result.scalar_one_or_none() is None:
                raise HTTPException(status_code=404, detail="Project not found")
        file_id = uuid4()
        stored = await self.storage.put(organization_id, file_id, content)
        record = StoredFile(
            id=file_id,
            organization_id=organization_id,
            project_id=project_id,
            storage_provider=stored.provider,
            bucket=stored.bucket,
            object_key=stored.object_key,
            original_filename=safe_name,
            content_type=content_type,
            size_bytes=stored.size_bytes,
            sha256=stored.sha256,
            status="available",
            created_by=actor_user_id,
        )
        self.session.add(record)
        try:
            await self.session.commit()
        except BaseException:
            await self.session.rollback()
            await self.storage.delete(stored.bucket, stored.object_key)
            raise
        await self.session.refresh(record)
        return record

    async def discard_upload(self, organization_id: UUID, file_id: UUID) -> None:
        """Compensate an object upload if its immutable document version cannot be created."""
        result = await self.session.execute(
            select(StoredFile).where(
                StoredFile.organization_id == organization_id,
                StoredFile.id == file_id,
                StoredFile.status == "available",
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            return
        record.status = "deleted"
        record.deleted_at = datetime.now(UTC)
        await self.session.commit()
        # A failed physical delete is safe: the row is no longer available and can be
        # retried by the existing retention cleanup path.
        try:
            await self.storage.delete(record.bucket, record.object_key)
        except OSError:
            return

    async def mark_deleted(
        self, organization_id: UUID, actor_user_id: UUID, file_id: UUID
    ) -> StoredFile:
        if not await IdentityRepository(self.session).has_permission(
            actor_user_id, organization_id, "file.delete"
        ):
            raise HTTPException(status_code=404, detail="File not found")
        result = await self.session.execute(
            select(StoredFile).where(
                StoredFile.organization_id == organization_id,
                StoredFile.id == file_id,
                StoredFile.status == "available",
            )
        )
        record = result.scalar_one_or_none()
        if record is None:
            raise HTTPException(status_code=404, detail="File not found")
        record.status = "deleted"
        record.deleted_at = datetime.now(UTC)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def purge_expired(self, retention_days: int = 7, batch_size: int = 100) -> int:
        """Physically remove objects and metadata after the configured soft-delete window."""
        if retention_days < 1:
            raise ValueError("retention_days must be at least 1")
        if batch_size < 1 or batch_size > 1000:
            raise ValueError("batch_size must be between 1 and 1000")
        cutoff = datetime.now(UTC) - timedelta(days=retention_days)
        result = await self.session.execute(
            select(StoredFile)
            .where(
                StoredFile.status == "deleted",
                StoredFile.deleted_at.is_not(None),
                StoredFile.deleted_at <= cutoff,
            )
            .order_by(StoredFile.deleted_at, StoredFile.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
        expired = list(result.scalars().all())
        if not expired:
            return 0
        try:
            for record in expired:
                await self.storage.delete(record.bucket, record.object_key)
                await self.session.delete(record)
            await self.session.commit()
        except BaseException:
            await self.session.rollback()
            raise
        return len(expired)
