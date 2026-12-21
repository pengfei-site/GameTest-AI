from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.execution import RequirementAnalysisResultWriter
from app.ai_platform.models import AITask
from app.requirements.models import RequirementAnalysisModule
from app.test_cases.models import (
    TestCase,
    TestCaseGenerationBatch,
    TestCaseGenerationItem,
    TestCaseVersion,
    TestPointSnapshot,
)
from app.test_cases.validator import TestCaseContentValidator
from app.test_points.models import TestPointGenerationBatch
from app.test_points.result_writer import TestPointTaskResultWriter
from app.test_points.service import _sha256


class TestCaseTaskResultWriter:
    """Validate each frozen Snapshot result and aggregate Item outcomes atomically."""

    __test__ = False

    TERMINAL_BATCH_STATUSES = frozenset({"succeeded", "partial", "failed", "cancelled"})
    TERMINAL_ITEM_STATUSES = frozenset({"succeeded", "failed", "skipped"})

    def __init__(self, validator: TestCaseContentValidator | None = None) -> None:
        self.validator = validator or TestCaseContentValidator()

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

    @staticmethod
    def _failed_report(code: str, message: str) -> dict[str, object]:
        return {
            "validator_name": TestCaseContentValidator.NAME,
            "validator_version": TestCaseContentValidator.VERSION,
            "result": "failed",
            "passed": False,
            "total": 0,
            "generated_count": 0,
            "error_count": 1,
            "warning_count": 0,
            "errors": [{"code": code, "message": message}],
            "warnings": [],
            "validated_cases": [],
        }

    async def _source_context(
        self,
        session: AsyncSession,
        batch: TestCaseGenerationBatch,
        task: AITask,
        result: dict[str, object],
    ) -> tuple[dict[str, object] | None, bool]:
        source_batch = await session.scalar(
            select(TestPointGenerationBatch).where(
                TestPointGenerationBatch.id == batch.source_test_point_batch_id,
                TestPointGenerationBatch.organization_id == batch.organization_id,
                TestPointGenerationBatch.project_id == batch.project_id,
            )
        )
        execution_snapshot = task.execution_snapshot
        if source_batch is None or not isinstance(execution_snapshot, dict):
            return None, False

        context_snapshot = source_batch.context_snapshot
        if not isinstance(context_snapshot, dict):
            return None, False
        try:
            digest = _sha256(context_snapshot)
            frozen_context = execution_snapshot.get("context_snapshot")
            frozen_digest = _sha256(frozen_context)
        except (TypeError, ValueError):
            return context_snapshot, False

        valid = (
            digest == source_batch.context_sha256
            and digest == execution_snapshot.get("context_sha256")
            and digest == result.get("context_sha256")
            and frozen_digest == digest
            and frozen_context == context_snapshot
            and execution_snapshot.get("source_test_point_batch_id") == str(source_batch.id)
        )
        return context_snapshot, valid

    async def _validate_successful_result(
        self,
        session: AsyncSession,
        batch: TestCaseGenerationBatch,
        task: AITask,
        items: list[TestCaseGenerationItem],
        result: dict[str, object],
        *,
        task_result_sha256: str,
        now: datetime,
    ) -> None:
        if result.get("business_type") != "test_case_generation":
            raise RuntimeError("Successful TestCase task has an invalid result business type")
        if result.get("batch_id") != str(batch.id) or task.business_id != batch.id:
            raise RuntimeError("TestCase result batch identifier does not match its task")
        if result.get("prompt_version_id") != str(batch.prompt_version_id):
            raise RuntimeError("TestCase result PromptVersion does not match its batch")
        if result.get("model_config_id") != str(batch.model_config_id):
            raise RuntimeError("TestCase result Model Config does not match its batch")

        raw_results = result.get("snapshot_results")
        if not isinstance(raw_results, list):
            raise RuntimeError("TestCase result does not contain Snapshot results")

        item_by_snapshot = {str(item.test_point_snapshot_id): item for item in items}
        snapshot_ids = [item.test_point_snapshot_id for item in items]
        snapshots = list(
            (
                await session.scalars(
                    select(TestPointSnapshot)
                    .join(
                        RequirementAnalysisModule,
                        (RequirementAnalysisModule.id == TestPointSnapshot.module_id)
                        & (RequirementAnalysisModule.analysis_id == TestPointSnapshot.analysis_id)
                        & (
                            RequirementAnalysisModule.organization_id
                            == TestPointSnapshot.organization_id
                        )
                        & (RequirementAnalysisModule.project_id == TestPointSnapshot.project_id),
                    )
                    .where(
                        TestPointSnapshot.id.in_(snapshot_ids),
                        TestPointSnapshot.test_case_generation_batch_id == batch.id,
                        TestPointSnapshot.organization_id == batch.organization_id,
                        TestPointSnapshot.project_id == batch.project_id,
                        RequirementAnalysisModule.module_order.is_not(None),
                    )
                    .order_by(
                        RequirementAnalysisModule.module_order,
                        TestPointSnapshot.point_key,
                        TestPointSnapshot.id,
                    )
                )
            ).all()
        )
        snapshot_by_id = {str(snapshot.id): snapshot for snapshot in snapshots}

        seen: set[str] = set()
        result_by_snapshot: dict[str, dict[str, object]] = {}
        for entry in raw_results:
            if not isinstance(entry, dict):
                raise RuntimeError("TestCase raw Snapshot result is invalid")
            snapshot_id = entry.get("snapshot_id")
            if not isinstance(snapshot_id, str) or snapshot_id not in item_by_snapshot:
                raise RuntimeError("TestCase raw result references an unknown Snapshot")
            if snapshot_id in seen:
                raise RuntimeError("TestCase raw result contains a duplicate Snapshot")
            raw_content = entry.get("raw_content")
            raw_output = entry.get("raw_output")
            if not isinstance(raw_content, str) or not isinstance(raw_output, (dict, list)):
                raise RuntimeError("TestCase raw model output is malformed")
            seen.add(snapshot_id)
            result_by_snapshot[snapshot_id] = entry

        if seen != set(item_by_snapshot):
            raise RuntimeError("TestCase result must contain exactly one result per Snapshot")

        context_snapshot, context_valid = await self._source_context(session, batch, task, result)
        cases_to_create: list[TestCase] = []
        versions_to_create: list[TestCaseVersion] = []
        ordered_snapshot_ids = {str(snapshot.id): index for index, snapshot in enumerate(snapshots)}
        ordered_items = sorted(
            item_by_snapshot.items(),
            key=lambda pair: (
                ordered_snapshot_ids.get(pair[0], len(ordered_snapshot_ids)),
                pair[0],
            ),
        )
        next_case_no = 0
        for snapshot_id, item in ordered_items:
            entry = result_by_snapshot[snapshot_id]
            snapshot = snapshot_by_id.get(snapshot_id)
            if snapshot is None:
                report = self._failed_report(
                    "SOURCE_SNAPSHOT_NOT_FOUND",
                    "The immutable source Snapshot could not be loaded",
                )
            else:
                source_projection = {
                    "snapshot_id": str(snapshot.id),
                    "source_test_point_id": str(snapshot.source_test_point_id),
                    "source_test_point_version_id": str(snapshot.source_test_point_version_id),
                    "point_key": snapshot.point_key,
                    "content_sha256": snapshot.content_sha256,
                    "content_snapshot": snapshot.content_snapshot,
                }
                execution_error = entry.get("execution_error")
                if isinstance(execution_error, dict):
                    code = execution_error.get("code")
                    message = execution_error.get("message")
                    report = self._failed_report(
                        code if isinstance(code, str) else "PROVIDER_ITEM_EXECUTION_FAILED",
                        message
                        if isinstance(message, str)
                        else "Provider execution failed for this Item",
                    )
                else:
                    report = self.validator.validate(
                        entry["raw_output"],
                        source_snapshot=source_projection,
                        requirement_context=context_snapshot,
                    )

            if not context_valid:
                errors = report.get("errors")
                error_list = list(errors) if isinstance(errors, list) else []
                error_list.append(
                    {
                        "code": "SOURCE_CONTEXT_INTEGRITY_FAILED",
                        "message": "The frozen G6 source context failed integrity verification",
                    }
                )
                report = {
                    **report,
                    "result": "failed",
                    "passed": False,
                    "generated_count": 0,
                    "error_count": len(error_list),
                    "errors": error_list,
                    "validated_cases": [],
                }

            entry_digest = _sha256(entry)
            if item.status in self.TERMINAL_ITEM_STATUSES:
                if item.validation_summary.get("result_sha256") != entry_digest:
                    raise RuntimeError(
                        "A terminal TestCase Item cannot be overwritten by a different result"
                    )
                continue

            passed = report.get("passed") is True
            validated_cases = report.get("validated_cases")
            case_count = len(validated_cases) if passed and isinstance(validated_cases, list) else 0
            persisted_candidates: list[dict[str, object]] = []
            if passed:
                if snapshot is None:
                    raise RuntimeError(
                        "A successful TestCase Item has no immutable source Snapshot"
                    )
                if not isinstance(validated_cases, list):
                    raise RuntimeError(
                        "A validated TestCase Item has an invalid normalized case list"
                    )
                for candidate in validated_cases:
                    if not isinstance(candidate, dict):
                        raise RuntimeError("A validated TestCase candidate is malformed")
                    case_key = candidate.get("case_key")
                    content = candidate.get("content")
                    if (
                        not isinstance(case_key, str)
                        or not case_key
                        or not isinstance(content, dict)
                    ):
                        raise RuntimeError(
                            "A validated TestCase candidate has invalid identity or content"
                        )
                    next_case_no += 1
                    case_key = f"TC-{next_case_no:04d}"
                    persisted_candidates.append({"case_key": case_key, "content": content})
                    case_id = uuid4()
                    version_id = uuid4()
                    cases_to_create.append(
                        TestCase(
                            id=case_id,
                            organization_id=batch.organization_id,
                            project_id=batch.project_id,
                            test_case_generation_batch_id=batch.id,
                            generation_item_id=item.id,
                            test_point_snapshot_id=item.test_point_snapshot_id,
                            module_id=snapshot.module_id,
                            case_no=next_case_no,
                            case_key=case_key,
                            current_version_id=version_id,
                            current_version_no=1,
                            current_content=deepcopy(content),
                            status="active",
                        )
                    )
                    versions_to_create.append(
                        TestCaseVersion(
                            id=version_id,
                            organization_id=batch.organization_id,
                            project_id=batch.project_id,
                            test_case_id=case_id,
                            version_no=1,
                            content=deepcopy(content),
                            content_sha256=_sha256(content),
                            change_source="generated",
                            change_summary="由 G7 TestCase 生成批次创建",
                            created_by=batch.requested_by,
                        )
                    )
            report = {**report, "validated_cases": persisted_candidates if passed else []}
            item.validation_summary = {
                "stage": "validated",
                "schema_version": 1,
                "raw_output": entry["raw_output"],
                "raw_content": entry["raw_content"],
                "usage": entry.get("usage", {}),
                "provider_request_id": entry.get("provider_request_id"),
                "finish_reason": entry.get("finish_reason"),
                "generation_attempts": entry.get("generation_attempts", []),
                "generation_attempt_count": entry.get("generation_attempt_count", 1),
                "executor_validation": entry.get("executor_validation"),
                "prompt_version_id": str(batch.prompt_version_id),
                "model_config_id": str(batch.model_config_id),
                "context_sha256": result.get("context_sha256"),
                "result_sha256": entry_digest,
                "validation": report,
                "validated_cases": persisted_candidates if passed else [],
                "validated_at": now.isoformat(),
            }
            item.generated_count = case_count
            item.finished_at = now
            if passed:
                item.status = "succeeded"
                item.error_code = None
                item.error_message = None
            else:
                item.status = "failed"
                errors = report.get("errors")
                first_error = errors[0] if isinstance(errors, list) and errors else {}
                first_code = first_error.get("code") if isinstance(first_error, dict) else None
                item.error_code = (
                    first_code if isinstance(first_code, str) else "TEST_CASE_VALIDATION_FAILED"
                )
                item.error_message = (
                    str(first_error.get("message", "TestCase validation failed"))
                    if isinstance(first_error, dict)
                    else "TestCase validation failed"
                )

        # Insert parent Case rows before their V1 rows; the reverse
        # current-version FK is deferred until the caller commits the G5
        # ResultWriter transaction.
        if cases_to_create:
            session.add_all(cases_to_create)
            await session.flush()
            session.add_all(versions_to_create)
            await session.flush()

        batch.result_summary = {
            **(batch.result_summary or {}),
            "stage": "validated",
            "task_outcome": "succeeded",
            "task_result_sha256": task_result_sha256,
            "snapshot_count": len(items),
            "generated_count": next_case_no,
            "case_numbering": {
                "start": "TC-0001" if next_case_no else None,
                "end": f"TC-{next_case_no:04d}" if next_case_no else None,
            },
            "source_context_sha256": result.get("context_sha256"),
        }

    async def apply(
        self,
        session: AsyncSession,
        task: AITask,
        *,
        outcome: str,
        result: dict[str, object] | None,
    ) -> None:
        batch = await self._batch_for_task(session, task)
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
        task_result_sha256 = _sha256(
            {
                "outcome": outcome,
                "result": result,
                "error_code": task.error_code,
                "error_message": task.error_message,
            }
        )
        if batch.status in self.TERMINAL_BATCH_STATUSES:
            if batch.result_summary.get("task_result_sha256") == task_result_sha256:
                return
            raise RuntimeError(
                "A terminal TestCase batch cannot be overwritten by a different task result"
            )

        if outcome in {"succeeded", "partial"}:
            if result is None:
                raise RuntimeError("Successful TestCase task has no raw result payload")
            await self._validate_successful_result(
                session,
                batch,
                task,
                items,
                result,
                task_result_sha256=task_result_sha256,
                now=now,
            )
        elif outcome in {"failed", "cancelled"}:
            terminal_item_status = "skipped" if outcome == "cancelled" else "failed"
            error_code = task.error_code or (
                "TASK_CANCELLED" if outcome == "cancelled" else "AI_TASK_EXECUTION_FAILED"
            )
            error_message = task.error_message or (
                "Task was cancelled"
                if outcome == "cancelled"
                else "TestCase generation task failed"
            )
            for item in items:
                if item.status in self.TERMINAL_ITEM_STATUSES:
                    continue
                item.status = terminal_item_status
                item.error_code = error_code
                item.error_message = error_message
                item.generated_count = 0
                item.finished_at = now
                item.validation_summary = {
                    "stage": "cancelled" if outcome == "cancelled" else "execution_failed",
                    "error_code": error_code,
                    "error_message": error_message,
                }
            batch.result_summary = {
                "stage": "execution_failed" if outcome == "failed" else "cancelled",
                "task_outcome": outcome,
                "task_result_sha256": task_result_sha256,
                "error_code": error_code,
                "generated_count": 0,
            }
        else:
            raise ValueError(f"Unsupported TestCase task outcome: {outcome}")

        counts = {
            status: sum(1 for item in items if item.status == status)
            for status in ("succeeded", "failed", "skipped")
        }
        if outcome == "cancelled":
            batch.status = "cancelled"
        elif counts["succeeded"] == len(items) and items:
            batch.status = "succeeded"
        elif counts["succeeded"] > 0:
            batch.status = "partial"
        else:
            batch.status = "failed"

        batch.started_at = batch.started_at or task.started_at or now
        batch.finished_at = now
        validation_error_count = 0
        for item in items:
            validation = item.validation_summary.get("validation")
            if isinstance(validation, dict):
                validation_error_count += int(validation.get("error_count", 0))
        batch.result_summary = {
            **(batch.result_summary or {}),
            "stage": "validated"
            if outcome in {"succeeded", "partial"}
            else batch.result_summary.get("stage"),
            "task_outcome": outcome,
            "task_result_sha256": task_result_sha256,
            "snapshot_count": len(items),
            "succeeded_item_count": counts["succeeded"],
            "failed_item_count": counts["failed"],
            "skipped_item_count": counts["skipped"],
            "generated_count": sum(item.generated_count for item in items),
            "validation_error_count": validation_error_count,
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
        elif task.business_type == "test_point_generation":
            await self.test_point_generation.apply(session, task, outcome=outcome, result=result)
        elif task.business_type == "test_case_generation":
            await self.test_case_generation.apply(session, task, outcome=outcome, result=result)
