from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.ai_platform.config_service import provider_secret_aad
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
from app.ai_platform.provider_adapters import ProviderAdapterRegistry, ProviderExecutionError
from app.ai_platform.secrets import SecretDecryptionError, SecretStore
from app.ai_platform.task_service import canonical_request_hash
from app.test_cases.models import (
    TestCaseGenerationBatch,
    TestCaseGenerationItem,
    TestPointSnapshot,
)
from app.test_cases.repository import (
    LockedSourceTestPoint,
    TestCaseGenerationRepository,
)
from app.test_points.service import _sha256
from app.test_points.validator import TestPointContentValidator


@dataclass(frozen=True, slots=True)
class EligibleSourceTestPoint:
    """Validated G6 point with both its database key and AI-authored identifier."""

    test_point_id: UUID
    point_key: str
    point_id: str
    version_id: UUID
    version_no: int
    content_snapshot: dict[str, Any]
    content_sha256: str
    analysis_id: UUID
    module_id: UUID


@dataclass(frozen=True, slots=True)
class RejectedSourceTestPoint:
    test_point_id: UUID
    point_key: str
    reason_code: str
    message: str


@dataclass(frozen=True, slots=True)
class SourceAdmissionResult:
    source_batch_id: UUID
    source_context_sha256: str
    analysis_id: UUID
    document_id: UUID
    document_version_id: UUID
    context_snapshot: dict[str, Any]
    model_config_id: UUID
    eligible: tuple[EligibleSourceTestPoint, ...]
    rejected: tuple[RejectedSourceTestPoint, ...]


class TestCaseGenerationService:
    """Performs read-only, locked G6 source admission for G7 generation."""

    ALLOWED_SOURCE_BATCH_STATUSES = frozenset({"succeeded", "partial"})

    def __init__(
        self,
        repository: TestCaseGenerationRepository,
        validator: TestPointContentValidator | None = None,
        secret_store: SecretStore | None = None,
        adapter_registry: ProviderAdapterRegistry | None = None,
    ) -> None:
        self.repository = repository
        self.validator = validator or TestPointContentValidator()
        self.secret_store = secret_store
        self.adapter_registry = adapter_registry or ProviderAdapterRegistry()

    ENDPOINT_KEY = "test_cases.generation_batches.create"
    IDEMPOTENCY_TTL = timedelta(hours=24)

    async def _existing_generation(
        self,
        *,
        organization_id: UUID,
        actor_user_id: UUID,
        idempotency_key: str,
        request_hash: str,
    ) -> tuple[TestCaseGenerationBatch, AITask] | None:
        session = self.repository.session
        record = await session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.organization_id == organization_id,
                IdempotencyRecord.actor_user_id == actor_user_id,
                IdempotencyRecord.endpoint_key == self.ENDPOINT_KEY,
                IdempotencyRecord.idempotency_key == idempotency_key,
                IdempotencyRecord.expires_at > datetime.now(UTC),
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
        batch = await session.scalar(
            select(TestCaseGenerationBatch).where(
                TestCaseGenerationBatch.id == record.resource_id,
                TestCaseGenerationBatch.organization_id == organization_id,
            )
        )
        if batch is None:
            raise HTTPException(
                status_code=409,
                detail="Idempotent TestCase generation batch is unavailable",
            )
        task = await session.scalar(
            select(AITask).where(
                AITask.id == batch.ai_task_id,
                AITask.organization_id == organization_id,
            )
        )
        if task is None:
            raise HTTPException(
                status_code=409,
                detail="Idempotent TestCase generation task is unavailable",
            )
        return batch, task

    async def _resolve_execution_configuration(
        self,
        *,
        organization_id: UUID,
        model_config_id: UUID,
        generation_profile: str,
    ) -> tuple[AIModelConfig, AIProviderConfig, AIProviderCatalog, PromptTemplate, PromptVersion]:
        """Resolve D13-D15 configuration from the frozen G6 Model Config in this transaction."""
        session = self.repository.session
        row = await session.execute(
            select(AIModelConfig, AIProviderConfig, AIProviderCatalog)
            .join(AIProviderConfig, AIProviderConfig.id == AIModelConfig.provider_config_id)
            .join(AIProviderCatalog, AIProviderCatalog.id == AIProviderConfig.provider_catalog_id)
            .where(
                AIModelConfig.id == model_config_id,
                AIModelConfig.organization_id == organization_id,
                AIModelConfig.is_enabled.is_(True),
                AIProviderConfig.organization_id == organization_id,
                AIProviderConfig.status == "active",
                AIProviderConfig.credential_revoked_at.is_(None),
                AIProviderCatalog.is_enabled.is_(True),
            )
        )
        config = row.one_or_none()
        if config is None:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "G7_MODEL_CONFIGURATION_UNAVAILABLE",
                    "message": "The source G6 model or provider configuration is unavailable",
                },
            )
        model, provider, catalog = config
        if not provider.base_url or not provider.credential_secret_ref:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "G7_PROVIDER_CONFIGURATION_INVALID",
                    "message": "The source provider endpoint or credential reference is missing",
                },
            )
        parsed_base_url = urlsplit(provider.base_url)
        if (
            parsed_base_url.scheme not in {"http", "https"}
            or not parsed_base_url.netloc
            or parsed_base_url.username is not None
            or parsed_base_url.password is not None
        ):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "G7_PROVIDER_BASE_URL_INVALID",
                    "message": "The source provider base URL is invalid",
                },
            )
        try:
            self.adapter_registry.get(catalog.adapter_key)
        except ProviderExecutionError:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "G7_PROVIDER_ADAPTER_UNAVAILABLE",
                    "message": "The source provider adapter is unavailable",
                },
            ) from None
        if self.secret_store is None:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "G7_SECRET_STORE_UNAVAILABLE",
                    "message": "Provider credentials cannot be validated",
                },
            )
        try:
            credentials = json.loads(
                self.secret_store.decrypt(
                    provider.credential_secret_ref,
                    associated_data=provider_secret_aad(organization_id, provider.id),
                )
            )
        except (SecretDecryptionError, ValueError, TypeError):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "G7_PROVIDER_CREDENTIALS_UNAVAILABLE",
                    "message": "The source provider credentials cannot be decrypted",
                },
            ) from None
        api_key = credentials.get("api_key") if isinstance(credentials, dict) else None
        if not isinstance(api_key, str) or not api_key.strip():
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "G7_PROVIDER_CREDENTIALS_INVALID",
                    "message": "The source provider API key is missing",
                },
            )
        # Do not retain or serialize the decrypted credential object.
        del credentials, api_key

        organization_template = await session.scalar(
            select(PromptTemplate).where(
                PromptTemplate.organization_id == organization_id,
                PromptTemplate.code == generation_profile,
                PromptTemplate.business_type == "test_case_generation",
                PromptTemplate.is_enabled.is_(True),
            )
        )
        template = organization_template
        if template is None:
            template = await session.scalar(
                select(PromptTemplate).where(
                    PromptTemplate.organization_id.is_(None),
                    PromptTemplate.code == generation_profile,
                    PromptTemplate.business_type == "test_case_generation",
                    PromptTemplate.is_enabled.is_(True),
                )
            )
        if template is None:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "G7_PROMPT_NOT_CONFIGURED",
                    "message": "No enabled TestCase generation prompt matches generation_profile",
                },
            )
        prompt = await session.scalar(
            select(PromptVersion)
            .where(
                PromptVersion.prompt_template_id == template.id,
                PromptVersion.organization_id == template.organization_id,
            )
            .order_by(PromptVersion.version_no.desc())
            .limit(1)
        )
        if prompt is None:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "G7_PROMPT_VERSION_NOT_CONFIGURED",
                    "message": "The selected TestCase prompt template has no valid version",
                },
            )
        return model, provider, catalog, template, prompt

    async def create_batch(
        self,
        *,
        organization_id: UUID,
        project_id: UUID,
        source_test_point_batch_id: UUID,
        actor_user_id: UUID,
        idempotency_key: str,
        generation_profile: str,
        options: dict[str, object],
    ) -> tuple[TestCaseGenerationBatch, AITask]:
        """Stage the complete G7 creation write set; the caller owns commit/rollback."""
        request_payload = {
            "source_test_point_batch_id": str(source_test_point_batch_id),
            "selection": {"mode": "all_eligible"},
            "generation_profile": generation_profile,
            "options": options,
        }
        request_hash = canonical_request_hash(request_payload)
        replay = await self._existing_generation(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        if replay is not None:
            return replay

        admission = await self.inspect_source(
            organization_id=organization_id,
            project_id=project_id,
            source_test_point_batch_id=source_test_point_batch_id,
        )
        if not admission.eligible:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "NO_ELIGIBLE_TEST_POINTS",
                    "message": "No eligible TestPoints remain after source validation",
                },
            )

        # Recheck after acquiring the source batch lock, matching the G6
        # create_batch idempotency pattern for same-source concurrent requests.
        replay = await self._existing_generation(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        if replay is not None:
            return replay

        model, provider, catalog, template, prompt = await self._resolve_execution_configuration(
            organization_id=organization_id,
            model_config_id=admission.model_config_id,
            generation_profile=generation_profile,
        )

        session = self.repository.session
        now = datetime.now(UTC)
        await session.execute(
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
        idempotency_insert = (
            pg_insert(IdempotencyRecord)
            .values(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                endpoint_key=self.ENDPOINT_KEY,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                response_status=202,
                response_body={
                    "batch_id": str(batch_id),
                    "task_id": str(task_id),
                    "project_id": str(project_id),
                    "status": "queued",
                },
                resource_type="test_case_generation_batch",
                resource_id=batch_id,
                expires_at=now + self.IDEMPOTENCY_TTL,
            )
            .on_conflict_do_nothing(
                index_elements=[
                    IdempotencyRecord.organization_id,
                    IdempotencyRecord.actor_user_id,
                    IdempotencyRecord.endpoint_key,
                    IdempotencyRecord.idempotency_key,
                ]
            )
            .returning(IdempotencyRecord.id)
        )
        claimed_id = await session.scalar(idempotency_insert)
        if claimed_id is None:
            replay = await self._existing_generation(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
            )
            if replay is not None:
                return replay
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "IDEMPOTENCY_CLAIM_CONFLICT",
                    "message": "The idempotency key is being processed by another request",
                },
            )

        allocated_no = await self.repository.allocate_batch_no(
            organization_id=organization_id,
            project_id=project_id,
            source_test_point_batch_id=source_test_point_batch_id,
        )
        if allocated_no is None:
            raise HTTPException(
                status_code=404,
                detail="Source TestPoint generation batch not found",
            )

        snapshot_ids = {source.test_point_id: uuid4() for source in admission.eligible}
        source_snapshots = [
            {
                "snapshot_id": str(snapshot_ids[source.test_point_id]),
                "source_test_point_id": str(source.test_point_id),
                "source_test_point_version_id": str(source.version_id),
                "point_key": source.point_key,
                "content_sha256": source.content_sha256,
            }
            for source in admission.eligible
        ]
        frozen_execution_snapshot: dict[str, object] = {
            "model_config_id": str(model.id),
            "model_code": model.model_code,
            "model_parameters": deepcopy(model.parameters or {}),
            "model_capabilities": deepcopy(model.capabilities or {}),
            "provider_config_id": str(provider.id),
            "provider_adapter_key": catalog.adapter_key,
            "provider_base_url": provider.base_url,
            "prompt_template_id": str(template.id),
            "prompt_code": template.code,
            "prompt_business_type": template.business_type,
            "prompt_version_id": str(prompt.id),
            "prompt_version_no": prompt.version_no,
            "prompt_text": prompt.template_text,
            "prompt_variables_schema": deepcopy(prompt.variables_schema or {}),
            "prompt_output_schema": deepcopy(prompt.output_schema or {}),
            "business_type": "test_case_generation",
            "project_id": str(project_id),
            "source_test_point_batch_id": str(source_test_point_batch_id),
            "source_analysis_id": str(admission.analysis_id),
            "source_document_id": str(admission.document_id),
            "source_document_version_id": str(admission.document_version_id),
            "source_context_sha256": admission.source_context_sha256,
            "context_snapshot": deepcopy(admission.context_snapshot),
            "context_sha256": admission.source_context_sha256,
            "batch_id": str(batch_id),
            "analysis_id": str(admission.analysis_id),
            "generation_profile": generation_profile,
            "options": deepcopy(options),
            "source_snapshots": source_snapshots,
        }
        task = AITask(
            id=task_id,
            organization_id=organization_id,
            project_id=project_id,
            task_type="test_case_generation",
            status="queued",
            idempotency_key=idempotency_key,
            business_type="test_case_generation",
            business_id=batch_id,
            model_config_id=model.id,
            prompt_version_id=prompt.id,
            execution_snapshot=frozen_execution_snapshot,
            created_by=actor_user_id,
        )
        session.add(task)
        await session.flush()

        batch = TestCaseGenerationBatch(
            id=batch_id,
            organization_id=organization_id,
            project_id=project_id,
            document_id=admission.document_id,
            document_version_id=admission.document_version_id,
            analysis_id=admission.analysis_id,
            source_test_point_batch_id=source_test_point_batch_id,
            ai_task_id=task_id,
            batch_no=allocated_no,
            status="queued",
            prompt_version_id=prompt.id,
            model_config_id=model.id,
            requested_by=actor_user_id,
        )
        session.add(batch)
        await session.flush()

        snapshots = await self.create_snapshots(
            test_case_generation_batch=batch,
            admission=admission,
            snapshot_ids=snapshot_ids,
        )
        items = [
            TestCaseGenerationItem(
                organization_id=organization_id,
                project_id=project_id,
                test_case_generation_batch_id=batch_id,
                test_point_snapshot_id=snapshot.id,
                status="queued",
                generated_count=0,
                validation_summary={},
            )
            for snapshot in snapshots
        ]
        session.add_all(items)
        await session.flush()

        task.progress_total = len(items)
        session.add_all(
            [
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
                    payload={
                        "status": "queued",
                        "business_type": "test_case_generation",
                        "batch_id": str(batch_id),
                        "item_count": len(items),
                    },
                ),
            ]
        )
        await session.flush()
        return batch, task

    async def inspect_source(
        self,
        *,
        organization_id: UUID,
        project_id: UUID,
        source_test_point_batch_id: UUID,
    ) -> SourceAdmissionResult:
        """Lock the source chain and return eligible points plus explicit exclusions.

        The caller owns the transaction. It must keep that transaction open until
        the eventual immutable TestPointSnapshot rows have been inserted.
        """
        batch = await self.repository.lock_source_batch(
            organization_id=organization_id,
            project_id=project_id,
            source_test_point_batch_id=source_test_point_batch_id,
        )
        if batch is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "SOURCE_TEST_POINT_BATCH_NOT_FOUND",
                    "message": "Source TestPoint generation batch was not found in this project",
                },
            )
        if batch.status not in self.ALLOWED_SOURCE_BATCH_STATUSES:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "SOURCE_TEST_POINT_BATCH_NOT_READY",
                    "message": "Only succeeded or partial TestPoint batches can be used",
                    "source_status": batch.status,
                },
            )
        if not self.repository.verify_source_context(batch):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "SOURCE_CONTEXT_INTEGRITY_FAILED",
                    "message": "The immutable source context snapshot failed its SHA-256 check",
                },
            )

        context_snapshot: Any = batch.context_snapshot
        business_rules = context_snapshot.get("business_rules")
        if not isinstance(business_rules, list):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "SOURCE_CONTEXT_INVALID",
                    "message": "The frozen source context does not contain business_rules",
                },
            )

        locked_points = await self.repository.lock_source_test_points(
            organization_id=organization_id,
            project_id=project_id,
            source_test_point_batch_id=source_test_point_batch_id,
        )
        eligible: list[EligibleSourceTestPoint] = []
        rejected: list[RejectedSourceTestPoint] = []
        seen_ai_point_ids: set[str] = set()

        for source in locked_points:
            decision = self._inspect_point(
                source=source,
                source_analysis_id=batch.analysis_id,
                context_snapshot=context_snapshot,
                seen_ai_point_ids=seen_ai_point_ids,
            )
            if isinstance(decision, EligibleSourceTestPoint):
                eligible.append(decision)
            else:
                rejected.append(decision)

        return SourceAdmissionResult(
            source_batch_id=batch.id,
            source_context_sha256=batch.context_sha256,
            analysis_id=batch.analysis_id,
            document_id=batch.document_id,
            document_version_id=batch.document_version_id,
            context_snapshot=deepcopy(batch.context_snapshot),
            model_config_id=batch.model_config_id,
            eligible=tuple(eligible),
            rejected=tuple(rejected),
        )

    def _inspect_point(
        self,
        *,
        source: LockedSourceTestPoint,
        source_analysis_id: UUID,
        context_snapshot: dict[str, Any],
        seen_ai_point_ids: set[str],
    ) -> EligibleSourceTestPoint | RejectedSourceTestPoint:
        point = source.point

        def reject(code: str, message: str) -> RejectedSourceTestPoint:
            return RejectedSourceTestPoint(
                test_point_id=point.id,
                point_key=point.point_key,
                reason_code=code,
                message=message,
            )

        if point.analysis_id != source_analysis_id:
            return reject(
                "SOURCE_ANALYSIS_MISMATCH", "The TestPoint analysis does not match its source batch"
            )
        if point.analysis_id is None or point.module_id is None:
            return reject(
                "SOURCE_MODULE_MISSING", "The TestPoint has no authoritative module assignment"
            )
        if point.status != "active":
            return reject("TEST_POINT_NOT_ACTIVE", "Only active TestPoints are eligible")
        version = source.current_version
        if version is None:
            return reject(
                "CURRENT_VERSION_MISSING",
                "The TestPoint current_version_id does not resolve in this project",
            )
        if version.test_point_id != point.id:
            return reject(
                "CURRENT_VERSION_OWNERSHIP_MISMATCH",
                "The current version does not belong to this TestPoint",
            )
        if version.version_no != point.current_version_no:
            return reject(
                "CURRENT_VERSION_NUMBER_MISMATCH",
                "The current version number does not match the TestPoint projection",
            )
        if version.content != point.current_content:
            return reject(
                "CURRENT_CONTENT_MISMATCH",
                "The current content projection differs from the immutable version content",
            )
        if _sha256(version.content) != version.content_sha256:
            return reject(
                "CURRENT_VERSION_HASH_MISMATCH",
                "The immutable current version content failed its SHA-256 check",
            )

        content = version.content
        if not isinstance(content, dict):
            return reject(
                "CURRENT_VERSION_CONTENT_INVALID",
                "The current TestPoint version content is not an object",
            )
        ai_point_id = content.get("point_id")
        if not isinstance(ai_point_id, str) or not ai_point_id.strip():
            return reject("AI_POINT_ID_MISSING", "The G6 AI point_id is missing")
        if ai_point_id in seen_ai_point_ids:
            return reject("DUPLICATE_AI_POINT_ID", "The G6 AI point_id is duplicated")
        ai_point_id = ai_point_id.strip()
        seen_ai_point_ids.add(ai_point_id)

        source_point = {key: value for key, value in content.items() if key != "module"}
        source_module = content.get("module")
        validation = self.validator.validate(
            {
                "module": source_module if isinstance(source_module, str) else "source",
                "points": [source_point],
            },
            context_snapshot,
        )
        if validation.get("passed") is not True:
            errors = validation.get("errors")
            first_error = errors[0] if isinstance(errors, list) and errors else {}
            raw_code = first_error.get("code") if isinstance(first_error, dict) else None
            raw_message = first_error.get("message") if isinstance(first_error, dict) else None
            code = raw_code if isinstance(raw_code, str) else "TEST_POINT_VALIDATION_FAILED"
            message = (
                raw_message
                if isinstance(raw_message, str)
                else "The TestPoint failed the frozen G6 content validator"
            )
            return reject(code, message)

        return EligibleSourceTestPoint(
            test_point_id=point.id,
            point_key=point.point_key,
            point_id=ai_point_id,
            version_id=version.id,
            version_no=version.version_no,
            content_snapshot=content,
            content_sha256=version.content_sha256,
            analysis_id=point.analysis_id,
            module_id=point.module_id,
        )

    async def create_snapshots(
        self,
        *,
        test_case_generation_batch: TestCaseGenerationBatch,
        admission: SourceAdmissionResult,
        snapshot_ids: dict[UUID, UUID] | None = None,
    ) -> list[TestPointSnapshot]:
        """Create all eligible immutable snapshots inside the caller's transaction.

        Source locks acquired by inspect_source must still be held. The method
        flushes but never commits; the caller commits or rolls back the entire
        Batch + Snapshot + subsequent Item / Task / Outbox write set atomically.
        """
        if test_case_generation_batch.source_test_point_batch_id != admission.source_batch_id:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "SOURCE_BATCH_BINDING_MISMATCH",
                    "message": "The G7 batch does not reference the admitted G6 source batch",
                },
            )
        if not admission.eligible:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "NO_ELIGIBLE_TEST_POINTS",
                    "message": "No eligible TestPoints remain after source validation",
                },
            )
        for source in admission.eligible:
            if _sha256(source.content_snapshot) != source.content_sha256:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "SOURCE_SNAPSHOT_HASH_MISMATCH",
                        "message": "An admitted source content snapshot no longer matches its hash",
                        "test_point_id": str(source.test_point_id),
                    },
                )
        # Defensive deep copies prevent accidental in-memory mutation from
        # leaking into the JSONB payload before the transaction is flushed.
        stable_sources = [
            EligibleSourceTestPoint(
                test_point_id=source.test_point_id,
                point_key=source.point_key,
                point_id=source.point_id,
                version_id=source.version_id,
                version_no=source.version_no,
                content_snapshot=deepcopy(source.content_snapshot),
                content_sha256=source.content_sha256,
                analysis_id=source.analysis_id,
                module_id=source.module_id,
            )
            for source in admission.eligible
        ]
        if snapshot_ids is None:
            snapshot_ids = {source.test_point_id: uuid4() for source in stable_sources}
        return await self.repository.create_source_snapshots(
            test_case_generation_batch=test_case_generation_batch,
            eligible_points=stable_sources,
            snapshot_ids=snapshot_ids,
        )
