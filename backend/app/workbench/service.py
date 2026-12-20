from datetime import UTC, datetime
from typing import Final
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.models import AITask
from app.projects.models import Project
from app.requirements.models import (
    QuestionResolutionEvent,
    RequirementAnalysis,
    RequirementDocument,
    RequirementDocumentVersion,
    RequirementQuestion,
)
from app.test_cases.models import TestCase, TestCaseGenerationBatch
from app.test_points.models import TestPoint, TestPointGenerationBatch

REQUIREMENT_PARSE_STATUSES: Final[tuple[str, ...]] = (
    "pending",
    "queued",
    "running",
    "succeeded",
    "failed",
)
ANALYSIS_STATUSES: Final[tuple[str, ...]] = (
    "queued",
    "running",
    "succeeded",
    "failed",
    "cancelled",
)
GENERATION_BATCH_STATUSES: Final[tuple[str, ...]] = (
    "queued",
    "running",
    "succeeded",
    "partial",
    "failed",
    "cancelled",
)
AI_TASK_STATUSES: Final[tuple[str, ...]] = (
    "queued",
    "running",
    "succeeded",
    "partial",
    "failed",
    "cancel_requested",
    "cancelled",
)


def _zero_counts(statuses: tuple[str, ...]) -> dict[str, int]:
    return dict.fromkeys(statuses, 0)


def _count_rows(rows) -> dict[str, int]:
    return {str(status): int(count) for status, count in rows}


def _latest_batch_payload(row) -> dict[str, object] | None:
    if row is None:
        return None
    return {
        "id": row.id,
        "batch_no": row.batch_no,
        "status": row.status,
        "created_at": row.created_at,
        "finished_at": row.finished_at,
    }


class ProjectWorkbenchService:
    """Read-only project summary assembled from bounded aggregate queries."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def summary(
        self,
        *,
        project_id: UUID,
        organization_id: UUID,
        permissions: dict[str, bool],
    ) -> dict[str, object]:
        project = await self.session.scalar(
            select(Project).where(
                Project.id == project_id,
                Project.organization_id == organization_id,
                Project.deleted_at.is_(None),
            )
        )
        if project is None:
            # The API performs the same visibility check before entering this service.
            raise LookupError("Project not found")

        requirements = (
            await self._requirements_summary(project_id, organization_id)
            if permissions["requirements"]
            else {"available": False}
        )
        test_points = (
            await self._test_points_summary(project_id, organization_id)
            if permissions["test_points"]
            else {"available": False}
        )
        test_cases = (
            await self._test_cases_summary(project_id, organization_id)
            if permissions["test_cases"]
            else {"available": False}
        )
        ai_tasks = (
            await self._ai_tasks_summary(project_id, organization_id)
            if permissions["ai_tasks"]
            else {"available": False}
        )

        return {
            "project": {
                "id": project.id,
                "organization_id": project.organization_id,
                "name": project.name,
                "key": project.key,
                "description": project.description,
                "status": project.status,
                "created_at": project.created_at,
                "updated_at": project.updated_at,
            },
            "requirements": requirements,
            "test_points": test_points,
            "test_cases": test_cases,
            "ai_tasks": ai_tasks,
            "generated_at": datetime.now(UTC),
        }

    async def _requirements_summary(
        self, project_id: UUID, organization_id: UUID
    ) -> dict[str, object]:
        scope = (
            RequirementDocument.organization_id == organization_id,
            RequirementDocument.project_id == project_id,
            RequirementDocument.deleted_at.is_(None),
        )
        document_count = int(
            await self.session.scalar(
                select(func.count(RequirementDocument.id)).where(*scope)
            )
            or 0
        )

        latest_versions = (
            select(
                RequirementDocumentVersion.id.label("version_id"),
                RequirementDocumentVersion.requirement_document_id.label("document_id"),
                RequirementDocumentVersion.parse_status.label("parse_status"),
                func.row_number()
                .over(
                    partition_by=RequirementDocumentVersion.requirement_document_id,
                    order_by=(
                        RequirementDocumentVersion.version_no.desc(),
                        RequirementDocumentVersion.id.desc(),
                    ),
                )
                .label("row_no"),
            )
            .join(
                RequirementDocument,
                (RequirementDocument.id == RequirementDocumentVersion.requirement_document_id)
                & (RequirementDocument.organization_id == RequirementDocumentVersion.organization_id)
                & (RequirementDocument.project_id == RequirementDocumentVersion.project_id),
            )
            .where(
                RequirementDocumentVersion.organization_id == organization_id,
                RequirementDocumentVersion.project_id == project_id,
                RequirementDocument.deleted_at.is_(None),
            )
            .cte("workbench_latest_versions")
        )
        version_status_rows = await self.session.execute(
            select(latest_versions.c.parse_status, func.count())
            .where(latest_versions.c.row_no == 1)
            .group_by(latest_versions.c.parse_status)
        )
        parse_counts = _zero_counts(REQUIREMENT_PARSE_STATUSES)
        parse_counts.update(_count_rows(version_status_rows.all()))

        documents_without_version = int(
            await self.session.scalar(
                select(func.count(RequirementDocument.id))
                .where(*scope)
                .where(
                    ~select(RequirementDocumentVersion.id)
                    .where(
                        RequirementDocumentVersion.requirement_document_id
                        == RequirementDocument.id,
                        RequirementDocumentVersion.organization_id == organization_id,
                        RequirementDocumentVersion.project_id == project_id,
                    )
                    .exists()
                )
            )
            or 0
        )

        current_analyses = (
            select(
                RequirementAnalysis.id.label("analysis_id"),
                RequirementAnalysis.requirement_document_id.label("document_id"),
                RequirementAnalysis.status.label("status"),
            )
            .join(
                latest_versions,
                latest_versions.c.version_id == RequirementAnalysis.document_version_id,
            )
            .where(
                latest_versions.c.row_no == 1,
                RequirementAnalysis.organization_id == organization_id,
                RequirementAnalysis.project_id == project_id,
                RequirementAnalysis.is_current.is_(True),
            )
            .cte("workbench_current_analyses")
        )
        analysis_status_rows = await self.session.execute(
            select(current_analyses.c.status, func.count()).group_by(current_analyses.c.status)
        )
        analysis_counts = _zero_counts(ANALYSIS_STATUSES)
        analysis_counts.update(_count_rows(analysis_status_rows.all()))

        documents_without_current_analysis = int(
            await self.session.scalar(
                select(func.count(RequirementDocument.id))
                .where(*scope)
                .where(
                    ~select(current_analyses.c.analysis_id)
                    .where(current_analyses.c.document_id == RequirementDocument.id)
                    .exists()
                )
            )
            or 0
        )

        successful_current_analyses = (
            select(current_analyses.c.analysis_id)
            .where(current_analyses.c.status == "succeeded")
            .cte("workbench_successful_analyses")
        )
        latest_events = (
            select(
                QuestionResolutionEvent.id.label("event_id"),
                QuestionResolutionEvent.question_id.label("question_id"),
                QuestionResolutionEvent.action.label("action"),
                func.row_number()
                .over(
                    partition_by=QuestionResolutionEvent.question_id,
                    order_by=(
                        QuestionResolutionEvent.revision_no.desc(),
                        QuestionResolutionEvent.id.desc(),
                    ),
                )
                .label("row_no"),
            )
            .where(
                QuestionResolutionEvent.organization_id == organization_id,
                QuestionResolutionEvent.project_id == project_id,
            )
            .cte("workbench_latest_question_events")
        )
        pending_confirmation_count = int(
            await self.session.scalar(
                select(func.count(RequirementQuestion.id))
                .join(
                    successful_current_analyses,
                    successful_current_analyses.c.analysis_id
                    == RequirementQuestion.analysis_id,
                )
                .outerjoin(
                    latest_events,
                    (latest_events.c.question_id == RequirementQuestion.id)
                    & (latest_events.c.row_no == 1),
                )
                .where(
                    RequirementQuestion.organization_id == organization_id,
                    RequirementQuestion.project_id == project_id,
                    (latest_events.c.event_id.is_(None))
                    | (latest_events.c.action == "reopened"),
                )
            )
            or 0
        )

        return {
            "available": True,
            "document_count": document_count,
            "documents_without_version_count": documents_without_version,
            "latest_version_parse_status_counts": parse_counts,
            "current_analysis_status_counts": analysis_counts,
            "documents_without_current_analysis_count": documents_without_current_analysis,
            "pending_confirmation_count": pending_confirmation_count,
        }

    async def _test_points_summary(
        self, project_id: UUID, organization_id: UUID
    ) -> dict[str, object]:
        scope = (
            TestPoint.organization_id == organization_id,
            TestPoint.project_id == project_id,
        )
        active_count = int(
            await self.session.scalar(
                select(func.count(TestPoint.id)).where(
                    *scope,
                    TestPoint.status == "active",
                    TestPoint.deleted_at.is_(None),
                )
            )
            or 0
        )
        rows = await self.session.execute(
            select(TestPointGenerationBatch.status, func.count())
            .where(
                TestPointGenerationBatch.organization_id == organization_id,
                TestPointGenerationBatch.project_id == project_id,
            )
            .group_by(TestPointGenerationBatch.status)
        )
        batch_counts = _zero_counts(GENERATION_BATCH_STATUSES)
        batch_counts.update(_count_rows(rows.all()))
        latest = await self.session.execute(
            select(
                TestPointGenerationBatch.id,
                TestPointGenerationBatch.batch_no,
                TestPointGenerationBatch.status,
                TestPointGenerationBatch.created_at,
                TestPointGenerationBatch.finished_at,
            )
            .where(
                TestPointGenerationBatch.organization_id == organization_id,
                TestPointGenerationBatch.project_id == project_id,
            )
            .order_by(
                TestPointGenerationBatch.created_at.desc(),
                TestPointGenerationBatch.id.desc(),
            )
            .limit(1)
        )
        return {
            "available": True,
            "active_count": active_count,
            "generation_batch_status_counts": batch_counts,
            "latest_batch": _latest_batch_payload(latest.first()),
        }

    async def _test_cases_summary(
        self, project_id: UUID, organization_id: UUID
    ) -> dict[str, object]:
        active_count = int(
            await self.session.scalar(
                select(func.count(TestCase.id)).where(
                    TestCase.organization_id == organization_id,
                    TestCase.project_id == project_id,
                    TestCase.status == "active",
                    TestCase.deleted_at.is_(None),
                )
            )
            or 0
        )
        rows = await self.session.execute(
            select(TestCaseGenerationBatch.status, func.count())
            .where(
                TestCaseGenerationBatch.organization_id == organization_id,
                TestCaseGenerationBatch.project_id == project_id,
            )
            .group_by(TestCaseGenerationBatch.status)
        )
        batch_counts = _zero_counts(GENERATION_BATCH_STATUSES)
        batch_counts.update(_count_rows(rows.all()))
        latest = await self.session.execute(
            select(
                TestCaseGenerationBatch.id,
                TestCaseGenerationBatch.batch_no,
                TestCaseGenerationBatch.status,
                TestCaseGenerationBatch.created_at,
                TestCaseGenerationBatch.finished_at,
            )
            .where(
                TestCaseGenerationBatch.organization_id == organization_id,
                TestCaseGenerationBatch.project_id == project_id,
            )
            .order_by(
                TestCaseGenerationBatch.created_at.desc(),
                TestCaseGenerationBatch.id.desc(),
            )
            .limit(1)
        )
        return {
            "available": True,
            "active_count": active_count,
            "generation_batch_status_counts": batch_counts,
            "latest_batch": _latest_batch_payload(latest.first()),
        }

    async def _ai_tasks_summary(
        self, project_id: UUID, organization_id: UUID
    ) -> dict[str, object]:
        rows = await self.session.execute(
            select(AITask.status, func.count())
            .where(
                AITask.organization_id == organization_id,
                AITask.project_id == project_id,
            )
            .group_by(AITask.status)
        )
        counts = _zero_counts(AI_TASK_STATUSES)
        counts.update(_count_rows(rows.all()))
        return {"available": True, "status_counts": counts}
