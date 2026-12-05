from __future__ import annotations

import hashlib
import json
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.test_cases.models import (
    TestCase,
    TestCaseGenerationBatch,
    TestCaseGenerationItem,
    TestCaseVersion,
    TestPointSnapshot,
)
from app.test_cases.validator import TestCaseContentValidator
from app.test_points.models import TestPointGenerationBatch


def _content_sha256(content: dict[str, object]) -> str:
    canonical = json.dumps(
        content, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class TestCaseAssetService:
    """Tenant-scoped G7 asset reads and append-only TestCase version updates."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_batches(
        self, organization_id: UUID, project_id: UUID, *, page: int = 1, page_size: int = 50
    ) -> list[TestCaseGenerationBatch]:
        result = await self.session.scalars(
            select(TestCaseGenerationBatch)
            .where(
                TestCaseGenerationBatch.organization_id == organization_id,
                TestCaseGenerationBatch.project_id == project_id,
            )
            .order_by(TestCaseGenerationBatch.created_at.desc(), TestCaseGenerationBatch.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result)

    async def get_batch(
        self, organization_id: UUID, project_id: UUID, batch_id: UUID
    ) -> TestCaseGenerationBatch:
        item = await self.session.scalar(
            select(TestCaseGenerationBatch).where(
                TestCaseGenerationBatch.id == batch_id,
                TestCaseGenerationBatch.organization_id == organization_id,
                TestCaseGenerationBatch.project_id == project_id,
            )
        )
        if item is None:
            raise HTTPException(status_code=404, detail="TestCase generation batch not found")
        return item

    async def list_items(
        self,
        organization_id: UUID,
        project_id: UUID,
        batch_id: UUID,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> list[TestCaseGenerationItem]:
        await self.get_batch(organization_id, project_id, batch_id)
        result = await self.session.scalars(
            select(TestCaseGenerationItem)
            .where(
                TestCaseGenerationItem.test_case_generation_batch_id == batch_id,
                TestCaseGenerationItem.organization_id == organization_id,
                TestCaseGenerationItem.project_id == project_id,
            )
            .order_by(TestCaseGenerationItem.created_at, TestCaseGenerationItem.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result)

    async def get_item(
        self, organization_id: UUID, project_id: UUID, batch_id: UUID, item_id: UUID
    ) -> TestCaseGenerationItem:
        item = await self.session.scalar(
            select(TestCaseGenerationItem).where(
                TestCaseGenerationItem.id == item_id,
                TestCaseGenerationItem.test_case_generation_batch_id == batch_id,
                TestCaseGenerationItem.organization_id == organization_id,
                TestCaseGenerationItem.project_id == project_id,
            )
        )
        if item is None:
            raise HTTPException(status_code=404, detail="TestCase generation item not found")
        return item

    async def list_cases(
        self,
        organization_id: UUID,
        project_id: UUID,
        batch_id: UUID,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> list[TestCase]:
        await self.get_batch(organization_id, project_id, batch_id)
        result = await self.session.scalars(
            select(TestCase)
            .where(
                TestCase.test_case_generation_batch_id == batch_id,
                TestCase.organization_id == organization_id,
                TestCase.project_id == project_id,
                TestCase.status == "active",
            )
            .order_by(TestCase.created_at, TestCase.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result)

    async def get_case(self, organization_id: UUID, project_id: UUID, case_id: UUID) -> TestCase:
        item = await self.session.scalar(
            select(TestCase).where(
                TestCase.id == case_id,
                TestCase.organization_id == organization_id,
                TestCase.project_id == project_id,
                TestCase.status == "active",
            )
        )
        if item is None:
            raise HTTPException(status_code=404, detail="TestCase not found")
        return item

    async def list_versions(
        self,
        organization_id: UUID,
        project_id: UUID,
        case_id: UUID,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> list[TestCaseVersion]:
        await self.get_case(organization_id, project_id, case_id)
        result = await self.session.scalars(
            select(TestCaseVersion)
            .where(
                TestCaseVersion.test_case_id == case_id,
                TestCaseVersion.organization_id == organization_id,
                TestCaseVersion.project_id == project_id,
            )
            .order_by(TestCaseVersion.version_no.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(result)

    async def update_case(
        self,
        *,
        organization_id: UUID,
        project_id: UUID,
        case_id: UUID,
        actor_user_id: UUID,
        expected_version_no: int,
        content: dict[str, object],
        change_summary: str | None,
    ) -> TestCase:
        item = await self.session.scalar(
            select(TestCase)
            .where(
                TestCase.id == case_id,
                TestCase.organization_id == organization_id,
                TestCase.project_id == project_id,
                TestCase.status == "active",
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if item is None:
            raise HTTPException(status_code=404, detail="TestCase not found")
        if item.current_version_no != expected_version_no:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "RESOURCE_VERSION_CONFLICT",
                    "message": "TestCase version changed; refresh and retry",
                    "expected_version_no": expected_version_no,
                    "current_version_no": item.current_version_no,
                },
            )

        batch = await self.get_batch(
            organization_id, project_id, item.test_case_generation_batch_id
        )
        snapshot = await self.session.scalar(
            select(TestPointSnapshot).where(
                TestPointSnapshot.id == item.test_point_snapshot_id,
                TestPointSnapshot.test_case_generation_batch_id == batch.id,
                TestPointSnapshot.organization_id == organization_id,
                TestPointSnapshot.project_id == project_id,
            )
        )
        if snapshot is None:
            raise HTTPException(status_code=409, detail="TestCase source Snapshot is unavailable")
        source_batch = await self.session.scalar(
            select(TestPointGenerationBatch).where(
                TestPointGenerationBatch.id == batch.source_test_point_batch_id,
                TestPointGenerationBatch.organization_id == organization_id,
                TestPointGenerationBatch.project_id == project_id,
            )
        )
        if source_batch is None or not isinstance(source_batch.context_snapshot, dict):
            raise HTTPException(
                status_code=409, detail="Frozen source requirement context is unavailable"
            )
        validation = TestCaseContentValidator().validate(
            {"test_cases": [content]},
            source_snapshot={
                "snapshot_id": str(snapshot.id),
                "source_test_point_id": str(snapshot.source_test_point_id),
                "source_test_point_version_id": str(snapshot.source_test_point_version_id),
                "point_key": snapshot.point_key,
                "content_snapshot": snapshot.content_snapshot,
                "content_sha256": snapshot.content_sha256,
            },
            requirement_context=source_batch.context_snapshot,
        )
        if validation.get("passed") is not True:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "TEST_CASE_CONTENT_INVALID",
                    "message": "TestCase content failed validation",
                    "errors": validation.get("errors", []),
                },
            )
        validated_cases = validation.get("validated_cases")
        if (
            not isinstance(validated_cases, list)
            or not validated_cases
            or not isinstance(validated_cases[0], dict)
            or not isinstance(validated_cases[0].get("content"), dict)
        ):
            raise HTTPException(status_code=422, detail="TestCase content normalization failed")
        normalized = validated_cases[0]["content"]
        next_no = item.current_version_no + 1
        version = TestCaseVersion(
            id=uuid4(),
            organization_id=organization_id,
            project_id=project_id,
            test_case_id=item.id,
            version_no=next_no,
            content=normalized,
            content_sha256=_content_sha256(normalized),
            change_source="user_edit",
            change_summary=change_summary,
            created_by=actor_user_id,
        )
        self.session.add(version)
        await self.session.flush()
        item.current_version_id = version.id
        item.current_version_no = next_no
        item.current_content = normalized
        await self.session.flush()
        await self.session.commit()
        await self.session.refresh(item)
        return item
