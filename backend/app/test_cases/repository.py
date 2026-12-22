from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.test_cases.models import TestCaseGenerationBatch, TestPointSnapshot
from app.test_points.models import TestPoint, TestPointGenerationBatch, TestPointVersion
from app.test_points.service import _sha256


@dataclass(frozen=True, slots=True)
class LockedSourceTestPoint:
    """A TestPoint and the exact version selected while its parent row is locked."""

    point: TestPoint
    current_version: TestPointVersion | None


class TestCaseGenerationRepository:
    """Scoped G6 source queries and the row-lock boundary required by ADR-021.

    Lock order is always source TestPointGenerationBatch first, followed by
    TestPoint rows ordered by UUID. G6 edits and soft-deletes lock the same
    TestPoint row, so the selected current pointer is stable until this
    transaction completes. TestPointVersion rows are append-only and are read
    after the TestPoint locks have been acquired.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def lock_source_batch(
        self,
        *,
        organization_id: UUID,
        project_id: UUID,
        source_test_point_batch_id: UUID,
    ) -> TestPointGenerationBatch | None:
        result = await self.session.execute(
            select(TestPointGenerationBatch)
            .where(
                TestPointGenerationBatch.id == source_test_point_batch_id,
                TestPointGenerationBatch.organization_id == organization_id,
                TestPointGenerationBatch.project_id == project_id,
            )
            .with_for_update(of=TestPointGenerationBatch)
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    async def allocate_batch_no(
        self,
        *,
        organization_id: UUID,
        project_id: UUID,
        source_test_point_batch_id: UUID,
    ) -> int | None:
        """Allocate the next number while holding the source G6 batch row lock.

        The caller must keep this transaction open and insert the G7 Batch
        before committing. This makes the parent-row lock serialize MAX + 1
        with the unique (source_test_point_batch_id, batch_no) constraint as
        the final integrity guard. A missing or out-of-scope source returns
        None; no number is reserved outside the caller's transaction.
        """
        source_batch = await self.lock_source_batch(
            organization_id=organization_id,
            project_id=project_id,
            source_test_point_batch_id=source_test_point_batch_id,
        )
        if source_batch is None:
            return None

        result = await self.session.execute(
            select(func.coalesce(func.max(TestCaseGenerationBatch.batch_no), 0) + 1).where(
                TestCaseGenerationBatch.source_test_point_batch_id == source_test_point_batch_id
            )
        )
        return result.scalar_one()

    async def lock_source_test_points(
        self,
        *,
        organization_id: UUID,
        project_id: UUID,
        source_test_point_batch_id: UUID,
    ) -> list[LockedSourceTestPoint]:
        """Lock every point in deterministic order, then resolve its current version.

        Deleted points are deliberately returned too: eligibility is a service
        decision and must be based on the locked status, not a pre-lock filter.
        """
        result = await self.session.execute(
            select(TestPoint)
            .where(
                TestPoint.generation_batch_id == source_test_point_batch_id,
                TestPoint.organization_id == organization_id,
                TestPoint.project_id == project_id,
            )
            .order_by(TestPoint.id)
            .with_for_update(of=TestPoint)
            .execution_options(populate_existing=True)
        )
        points = list(result.scalars().all())
        if not points:
            return []

        version_ids = [point.current_version_id for point in points]
        versions_result = await self.session.execute(
            select(TestPointVersion).where(
                TestPointVersion.id.in_(version_ids),
                TestPointVersion.organization_id == organization_id,
                TestPointVersion.project_id == project_id,
            )
        )
        versions_by_id = {version.id: version for version in versions_result.scalars().all()}
        return [
            LockedSourceTestPoint(
                point=point,
                current_version=versions_by_id.get(point.current_version_id),
            )
            for point in points
        ]

    @staticmethod
    def verify_source_context(batch: TestPointGenerationBatch) -> bool:
        """Verify the immutable G6 context snapshot against its stored digest."""
        context_snapshot: Any = batch.context_snapshot
        if not isinstance(context_snapshot, dict):
            return False
        if not isinstance(batch.context_sha256, str):
            return False
        return _sha256(context_snapshot) == batch.context_sha256

    async def create_source_snapshots(
        self,
        *,
        test_case_generation_batch: TestCaseGenerationBatch,
        eligible_points: list[Any],
        snapshot_ids: dict[UUID, UUID] | None = None,
    ) -> list[TestPointSnapshot]:
        """Insert immutable source snapshots and flush without committing.

        The caller must invoke this inside the same transaction that created
        the TestCaseGenerationBatch and acquired the source TestPoint locks.
        A flush makes constraint failures visible while preserving atomic
        rollback ownership at the transaction boundary.
        """
        if not eligible_points:
            return []
        if snapshot_ids is None:
            snapshot_ids = {source.test_point_id: uuid4() for source in eligible_points}
        source_point_ids = [source.test_point_id for source in eligible_points]
        result = await self.session.execute(
            select(TestPoint.id, TestPoint.analysis_id, TestPoint.module_id).where(
                TestPoint.id.in_(source_point_ids),
                TestPoint.generation_batch_id
                == test_case_generation_batch.source_test_point_batch_id,
                TestPoint.analysis_id == test_case_generation_batch.analysis_id,
                TestPoint.organization_id == test_case_generation_batch.organization_id,
                TestPoint.project_id == test_case_generation_batch.project_id,
            )
        )
        authoritative_modules = {row.id: row for row in result.all()}
        snapshots: list[TestPointSnapshot] = []
        for source in eligible_points:
            point = authoritative_modules.get(source.test_point_id)
            if point is None or point.module_id is None:
                raise ValueError(
                    "Eligible source TestPoint has no authoritative module assignment: "
                    f"{source.test_point_id}"
                )
            if hasattr(source, "analysis_id") and source.analysis_id != point.analysis_id:
                raise ValueError(
                    f"Eligible source TestPoint analysis changed: {source.test_point_id}"
                )
            if hasattr(source, "module_id") and source.module_id != point.module_id:
                raise ValueError(
                    f"Eligible source TestPoint module changed: {source.test_point_id}"
                )
            snapshots.append(
                TestPointSnapshot(
                    organization_id=test_case_generation_batch.organization_id,
                    project_id=test_case_generation_batch.project_id,
                    id=snapshot_ids[source.test_point_id],
                    test_case_generation_batch_id=test_case_generation_batch.id,
                    source_test_point_batch_id=test_case_generation_batch.source_test_point_batch_id,
                    source_test_point_id=source.test_point_id,
                    source_test_point_version_id=source.version_id,
                    analysis_id=point.analysis_id,
                    module_id=point.module_id,
                    point_key=source.point_key,
                    content_snapshot=source.content_snapshot,
                    content_sha256=source.content_sha256,
                )
            )
        self.session.add_all(snapshots)
        await self.session.flush()
        return snapshots
