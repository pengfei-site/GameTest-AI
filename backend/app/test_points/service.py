from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.models import (
    AIModelConfig,
    AIProviderCatalog,
    AIProviderConfig,
    AITask,
    AITaskEvent,
    IdempotencyRecord,
    OutboxEvent,
    PromptTemplate,
    PromptVersion,
)
from app.requirements.analysis_schema_v2 import (
    REQUIREMENT_ANALYSIS_SCHEMA_VERSION,
    RequirementAnalysisV2Payload,
    validate_requirement_analysis_v2_evidence,
)
from app.requirements.models import (
    QuestionResolutionEvent,
    RequirementAnalysis,
    RequirementDocumentVersion,
    RequirementQuestion,
)
from app.test_points.models import TestPointGenerationBatch


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


class TestPointGenerationService:
    """Builds immutable effective context and atomically creates a gated generation batch."""

    ENDPOINT_KEY = "test_points.generation_batches.create"
    CONTEXT_SCHEMA_VERSION = "2.0"

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _idempotent_result(
        self,
        *,
        organization_id: UUID,
        actor_user_id: UUID,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> tuple[TestPointGenerationBatch, AITask] | None:
        record = await self.session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.organization_id == organization_id,
                IdempotencyRecord.actor_user_id == actor_user_id,
                IdempotencyRecord.endpoint_key == self.ENDPOINT_KEY,
                IdempotencyRecord.idempotency_key == idempotency_key,
                IdempotencyRecord.expires_at > now,
            )
        )
        if record is None:
            return None
        if record.request_hash != request_hash:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "IDEMPOTENCY_KEY_REUSED",
                    "message": "Idempotency key was used with a different request",
                },
            )
        batch = await self.session.scalar(
            select(TestPointGenerationBatch).where(
                TestPointGenerationBatch.id == record.resource_id,
                TestPointGenerationBatch.organization_id == organization_id,
            )
        )
        if batch is None:
            raise HTTPException(
                status_code=409,
                detail="Idempotent TestPoint generation batch is unavailable",
            )
        task = await self.session.scalar(
            select(AITask).where(
                AITask.id == batch.ai_task_id,
                AITask.organization_id == organization_id,
            )
        )
        if task is None:
            raise HTTPException(
                status_code=409,
                detail="Idempotent TestPoint generation task is unavailable",
            )
        return batch, task

    async def _effective_context(
        self,
        *,
        organization_id: UUID,
        project_id: UUID,
        analysis: RequirementAnalysis,
    ) -> dict[str, object]:
        questions_result = await self.session.execute(
            select(RequirementQuestion)
            .where(
                RequirementQuestion.analysis_id == analysis.id,
                RequirementQuestion.organization_id == organization_id,
                RequirementQuestion.project_id == project_id,
            )
            .order_by(RequirementQuestion.question_no)
        )
        questions = list(questions_result.scalars())
        events_result = await self.session.execute(
            select(QuestionResolutionEvent)
            .where(
                QuestionResolutionEvent.analysis_id == analysis.id,
                QuestionResolutionEvent.organization_id == organization_id,
                QuestionResolutionEvent.project_id == project_id,
            )
            .order_by(QuestionResolutionEvent.revision_no)
        )
        latest_events: dict[UUID, QuestionResolutionEvent] = {}
        for event in events_result.scalars():
            latest_events[event.question_id] = event

        pending = [
            question
            for question in questions
            if latest_events.get(question.id) is None
            or latest_events[question.id].action == "reopened"
        ]
        if pending:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "UNRESOLVED_QUESTIONS",
                    "message": (
                        "All clarification questions must be resolved before TestPoint generation"
                    ),
                    "analysis_id": str(analysis.id),
                    "unresolved_count": len(pending),
                    "question_ids": [str(question.id) for question in pending],
                },
            )

        analysis_schema_version = analysis.analysis_schema_version
        if analysis_schema_version != REQUIREMENT_ANALYSIS_SCHEMA_VERSION:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "ANALYSIS_SCHEMA_NOT_SUPPORTED_FOR_TEST_POINT_GENERATION",
                    "message": (
                        "The requirement analysis schema version is not supported "
                        "for TestPoint generation"
                    ),
                    "analysis_id": str(analysis.id),
                    "analysis_schema_version": analysis_schema_version,
                },
            )

        version = await self.session.scalar(
            select(RequirementDocumentVersion).where(
                RequirementDocumentVersion.id == analysis.document_version_id,
                RequirementDocumentVersion.requirement_document_id
                == analysis.requirement_document_id,
                RequirementDocumentVersion.organization_id == organization_id,
                RequirementDocumentVersion.project_id == project_id,
                RequirementDocumentVersion.parse_status == "succeeded",
            )
        )
        if version is None:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "ANALYSIS_SOURCE_UNAVAILABLE",
                    "message": "The source requirement version is unavailable",
                },
            )

        analysis_result = analysis.analysis_result
        question_payload = [
            {
                "question_id": question.question_key,
                "question_text": question.question_text,
                "question_type": question.question_type,
                "related_rule_ids": question.related_rule_ids,
                "source_text": question.source_text,
                "impact": question.impact,
                "suggested_resolution": question.suggested_resolution,
            }
            for question in questions
        ]
        try:
            payload = RequirementAnalysisV2Payload.model_validate(
                {"analysis_result": analysis_result, "questions": question_payload}
            )
            validate_requirement_analysis_v2_evidence(payload, version.extracted_text)
        except (ValidationError, ValueError, TypeError) as exc:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "REQUIREMENT_RULES_UNAVAILABLE",
                    "message": (
                        "The V2 requirement analysis does not satisfy the "
                        "TestPoint generation rule contract"
                    ),
                    "analysis_id": str(analysis.id),
                    "analysis_schema_version": analysis_schema_version,
                    "reason": str(exc),
                },
            ) from exc

        confirmed_rules = [
            rule.model_dump()
            for rule in payload.analysis_result.business_rules
            if rule.status == "confirmed"
        ]
        if not confirmed_rules:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "REQUIREMENT_RULES_UNAVAILABLE",
                    "message": (
                        "At least one evidence-backed confirmed business rule "
                        "is required for TestPoint generation"
                    ),
                    "analysis_id": str(analysis.id),
                    "analysis_schema_version": analysis_schema_version,
                },
            )

        confirmed_rule_ids = [rule["rule_id"] for rule in confirmed_rules]
        effective_analysis_result = payload.analysis_result.model_dump()
        effective_analysis_result["business_rules"] = confirmed_rules
        resolved_questions: list[dict[str, object]] = []
        for question in questions:
            event = latest_events[question.id]
            if event.action not in {"resolved", "revised"} or not event.resolution_text:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "UNRESOLVED_QUESTIONS",
                        "message": (
                            "All clarification questions must be resolved "
                            "before TestPoint generation"
                        ),
                        "analysis_id": str(analysis.id),
                        "unresolved_count": 1,
                        "question_ids": [str(question.id)],
                    },
                )
            resolved_questions.append(
                {
                    "question_id": str(question.id),
                    "question_key": question.question_key,
                    "question_text": question.question_text,
                    "resolution_event_id": str(event.id),
                    "resolution_revision": event.revision_no,
                    "resolution_text": event.resolution_text,
                }
            )

        return {
            "context_schema_version": self.CONTEXT_SCHEMA_VERSION,
            "analysis_id": str(analysis.id),
            "analysis_revision_no": analysis.revision_no,
            "analysis_schema_version": analysis_schema_version,
            "analysis_sha256": analysis.analysis_sha256,
            "document_id": str(analysis.requirement_document_id),
            "document_version_id": str(version.id),
            "document_version_sha256": version.content_sha256,
            "clarification_revision": analysis.clarification_revision,
            "analysis_result": effective_analysis_result,
            "business_rules": confirmed_rules,
            "confirmed_rule_ids": confirmed_rule_ids,
            "resolved_questions": resolved_questions,
        }

    async def _execution_configuration(
        self,
        *,
        organization_id: UUID,
        analysis: RequirementAnalysis,
        generation_profile: str,
    ) -> tuple[AIModelConfig, AIProviderConfig, AIProviderCatalog, PromptTemplate, PromptVersion]:
        if analysis.model_config_id is None:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "ANALYSIS_EXECUTION_CONFIG_UNAVAILABLE",
                    "message": "The source analysis has no model configuration",
                },
            )
        model_row = await self.session.execute(
            select(AIModelConfig, AIProviderConfig, AIProviderCatalog)
            .join(AIProviderConfig, AIProviderConfig.id == AIModelConfig.provider_config_id)
            .join(AIProviderCatalog, AIProviderCatalog.id == AIProviderConfig.provider_catalog_id)
            .where(
                AIModelConfig.id == analysis.model_config_id,
                AIModelConfig.organization_id == organization_id,
                AIModelConfig.is_enabled.is_(True),
                AIProviderConfig.organization_id == organization_id,
                AIProviderConfig.status == "active",
                AIProviderConfig.credential_revoked_at.is_(None),
                AIProviderCatalog.is_enabled.is_(True),
            )
        )
        model_tuple = model_row.one_or_none()
        if model_tuple is None:
            raise HTTPException(
                status_code=422,
                detail="The model configuration used by the source analysis is no longer enabled",
            )
        model, provider, catalog = model_tuple
        if not provider.base_url or not provider.credential_secret_ref:
            raise HTTPException(
                status_code=422,
                detail="Provider endpoint and encrypted credentials must be configured",
            )

        prompt_row = await self.session.execute(
            select(PromptTemplate, PromptVersion)
            .join(PromptVersion, PromptVersion.prompt_template_id == PromptTemplate.id)
            .where(
                PromptTemplate.code == generation_profile,
                PromptTemplate.business_type == "test_point_generation",
                PromptTemplate.is_enabled.is_(True),
                or_(
                    PromptTemplate.organization_id == organization_id,
                    PromptTemplate.organization_id.is_(None),
                ),
            )
            .order_by(
                PromptTemplate.organization_id.is_(None),
                PromptVersion.version_no.desc(),
            )
            .limit(1)
        )
        prompt_tuple = prompt_row.one_or_none()
        if prompt_tuple is None:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "TEST_POINT_PROMPT_NOT_CONFIGURED",
                    "message": (
                        "No enabled TestPoint generation prompt matches "
                        "the requested generation_profile"
                    ),
                },
            )
        template, prompt = prompt_tuple
        return model, provider, catalog, template, prompt

    async def create_batch(
        self,
        *,
        organization_id: UUID,
        project_id: UUID,
        analysis_id: UUID,
        actor_user_id: UUID,
        idempotency_key: str,
        expected_clarification_revision: int,
        generation_profile: str = "default",
        options: dict[str, object] | None = None,
    ) -> tuple[TestPointGenerationBatch, AITask]:
        now = datetime.now(UTC)
        normalized_options = options or {}
        request_payload = {
            "analysis_id": str(analysis_id),
            "expected_clarification_revision": expected_clarification_revision,
            "generation_profile": generation_profile,
            "options": normalized_options,
        }
        request_hash = _sha256(request_payload)

        replay = await self._idempotent_result(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            now=now,
        )
        if replay is not None:
            return replay

        analysis_result = await self.session.execute(
            select(RequirementAnalysis)
            .where(
                RequirementAnalysis.id == analysis_id,
                RequirementAnalysis.organization_id == organization_id,
                RequirementAnalysis.project_id == project_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        analysis = analysis_result.scalar_one_or_none()
        if analysis is None:
            raise HTTPException(status_code=404, detail="Requirement analysis not found")
        if analysis.status != "succeeded":
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "ANALYSIS_NOT_READY",
                    "message": "Only a succeeded requirement analysis can generate TestPoints",
                },
            )
        if analysis.clarification_revision != expected_clarification_revision:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CLARIFICATION_REVISION_CONFLICT",
                    "message": "Clarification revision changed; refresh and retry",
                },
            )

        # Recheck idempotency after acquiring the same Analysis lock used by clarification writes.
        replay = await self._idempotent_result(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            now=now,
        )
        if replay is not None:
            return replay

        context_snapshot = await self._effective_context(
            organization_id=organization_id,
            project_id=project_id,
            analysis=analysis,
        )
        context_sha256 = _sha256(context_snapshot)
        model, provider, catalog, template, prompt = await self._execution_configuration(
            organization_id=organization_id,
            analysis=analysis,
            generation_profile=generation_profile,
        )
        batch_no = int(
            await self.session.scalar(
                select(func.coalesce(func.max(TestPointGenerationBatch.batch_no), 0) + 1).where(
                    TestPointGenerationBatch.analysis_id == analysis.id
                )
            )
            or 1
        )

        # Expired idempotency rows are replaced only after all P0 gate checks pass.
        await self.session.execute(
            delete(IdempotencyRecord).where(
                IdempotencyRecord.organization_id == organization_id,
                IdempotencyRecord.actor_user_id == actor_user_id,
                IdempotencyRecord.endpoint_key == self.ENDPOINT_KEY,
                IdempotencyRecord.idempotency_key == idempotency_key,
                IdempotencyRecord.expires_at <= now,
            )
        )

        batch_id = uuid4()
        task_id = uuid4()
        batch = TestPointGenerationBatch(
            id=batch_id,
            organization_id=organization_id,
            project_id=project_id,
            document_id=analysis.requirement_document_id,
            document_version_id=analysis.document_version_id,
            analysis_id=analysis.id,
            ai_task_id=task_id,
            batch_no=batch_no,
            status="queued",
            clarification_revision=analysis.clarification_revision,
            context_schema_version=self.CONTEXT_SCHEMA_VERSION,
            context_snapshot=context_snapshot,
            context_sha256=context_sha256,
            prompt_version_id=prompt.id,
            model_config_id=model.id,
            requested_by=actor_user_id,
        )
        execution_snapshot: dict[str, object] = {
            "business_type": "test_point_generation",
            "batch_id": str(batch_id),
            "analysis_id": str(analysis.id),
            "document_version_id": str(analysis.document_version_id),
            "clarification_revision": analysis.clarification_revision,
            "context_schema_version": self.CONTEXT_SCHEMA_VERSION,
            "context_snapshot": context_snapshot,
            "context_sha256": context_sha256,
            "generation_profile": generation_profile,
            "options": normalized_options,
            "provider_config_id": str(provider.id),
            "provider_adapter_key": catalog.adapter_key,
            "provider_base_url": provider.base_url,
            "model_config_id": str(model.id),
            "model_code": model.model_code,
            "model_parameters": dict(model.parameters or {}),
            "model_capabilities": dict(model.capabilities or {}),
            "prompt_template_id": str(template.id),
            "prompt_code": template.code,
            "prompt_version_id": str(prompt.id),
            "prompt_version_no": prompt.version_no,
            "prompt_text": prompt.template_text,
            "prompt_variables_schema": dict(prompt.variables_schema or {}),
            "prompt_output_schema": dict(prompt.output_schema or {}),
        }
        task = AITask(
            id=task_id,
            organization_id=organization_id,
            project_id=project_id,
            task_type="test_point_generation",
            status="queued",
            idempotency_key=idempotency_key,
            business_type="test_point_generation",
            business_id=batch_id,
            model_config_id=model.id,
            prompt_version_id=prompt.id,
            execution_snapshot=execution_snapshot,
            created_by=actor_user_id,
        )
        response_body = {
            "batch_id": str(batch_id),
            "task_id": str(task_id),
            "status": "queued",
            "clarification_revision": analysis.clarification_revision,
            "context_sha256": context_sha256,
        }
        self.session.add_all(
            [
                batch,
                task,
                IdempotencyRecord(
                    organization_id=organization_id,
                    actor_user_id=actor_user_id,
                    endpoint_key=self.ENDPOINT_KEY,
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                    response_status=202,
                    response_body=response_body,
                    resource_type="test_point_generation_batch",
                    resource_id=batch_id,
                    expires_at=now + timedelta(hours=24),
                ),
                OutboxEvent(
                    organization_id=organization_id,
                    task_id=task_id,
                    event_type="task.queued",
                    payload={"task_id": str(task_id)},
                    status="pending",
                ),
                AITaskEvent(
                    task_id=task_id,
                    sequence_no=1,
                    event_type="task.queued",
                    payload={"status": "queued", "business_type": "test_point_generation"},
                ),
            ]
        )
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            replay = await self._idempotent_result(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                now=datetime.now(UTC),
            )
            if replay is not None:
                return replay
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "TEST_POINT_GENERATION_CONFLICT",
                    "message": "TestPoint generation conflicted with another request",
                },
            ) from exc

        await self.session.refresh(batch)
        await self.session.refresh(task)
        return batch, task
