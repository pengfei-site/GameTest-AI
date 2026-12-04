from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.execution import RequirementAnalysisResultWriter
from app.ai_platform.models import AITask
from app.test_cases.models import TestCaseGenerationBatch, TestCaseGenerationItem
from app.test_points.result_writer import TestPointTaskResultWriter


class TestCaseTaskResultWriter:
    """Stage raw model payloads by Snapshot without performing G7-07 validation."""

    async def _batch_for_task(self, session: AsyncSession, task: AITask) -> TestCaseGenerationBatch:
        batch = await session.scalar(
            select(TestCaseGenerationBatch)
            .where(
                TestCaseGenerationBatch.id == task.business_id,
                TestCaseGenerationBatch.ai_task_id == task.id,
                TestCaseGenerationBatch.organization_id == task.organization_id,
                TestCaseGenerationBatch.project_id == task.project_id,
            )
            .with_for_update()
        )
        if batch is None:
            raise RuntimeError("TestCase generation batch for task was not found")
        return batch

    async def on_claim(self, session: AsyncSession, task: AITask) -> None:
        batch = await self._batch_for_task(session, task)
        if batch.status == "queued":
            batch.status = "running"
            batch.started_at = task.started_at or datetime.now(UTC)
        elif batch.status != "running":
            raise RuntimeError("TestCase generation batch is already terminal")
        items = list(
            (
                await session.scalars(
                    select(TestCaseGenerationItem)
                    .where(
                        TestCaseGenerationItem.test_case_generation_batch_id == batch.id,
                        TestCaseGenerationItem.organization_id == batch.organization_id,
                        TestCaseGenerationItem.project_id == batch.project_id,
                        TestCaseGenerationItem.status == "queued",
                    )
                    .order_by(TestCaseGenerationItem.test_point_snapshot_id)
                    .with_for_update()
                )
            ).all()
        )
        now = datetime.now(UTC)
        for item in items:
            item.status = "running"
            item.started_at = item.started_at or now

    async def apply(
        self,
        session: AsyncSession,
        task: AITask,
        *,
        outcome: str,
        result: dict[str, object] | None,
    ) -> None:
        batch = await self._batch_for_task(session, task)
        if batch.status not in {"queued", "running"}:
            raise RuntimeError("TestCase generation batch is already terminal")

        items = list(
            (
                await session.scalars(
                    select(TestCaseGenerationItem)
                    .where(
                        TestCaseGenerationItem.test_case_generation_batch_id == batch.id,
                        TestCaseGenerationItem.organization_id == batch.organization_id,
                        TestCaseGenerationItem.project_id == batch.project_id,
                    )
                    .order_by(TestCaseGenerationItem.test_point_snapshot_id)
                    .with_for_update()
                )
            ).all()
        )
        now = datetime.now(UTC)
        if outcome in {"succeeded", "partial"}:
            if result is None or result.get("business_type") != "test_case_generation":
                raise RuntimeError("Successful TestCase task has no valid raw result envelope")
            if result.get("batch_id") != str(batch.id) or task.business_id != batch.id:
                raise RuntimeError("TestCase result batch identifier does not match its task")
            execution_snapshot = task.execution_snapshot
            if not isinstance(execution_snapshot, dict):
                raise RuntimeError("TestCase task execution snapshot is missing")
            if result.get("context_sha256") != execution_snapshot.get("context_sha256"):
                raise RuntimeError("TestCase result context hash does not match its task snapshot")
            if result.get("prompt_version_id") != str(batch.prompt_version_id):
                raise RuntimeError("TestCase result PromptVersion does not match its batch")
            if result.get("model_config_id") != str(batch.model_config_id):
                raise RuntimeError("TestCase result Model Config does not match its batch")
            raw_results = result.get("snapshot_results")
            if not isinstance(raw_results, list):
                raise RuntimeError("TestCase result does not contain Snapshot results")

            item_by_snapshot = {str(item.test_point_snapshot_id): item for item in items}
            seen: set[str] = set()
            staged: dict[str, dict[str, Any]] = {}
            for entry in raw_results:
                if not isinstance(entry, dict):
                    raise RuntimeError("TestCase raw Snapshot result is invalid")
                snapshot_id = entry.get("snapshot_id")
                if not isinstance(snapshot_id, str) or snapshot_id not in item_by_snapshot:
                    raise RuntimeError("TestCase raw result references an unknown Snapshot")
                if snapshot_id in seen:
                    raise RuntimeError("TestCase raw result contains a duplicate Snapshot")
                raw_output = entry.get("raw_output")
                raw_content = entry.get("raw_content")
                if not isinstance(raw_output, (dict, list)) or not isinstance(raw_content, str):
                    raise RuntimeError("TestCase raw model output is malformed")
                seen.add(snapshot_id)
                staged[snapshot_id] = {
                    "stage": "raw_pending_validation",
                    "schema_version": 1,
                    "raw_output": raw_output,
                    "raw_content": raw_content,
                    "usage": entry.get("usage", {}),
                    "provider_request_id": entry.get("provider_request_id"),
                    "finish_reason": entry.get("finish_reason"),
                    "prompt_version_id": str(batch.prompt_version_id),
                    "model_config_id": str(batch.model_config_id),
                    "context_sha256": result.get("context_sha256"),
                    "staged_at": now.isoformat(),
                }
            if seen != set(item_by_snapshot):
                raise RuntimeError("TestCase result must contain exactly one result per Snapshot")
            for snapshot_id, payload in staged.items():
                item = item_by_snapshot[snapshot_id]
                item.validation_summary = payload
                item.generated_count = 0
        elif outcome in {"failed", "cancelled"}:
            batch.result_summary = {
                "stage": "execution_failed",
                "error_code": task.error_code or "AI_TASK_EXECUTION_FAILED",
                "generated_count": 0,
            }
        else:
            raise ValueError(f"Unsupported TestCase task outcome: {outcome}")

        # G7-06 intentionally leaves Item and Batch aggregate statuses non-terminal.
        # G7-07 owns validation, failure isolation, and terminal aggregation.
        batch.started_at = batch.started_at or task.started_at
        batch.result_summary = {
            **(batch.result_summary or {}),
            "stage": "raw_results_staged"
            if outcome in {"succeeded", "partial"}
            else "execution_failed",
            "snapshot_count": len(items),
            "validation_pending": outcome in {"succeeded", "partial"},
        }


class TestCaseTaskResultWriterRouter:
    """Route business persistence while preserving the shared G5 task state machine."""

    def __init__(self) -> None:
        self.requirement_analysis = RequirementAnalysisResultWriter()
        self.test_point_generation = TestPointTaskResultWriter()
        self.test_case_generation = TestCaseTaskResultWriter()

    async def on_claim(self, session: AsyncSession, task: AITask) -> None:
        if task.business_type == "test_point_generation":
            await self.test_point_generation.on_claim(session, task)
        elif task.business_type == "test_case_generation":
            await self.test_case_generation.on_claim(session, task)

    async def apply(
        self,
        session: AsyncSession,
        task: AITask,
        *,
        outcome: str,
        result: dict[str, object] | None,
    ) -> None:
        if task.business_type == "requirement_analysis":
            await self.requirement_analysis.apply(session, task, outcome=outcome, result=result)
        elif task.business_type == "test_case_generation":
            await self.test_case_generation.apply(session, task, outcome=outcome, result=result)
