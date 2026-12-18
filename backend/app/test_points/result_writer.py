from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.execution import (
    RequirementAnalysisResultWriter,
)
from app.ai_platform.models import AITask
from app.requirements.models import RequirementAnalysisModule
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
        modules_by_id: dict[str, RequirementAnalysisModule],
    ) -> tuple[dict[str, object], list[tuple[str, UUID, dict[str, object]]], dict[str, object]]:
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
        if set(collection) != {"points"}:
            raise RuntimeError("TestPoint collection contains unsupported fields")
        raw_points = collection.get("points")
        if not isinstance(raw_points, list) or not raw_points:
            raise RuntimeError("TestPoint collection contains no points")

        context = batch.context_snapshot
        if not isinstance(context, dict) or context.get("analysis_id") != str(batch.analysis_id):
            raise RuntimeError("TestPoint batch frozen context analysis does not match its batch")
        analysis_result = context.get("analysis_result")
        if not isinstance(analysis_result, dict):
            raise RuntimeError("TestPoint batch frozen context has no analysis result")
        raw_modules = analysis_result.get("modules")
        if not isinstance(raw_modules, list) or not raw_modules:
            raise RuntimeError("TestPoint batch frozen context has no analysis modules")

        frozen_modules: dict[str, tuple[str, str]] = {}
        seen_module_keys: set[str] = set()
        for raw_module in raw_modules:
            if not isinstance(raw_module, dict):
                raise RuntimeError("TestPoint frozen context contains an invalid module")
            module_id, module_key, module_name = (
                raw_module.get("module_id"),
                raw_module.get("module_key"),
                raw_module.get("module_name"),
            )
            if (
                not isinstance(module_id, str)
                or not module_id.strip()
                or not isinstance(module_key, str)
                or not module_key.strip()
                or not isinstance(module_name, str)
                or not module_name.strip()
            ):
                raise RuntimeError(
                    "TestPoint frozen module requires module_id, module_key and module_name"
                )
            normalized_id, normalized_key = module_id.strip(), module_key.strip()
            if normalized_id in frozen_modules or normalized_key in seen_module_keys:
                raise RuntimeError("TestPoint frozen context contains duplicate modules")
            database_module = modules_by_id.get(normalized_id)
            if database_module is None:
                raise RuntimeError("TestPoint module does not belong to the batch analysis")
            if (
                database_module.analysis_id != batch.analysis_id
                or database_module.organization_id != batch.organization_id
                or database_module.project_id != batch.project_id
                or database_module.module_key != normalized_key
                or database_module.module_name != module_name.strip()
            ):
                raise RuntimeError("TestPoint frozen module does not match its database record")
            frozen_modules[normalized_id] = (normalized_key, module_name.strip())
            seen_module_keys.add(normalized_key)

        raw_rules = context.get("business_rules")
        if not isinstance(raw_rules, list) or not raw_rules:
            raise RuntimeError("TestPoint batch frozen context has no business rules")
        rules_by_id: dict[str, tuple[str, UUID, str]] = {}
        for raw_rule in raw_rules:
            if not isinstance(raw_rule, dict):
                raise RuntimeError("TestPoint frozen context contains an invalid business rule")
            rule_id, rule_text = raw_rule.get("rule_id"), raw_rule.get("rule_text")
            module_id, module_key = raw_rule.get("module_id"), raw_rule.get("module_key")
            status = raw_rule.get("status", "confirmed")
            if (
                not isinstance(rule_id, str)
                or not rule_id.strip()
                or not isinstance(rule_text, str)
                or not rule_text.strip()
                or not isinstance(module_id, str)
                or not module_id.strip()
                or not isinstance(module_key, str)
                or not module_key.strip()
            ):
                raise RuntimeError(
                    "TestPoint source rule requires rule_id, rule_text and module ownership"
                )
            if status == "needs_confirmation":
                continue
            if status != "confirmed":
                raise RuntimeError("TestPoint source rule has an invalid confirmation status")
            normalized_rule_id, normalized_module_id = rule_id.strip(), module_id.strip()
            module = frozen_modules.get(normalized_module_id)
            if module is None or module[0] != module_key.strip():
                raise RuntimeError("TestPoint source rule references an invalid analysis module")
            if normalized_rule_id in rules_by_id:
                raise RuntimeError(
                    "TestPoint frozen context contains duplicate source rule identifiers"
                )
            rules_by_id[normalized_rule_id] = (
                rule_text.strip(),
                modules_by_id[normalized_module_id].id,
                module[1],
            )

        normalized: list[tuple[str, UUID, dict[str, object]]] = []
        seen_point_ids: set[str] = set()
        allowed_point_fields = {
            "point_id",
            "requirement_id",
            "category",
            "title",
            "test_objective",
            "coverage_description",
            "priority",
            "source_rule",
        }
        for index, raw_point in enumerate(raw_points, start=1):
            if not isinstance(raw_point, dict) or set(raw_point) != allowed_point_fields:
                raise RuntimeError("TestPoint contains unsupported or missing point fields")
            point_id = raw_point.get("point_id")
            requirement_id = raw_point.get("requirement_id")
            source_rule = raw_point.get("source_rule")
            if not isinstance(point_id, str) or not point_id.strip() or len(point_id) > 80:
                raise RuntimeError("TestPoint point_id must contain 1 to 80 characters")
            normalized_point_id = point_id.strip()
            if normalized_point_id in seen_point_ids:
                raise RuntimeError("TestPoint collection contains duplicate point identifiers")
            seen_point_ids.add(normalized_point_id)
            if not isinstance(requirement_id, str) or not requirement_id.strip():
                raise RuntimeError("TestPoint requirement_id must be a non-empty string")
            source = rules_by_id.get(requirement_id.strip())
            if source is None:
                raise RuntimeError(
                    "TestPoint references an unknown or unconfirmed source requirement"
                )
            source_text, module_id, module_name = source
            if source_rule != source_text:
                raise RuntimeError(\n                    "TestPoint source_rule does not match its frozen source requirement"\n                )
            content = dict(raw_point)
            content["point_id"] = normalized_point_id
            content["module"] = module_name
            json.loads(_canonical_json(content))
            normalized.append((f"TP-{index:04d}", module_id, content))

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
            module_result = await session.scalars(
                select(RequirementAnalysisModule).where(
                    RequirementAnalysisModule.analysis_id == batch.analysis_id,
                    RequirementAnalysisModule.organization_id == batch.organization_id,
                    RequirementAnalysisModule.project_id == batch.project_id,
                )
            )
            modules_by_id = {str(module.id): module for module in module_result}
            _collection, points, summary = self._successful_payload(
                batch, task, result, modules_by_id
            )
            for point_key, module_id, content in points:
                point_id = uuid4()
                version_id = uuid4()
                session.add(
                    TestPoint(
                        id=point_id,
                        organization_id=batch.organization_id,
                        project_id=batch.project_id,
                        generation_batch_id=batch.id,
                        analysis_id=batch.analysis_id,
                        module_id=module_id,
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
