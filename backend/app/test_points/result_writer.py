from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.execution import (
    RequirementAnalysisResultWriter,
)
from app.ai_platform.models import AITask
from app.test_points.models import TestPoint, TestPointGenerationBatch, TestPointVersion


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _content_sha256(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


class TestPointTaskResultWriter:
    """Persists a generated TestPoint batch in the AITask terminal transaction."""

    TERMINAL_BATCH_STATUSES = frozenset({"succeeded", "partial", "failed", "cancelled"})

    async def _batch_for_task(
        self,
        session: AsyncSession,
        task: AITask,
    ) -> TestPointGenerationBatch:
        batch = await session.scalar(
            select(TestPointGenerationBatch)
            .where(
                TestPointGenerationBatch.ai_task_id == task.id,
                TestPointGenerationBatch.id == task.business_id,
                TestPointGenerationBatch.organization_id == task.organization_id,
                TestPointGenerationBatch.project_id == task.project_id,
            )
            .with_for_update()
        )
        if batch is None:
            raise RuntimeError("TestPoint generation batch for task was not found")
        return batch

    async def on_claim(self, session: AsyncSession, task: AITask) -> None:
        batch = await self._batch_for_task(session, task)
        if batch.status == "queued":
            batch.status = "running"
            batch.started_at = task.started_at or datetime.now(UTC)
        elif batch.status != "running":
            raise RuntimeError("TestPoint generation batch is already terminal")

    @staticmethod
    def _successful_payload(
        batch: TestPointGenerationBatch,
        task: AITask,
        result: dict[str, object] | None,
    ) -> tuple[dict[str, object], list[tuple[str, dict[str, object]]], dict[str, object]]:
        if result is None:
            raise RuntimeError("Successful TestPoint task has no result payload")
        if result.get("batch_id") != str(batch.id) or task.business_id != batch.id:
            raise RuntimeError("TestPoint result batch identifier does not match its task")
        if result.get("context_sha256") != batch.context_sha256:
            raise RuntimeError("TestPoint result context hash does not match its batch")

        collection = result.get("test_point_collection")
        validation = result.get("validation")
        if not isinstance(collection, dict) or not isinstance(validation, dict):
            raise RuntimeError("TestPoint result payload is missing collection or validation")
        if validation.get("passed") is not True or validation.get("result") not in {
            "passed",
            "passed_with_warnings",
        }:
            raise RuntimeError("TestPoint result did not pass content validation")

        module = collection.get("module")
        raw_points = collection.get("points")
        if not isinstance(module, str) or not module.strip():
            raise RuntimeError("TestPoint collection module is invalid")
        if not isinstance(raw_points, list) or not raw_points:
            raise RuntimeError("TestPoint collection contains no points")

        normalized: list[tuple[str, dict[str, object]]] = []
        seen_point_ids: set[str] = set()
        for index, raw_point in enumerate(raw_points, start=1):
            if not isinstance(raw_point, dict):
                raise RuntimeError("TestPoint collection contains an invalid point")
            point_id = raw_point.get("point_id")
            if not isinstance(point_id, str) or not point_id.strip() or len(point_id) > 80:
                raise RuntimeError("TestPoint point_id must contain 1 to 80 characters")
            normalized_point_id = point_id.strip()
            if normalized_point_id in seen_point_ids:
                raise RuntimeError("TestPoint collection contains duplicate point identifiers")
            seen_point_ids.add(normalized_point_id)
            # point_key is an internal batch-scoped identity and must not trust AI output.
            point_key = f"TP-{index:04d}"
            content = dict(raw_point)
            content["point_id"] = normalized_point_id
            content["module"] = module.strip()
            # Fail before any inserts if the JSONB payload contains unsupported values.
            json.loads(_canonical_json(content))
            normalized.append((point_key, content))

        summary: dict[str, object] = {
            "generated_count": len(normalized),
            "context_sha256": batch.context_sha256,
            "validation": {
                "validator_name": validation.get("validator_name"),
                "validator_version": validation.get("validator_version"),
                "result": validation.get("result"),
                "total": validation.get("total"),
                "error_count": validation.get("error_count"),
                "warning_count": validation.get("warning_count"),
                "warnings": validation.get("warnings", []),
                "parameterized_candidates": validation.get("parameterized_candidates", []),
                "metrics": validation.get("metrics", {}),
            },
            "usage": result.get("usage", {}),
            "provider_request_id": result.get("provider_request_id"),
            "finish_reason": result.get("finish_reason"),
            "generation_attempts": result.get("generation_attempts", []),
            "generation_attempt_count": result.get("generation_attempt_count", 1),
            "prompt_version_id": str(batch.prompt_version_id),
            "model_config_id": str(batch.model_config_id),
        }
        json.loads(_canonical_json(summary))
        return collection, normalized, summary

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
            raise RuntimeError("TestPoint generation batch is already terminal")

        now = datetime.now(UTC)
        if outcome in {"succeeded", "partial"}:
            _collection, points, summary = self._successful_payload(batch, task, result)
            for point_key, content in points:
                point_id = uuid4()
                version_id = uuid4()
                session.add(
                    TestPoint(
                        id=point_id,
                        organization_id=batch.organization_id,
                        project_id=batch.project_id,
                        generation_batch_id=batch.id,
                        point_key=point_key,
                        current_version_id=version_id,
                        current_version_no=1,
                        current_content=content,
                        status="active",
                    )
                )
                session.add(
                    TestPointVersion(
                        id=version_id,
                        organization_id=batch.organization_id,
                        project_id=batch.project_id,
                        test_point_id=point_id,
                        version_no=1,
                        content=content,
                        content_sha256=_content_sha256(content),
                        change_source="generated",
                        change_summary=f"Generated by batch {batch.batch_no}",
                        created_by=batch.requested_by,
                    )
                )
            batch.status = outcome
            batch.result_summary = summary
        elif outcome in {"failed", "cancelled"}:
            batch.status = outcome
            batch.result_summary = {
                "error_code": task.error_code
                or ("TASK_CANCELLED" if outcome == "cancelled" else "AI_TASK_EXECUTION_FAILED"),
                "generated_count": 0,
                "context_sha256": batch.context_sha256,
            }
        else:
            raise ValueError(f"Unsupported TestPoint task outcome: {outcome}")

        batch.started_at = batch.started_at or task.started_at
        batch.finished_at = now


class TestPointTaskResultWriterRouter:
    """Composition-root router that keeps G5 and G6 persistence responsibilities separate."""

    def __init__(self) -> None:
        self.requirement_analysis = RequirementAnalysisResultWriter()
        self.test_point_generation = TestPointTaskResultWriter()

    async def on_claim(self, session: AsyncSession, task: AITask) -> None:
        if task.business_type == "test_point_generation":
            await self.test_point_generation.on_claim(session, task)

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
