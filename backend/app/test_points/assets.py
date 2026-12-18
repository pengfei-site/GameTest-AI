from __future__ import annotations

import hashlib
import json
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.test_points.models import TestPoint, TestPointGenerationBatch, TestPointVersion
from app.test_points.validator import TestPointContentValidator


def _content_sha256(content: dict[str, object]) -> str:
    canonical = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class TestPointAssetService:
    """Read TestPoint assets and append immutable, server-validated user-edited versions."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_batches(
        self, organization_id: UUID, project_id: UUID
    ) -> list[TestPointGenerationBatch]:
        result = await self.session.scalars(
            select(TestPointGenerationBatch)
            .where(
                TestPointGenerationBatch.organization_id == organization_id,
                TestPointGenerationBatch.project_id == project_id,
            )
            .order_by(
                TestPointGenerationBatch.created_at.desc(),
                TestPointGenerationBatch.id.desc(),
            )
        )
        return list(result)

    async def get_batch(
        self, organization_id: UUID, project_id: UUID, batch_id: UUID
    ) -> TestPointGenerationBatch:
        item = await self.session.scalar(
            select(TestPointGenerationBatch).where(
                TestPointGenerationBatch.id == batch_id,
                TestPointGenerationBatch.organization_id == organization_id,
                TestPointGenerationBatch.project_id == project_id,
            )
        )
        if item is None:
            raise HTTPException(status_code=404, detail="TestPoint generation batch not found")
        return item

    async def list_points(
        self, organization_id: UUID, project_id: UUID, batch_id: UUID
    ) -> list[TestPoint]:
        await self.get_batch(organization_id, project_id, batch_id)
        result = await self.session.scalars(
            select(TestPoint)
            .where(
                TestPoint.organization_id == organization_id,
                TestPoint.project_id == project_id,
                TestPoint.generation_batch_id == batch_id,
                TestPoint.status == "active",
            )
            .order_by(TestPoint.created_at, TestPoint.id)
        )
        return list(result)

    async def get_point(
        self, organization_id: UUID, project_id: UUID, test_point_id: UUID
    ) -> TestPoint:
        item = await self.session.scalar(
            select(TestPoint).where(
                TestPoint.id == test_point_id,
                TestPoint.organization_id == organization_id,
                TestPoint.project_id == project_id,
                TestPoint.status == "active",
            )
        )
        if item is None:
            raise HTTPException(status_code=404, detail="TestPoint not found")
        return item

    async def list_versions(
        self, organization_id: UUID, project_id: UUID, test_point_id: UUID
    ) -> list[TestPointVersion]:
        await self.get_point(organization_id, project_id, test_point_id)
        result = await self.session.scalars(
            select(TestPointVersion)
            .where(
                TestPointVersion.test_point_id == test_point_id,
                TestPointVersion.organization_id == organization_id,
                TestPointVersion.project_id == project_id,
            )
            .order_by(TestPointVersion.version_no.desc())
        )
        return list(result)

    async def _validate_edit(
        self,
        *,
        item: TestPoint,
        organization_id: UUID,
        project_id: UUID,
        content: dict[str, object],
    ) -> None:
        current = item.current_content
        if not isinstance(current, dict):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "TEST_POINT_CURRENT_CONTENT_INVALID",
                    "message": "The current TestPoint content cannot be edited safely",
                },
            )
        if content.get("point_id") != current.get("point_id"):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "TEST_POINT_ID_IMMUTABLE",
                    "message": "point_id is a stable content identifier and cannot be changed",
                },
            )
        if content.get("module") != current.get("module"):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "TEST_POINT_MODULE_IMMUTABLE",
                    "message": (\n                        "module is inherited from the generation batch and cannot be changed"\n                    ),
                },
            )

        batch = await self.get_batch(
            organization_id, project_id, item.generation_batch_id
        )
        requirement_context = batch.context_snapshot
        if not isinstance(requirement_context, dict) or not isinstance(
            requirement_context.get("business_rules"), list
        ):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "TEST_POINT_SOURCE_CONTEXT_UNAVAILABLE",
                    "message": "The frozen requirement context is unavailable; edit was not saved",
                },
            )

        sibling_result = await self.session.scalars(
            select(TestPoint)
            .where(
                TestPoint.organization_id == organization_id,
                TestPoint.project_id == project_id,
                TestPoint.generation_batch_id == item.generation_batch_id,
                TestPoint.status == "active",
            )
            .order_by(TestPoint.created_at, TestPoint.id)
        )
        siblings = list(sibling_result)
        collection_points: list[dict[str, object]] = []
        found_current = False
        for sibling in siblings:
            sibling_content = (
                content if sibling.id == item.id else sibling.current_content
            )
            if sibling.id == item.id:
                found_current = True
            if not isinstance(sibling_content, dict):
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "TEST_POINT_BATCH_CONTENT_INVALID",
                        "message": (\n                            "A TestPoint in this batch has invalid content; edit was not saved"\n                        ),
                    },
                )
            collection_points.append(
                {key: value for key, value in sibling_content.items() if key != "module"}
            )
        if not found_current:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "TEST_POINT_BATCH_CONTENT_INVALID",
                    "message": "The TestPoint is not present in its source batch",
                },
            )

        report = TestPointContentValidator().validate(
            {"module": current["module"], "points": collection_points},
            requirement_context,
        )
        if report.get("passed") is not True:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "TEST_POINT_CONTENT_VALIDATION_FAILED",
                    "message": "Edited TestPoint content failed server-side validation",
                    "validation": report,
                },
            )

    async def update_point(
        self,
        *,
        organization_id: UUID,
        project_id: UUID,
        test_point_id: UUID,
        actor_user_id: UUID,
        expected_version_no: int,
        content: dict[str, object],
        change_summary: str | None,
    ) -> TestPoint:
        item = await self.session.scalar(
            select(TestPoint)
            .where(
                TestPoint.id == test_point_id,
                TestPoint.organization_id == organization_id,
                TestPoint.project_id == project_id,
                TestPoint.status == "active",
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if item is None:
            raise HTTPException(status_code=404, detail="TestPoint not found")
        if item.current_version_no != expected_version_no:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "RESOURCE_VERSION_CONFLICT",
                    "message": "TestPoint version changed; refresh and retry",
                    "expected_version_no": expected_version_no,
                    "current_version_no": item.current_version_no,
                },
            )

        await self._validate_edit(
            item=item,
            organization_id=organization_id,
            project_id=project_id,
            content=content,
        )

        next_version_no = item.current_version_no + 1
        version = TestPointVersion(
            id=uuid4(),
            organization_id=organization_id,
            project_id=project_id,
            test_point_id=item.id,
            version_no=next_version_no,
            content=content,
            content_sha256=_content_sha256(content),
            change_source="user_edit",
            change_summary=change_summary,
            created_by=actor_user_id,
        )
        self.session.add(version)
        item.current_version_id = version.id
        item.current_version_no = next_version_no
        item.current_content = content
        await self.session.commit()
        await self.session.refresh(item)
        return item
