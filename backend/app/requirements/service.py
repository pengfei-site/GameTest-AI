import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.models import (
    AIModelConfig,
    AIProviderCatalog,
    AIProviderConfig,
    AITask,
    PromptTemplate,
    PromptVersion,
)
from app.ai_platform.task_service import AITaskService, canonical_request_hash
from app.files.models import StoredFile
from app.projects.models import Project
from app.requirements.analysis_schema_v1 import RequirementAnalysisV1Payload
from app.requirements.analysis_schema_v2 import (
    RequirementAnalysisV2Payload,
    validate_requirement_analysis_v2_evidence,
)
from app.requirements.analysis_validator_v1 import RequirementAnalysisV1BusinessValidator
from app.requirements.contracts import (
    REQUIREMENT_ANALYSIS_CONTRACT_ENABLED,
    validate_requirement_analysis_identity,
)
from app.requirements.models import (
    QuestionResolutionEvent,
    RequirementAnalysis,
    RequirementDocument,
    RequirementDocumentVersion,
    RequirementQuestion,
)
from app.requirements.prompt_v1 import (
    PROMPT_VARIABLES_SCHEMA_V1,
    REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1,
    SYSTEM_PROMPT_V1,
    SYSTEM_PROMPT_VERSION_V1,
    USER_PROMPT_TEMPLATE_V1,
    USER_PROMPT_VERSION_V1,
    prompt_output_schema_v1,
    serialize_requirement_context_v1,
)
from app.requirements.prompt_v2 import (
    SYSTEM_PROMPT_V2,
    SYSTEM_PROMPT_VERSION_V2,
    USER_PROMPT_TEMPLATE_V2,
    prompt_output_schema_v2,
)


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _canonical_sha256(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class RequirementService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _lock_analysis_version(self, version_id: UUID) -> None:
        # Requirement document versions are immutable for Runtime: its ACL grants
        # SELECT/INSERT only. Serialize analysis revision allocation through a
        # transaction-scoped advisory lock instead of SELECT ... FOR UPDATE.
        # hashtext collisions can only add serialization; they cannot weaken
        # isolation or permit cross-version writes.
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:lock_namespace), hashtext(:version_id))"),
            {
                "lock_namespace": "gametest.requirement-analysis-version",
                "version_id": str(version_id),
            },
        )

    async def _project(self, organization_id: UUID, project_id: UUID) -> Project:
        result = await self.session.execute(
            select(Project).where(
                Project.id == project_id,
                Project.organization_id == organization_id,
                Project.deleted_at.is_(None),
                Project.status == "active",
            )
        )
        project = result.scalar_one_or_none()
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        return project

    async def create_document(
        self,
        organization_id: UUID,
        project_id: UUID,
        actor_user_id: UUID,
        *,
        title: str,
        description: str | None,
    ) -> RequirementDocument:
        await self._project(organization_id, project_id)
        document = RequirementDocument(
            organization_id=organization_id,
            project_id=project_id,
            created_by=actor_user_id,
            title=title.strip(),
            description=description.strip() if description else None,
        )
        self.session.add(document)
        await self.session.commit()
        await self.session.refresh(document)
        return document

    async def list_documents(
        self, organization_id: UUID, project_id: UUID
    ) -> list[RequirementDocument]:
        await self._project(organization_id, project_id)
        result = await self.session.execute(
            select(RequirementDocument)
            .where(
                RequirementDocument.organization_id == organization_id,
                RequirementDocument.project_id == project_id,
                RequirementDocument.deleted_at.is_(None),
            )
            .order_by(RequirementDocument.created_at.desc(), RequirementDocument.id)
        )
        return list(result.scalars())

    async def get_document(
        self, organization_id: UUID, project_id: UUID, document_id: UUID
    ) -> RequirementDocument:
        await self._project(organization_id, project_id)
        result = await self.session.execute(
            select(RequirementDocument).where(
                RequirementDocument.id == document_id,
                RequirementDocument.organization_id == organization_id,
                RequirementDocument.project_id == project_id,
                RequirementDocument.deleted_at.is_(None),
            )
        )
        document = result.scalar_one_or_none()
        if document is None:
            raise HTTPException(status_code=404, detail="Requirement document not found")
        return document

    async def create_version(
        self,
        organization_id: UUID,
        project_id: UUID,
        document_id: UUID,
        actor_user_id: UUID,
        *,
        extracted_text: str,
        stored_file_id: UUID | None,
        original_filename: str | None,
        content_type: str | None,
        parser_name: str | None,
        parser_version: str | None,
        parse_metadata: dict[str, object],
    ) -> RequirementDocumentVersion:
        document = await self.get_document(organization_id, project_id, document_id)
        if stored_file_id is not None:
            file_result = await self.session.execute(
                select(StoredFile).where(
                    StoredFile.id == stored_file_id,
                    StoredFile.organization_id == organization_id,
                    StoredFile.project_id == project_id,
                    StoredFile.status == "available",
                    StoredFile.deleted_at.is_(None),
                )
            )
            if file_result.scalar_one_or_none() is None:
                raise HTTPException(status_code=404, detail="Stored file not found")
        # The Runtime role intentionally has no UPDATE privilege on
        # requirement_documents. SELECT ... FOR UPDATE would therefore violate
        # the least-privilege ACL matrix. A transaction-scoped advisory lock
        # serializes version allocation without widening table privileges.
        # hashtext collisions can only cause extra serialization, never
        # duplicate version numbers or cross-document data access.
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:lock_namespace), hashtext(:document_id))"),
            {
                "lock_namespace": "gametest.requirement-document-version",
                "document_id": str(document.id),
            },
        )
        next_no = await self.session.scalar(
            select(func.coalesce(func.max(RequirementDocumentVersion.version_no), 0) + 1).where(
                RequirementDocumentVersion.requirement_document_id == document_id
            )
        )
        version = RequirementDocumentVersion(
            organization_id=organization_id,
            project_id=project_id,
            requirement_document_id=document_id,
            version_no=int(next_no or 1),
            stored_file_id=stored_file_id,
            original_filename=original_filename,
            content_type=content_type,
            extracted_text=extracted_text,
            content_sha256=_sha256(extracted_text),
            parser_name=parser_name,
            parser_version=parser_version,
            parse_metadata=parse_metadata,
            parse_status="succeeded",
            created_by=actor_user_id,
        )
        self.session.add(version)
        await self.session.commit()
        await self.session.refresh(version)
        return version

    async def list_versions(
        self, organization_id: UUID, project_id: UUID, document_id: UUID
    ) -> list[RequirementDocumentVersion]:
        await self.get_document(organization_id, project_id, document_id)
        result = await self.session.execute(
            select(RequirementDocumentVersion)
            .where(
                RequirementDocumentVersion.requirement_document_id == document_id,
                RequirementDocumentVersion.organization_id == organization_id,
                RequirementDocumentVersion.project_id == project_id,
            )
            .order_by(RequirementDocumentVersion.version_no.desc())
        )
        return list(result.scalars())

    async def get_version(
        self, organization_id: UUID, project_id: UUID, document_id: UUID, version_id: UUID
    ) -> RequirementDocumentVersion:
        await self.get_document(organization_id, project_id, document_id)
        result = await self.session.execute(
            select(RequirementDocumentVersion).where(
                RequirementDocumentVersion.id == version_id,
                RequirementDocumentVersion.requirement_document_id == document_id,
                RequirementDocumentVersion.organization_id == organization_id,
                RequirementDocumentVersion.project_id == project_id,
            )
        )
        version = result.scalar_one_or_none()
        if version is None:
            raise HTTPException(status_code=404, detail="Requirement document version not found")
        return version

    async def create_analysis(
        self,
        organization_id: UUID,
        project_id: UUID,
        document_id: UUID,
        version_id: UUID,
        actor_user_id: UUID,
        *,
        analysis_result: dict[str, object],
        questions: list[dict[str, object]],
        analysis_schema_version: str,
        analysis_contract_version: str | None = None,
        contract_payload: dict[str, object] | None = None,
    ) -> RequirementAnalysis:
        try:
            validate_requirement_analysis_identity(
                analysis_contract_version, analysis_schema_version
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "REQUIREMENT_ANALYSIS_CONTRACT_SCHEMA_UNSUPPORTED",
                    "message": str(exc),
                },
            ) from exc
        if analysis_contract_version is not None and not REQUIREMENT_ANALYSIS_CONTRACT_ENABLED:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "REQUIREMENT_ANALYSIS_CONTRACT_NOT_ENABLED",
                    "message": (
                        "Requirement Analysis 1.0 is implemented but remains gated pending "
                        "sample validation and explicit activation approval."
                    ),
                },
            )
        validated_contract_payload: RequirementAnalysisV1Payload | None = None
        if analysis_contract_version is not None:
            if contract_payload is None:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "REQUIREMENT_ANALYSIS_V1_PAYLOAD_REQUIRED",
                        "message": (
                            "Requirement Analysis 1.0 requires its complete contract payload."
                        ),
                    },
                )
            try:
                validated_contract_payload = RequirementAnalysisV1Payload.model_validate(
                    contract_payload
                )
                RequirementAnalysisV1BusinessValidator().validate_or_raise(
                    validated_contract_payload
                )
            except (ValueError, TypeError) as exc:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "REQUIREMENT_ANALYSIS_V1_INVALID",
                        "message": str(exc),
                    },
                ) from exc
            analysis_result = validated_contract_payload.analysis_result.model_dump(mode="json")
            questions = [
                item.model_dump(mode="json") for item in validated_contract_payload.questions
            ]
        elif analysis_result is None:
            raise HTTPException(status_code=422, detail="analysis_result is required")
        await self._project(organization_id, project_id)
        await self._lock_analysis_version(version_id)
        version_result = await self.session.execute(
            select(RequirementDocumentVersion).where(
                RequirementDocumentVersion.id == version_id,
                RequirementDocumentVersion.requirement_document_id == document_id,
                RequirementDocumentVersion.organization_id == organization_id,
                RequirementDocumentVersion.project_id == project_id,
                RequirementDocumentVersion.parse_status == "succeeded",
            )
        )
        version = version_result.scalar_one_or_none()
        if version is None:
            raise HTTPException(status_code=404, detail="Parsed requirement version not found")
        if analysis_schema_version == "2.0":
            try:
                v2_payload = RequirementAnalysisV2Payload.model_validate(
                    {
                        "analysis_result": analysis_result,
                        "questions": [
                            {
                                "question_id": (
                                    item.get("question_id")
                                    or item.get("question_key")
                                    or f"Q{index:03d}"
                                ),
                                "question_text": item.get("question_text"),
                                "question_type": item.get("question_type"),
                                "related_rule_ids": item.get("related_rule_ids", []),
                                "source_text": (
                                    item.get("source_text")
                                    if isinstance(item.get("source_text"), str)
                                    else ""
                                ),
                                "impact": item.get("impact"),
                                "suggested_resolution": item.get("suggested_resolution"),
                            }
                            for index, item in enumerate(questions, start=1)
                        ],
                    }
                )
                validate_requirement_analysis_v2_evidence(v2_payload, version.extracted_text)
            except (ValueError, TypeError) as exc:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "REQUIREMENT_ANALYSIS_V2_INVALID",
                        "message": str(exc),
                    },
                ) from exc
            questions = [
                {
                    "question_key": item.question_id,
                    "question_text": item.question_text,
                    "question_type": item.question_type,
                    "related_rule_ids": item.related_rule_ids,
                    "source_text": item.source_text,
                    "impact": item.impact,
                    "suggested_resolution": item.suggested_resolution,
                }
                for item in v2_payload.questions
            ]
        elif analysis_schema_version != "1.0":
            raise HTTPException(
                status_code=422, detail="Unsupported requirement analysis schema version"
            )
        previous = await self.session.execute(
            select(RequirementAnalysis)
            .where(
                RequirementAnalysis.document_version_id == version_id,
                RequirementAnalysis.is_current.is_(True),
            )
            .with_for_update()
        )
        for old in previous.scalars():
            old.is_current = False
        await self.session.flush()
        revision = await self.session.scalar(
            select(func.coalesce(func.max(RequirementAnalysis.revision_no), 0) + 1).where(
                RequirementAnalysis.document_version_id == version_id
            )
        )
        analysis = RequirementAnalysis(
            organization_id=organization_id,
            project_id=project_id,
            requirement_document_id=document_id,
            document_version_id=version_id,
            revision_no=int(revision or 1),
            is_current=True,
            status="succeeded",
            analysis_contract_version=analysis_contract_version,
            analysis_schema_version=analysis_schema_version,
            analysis_result=analysis_result,
            analysis_sha256=_canonical_sha256(
                validated_contract_payload.model_dump(mode="json")
                if validated_contract_payload is not None
                else analysis_result
            ),
            source_content_sha256=version.content_sha256,
            created_by=actor_user_id,
            finished_at=datetime.now(UTC),
        )
        self.session.add(analysis)
        await self.session.flush()
        seen_keys: set[str] = set()
        for index, item in enumerate(questions, start=1):
            raw_key = item.get("question_id") or item.get("question_key")
            key = raw_key if isinstance(raw_key, str) and raw_key.strip() else f"Q-{index:03d}"
            if (
                item.get("question_id")
                and item.get("question_key")
                and item.get("question_id") != item.get("question_key")
            ):
                raise HTTPException(
                    status_code=422, detail="question_id and question_key must match"
                )
            if key in seen_keys:
                raise HTTPException(
                    status_code=422, detail="Question keys must be unique within an analysis"
                )
            seen_keys.add(key)
            raw_question_text = item.get("question_text")
            if not isinstance(raw_question_text, str) or not raw_question_text.strip():
                raise HTTPException(status_code=422, detail="Question text is required")
            question_text = raw_question_text.strip()
            self.session.add(
                RequirementQuestion(
                    organization_id=organization_id,
                    project_id=project_id,
                    analysis_id=analysis.id,
                    question_no=index,
                    question_key=key,
                    question_text=question_text,
                    source_text=(
                        item.get("source_text")
                        if isinstance(item.get("source_text"), str)
                        else None
                    ),
                    question_type=(
                        item.get("question_type")
                        if isinstance(item.get("question_type"), str)
                        else None
                    ),
                    related_rule_ids=(
                        item.get("related_rule_ids", [])
                        if isinstance(item.get("related_rule_ids", []), list)
                        else []
                    ),
                    impact=(
                        item.get("impact")
                        if validated_contract_payload is None
                        and isinstance(item.get("impact"), str)
                        else None
                    ),
                    suggested_resolution=(
                        item.get("suggested_resolution")
                        if isinstance(item.get("suggested_resolution"), str)
                        else None
                    ),
                    contract_payload=(item if validated_contract_payload is not None else None),
                    question_fingerprint=_sha256(question_text),
                )
            )
        await self.session.commit()
        await self.session.refresh(analysis)
        return analysis

    async def create_analysis_task(
        self,
        organization_id: UUID,
        project_id: UUID,
        document_id: UUID,
        version_id: UUID,
        actor_user_id: UUID,
        *,
        model_config_id: UUID,
        prompt_version_id: UUID,
        idempotency_key: str,
        analysis_schema_version: str,
        analysis_contract_version: str | None = None,
        task_id: UUID | None = None,
        project_context_sources: list[dict[str, str]] | None = None,
    ) -> tuple[RequirementAnalysis, AITask]:
        try:
            validate_requirement_analysis_identity(
                analysis_contract_version, analysis_schema_version
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "REQUIREMENT_ANALYSIS_CONTRACT_SCHEMA_UNSUPPORTED",
                    "message": str(exc),
                },
            ) from exc
        if analysis_contract_version is not None and not REQUIREMENT_ANALYSIS_CONTRACT_ENABLED:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "REQUIREMENT_ANALYSIS_CONTRACT_NOT_ENABLED",
                    "message": (
                        "Requirement Analysis 1.0 is implemented but remains gated pending "
                        "sample validation and explicit activation approval."
                    ),
                },
            )
        project = await self._project(organization_id, project_id)
        normalized_project_context_sources = project_context_sources or []
        source_ids = [
            item.get("source_id")
            for item in normalized_project_context_sources
            if isinstance(item, dict)
        ]
        if (
            len(source_ids) != len(normalized_project_context_sources)
            or any(not isinstance(item, str) or not item.strip() for item in source_ids)
            or len(source_ids) != len(set(source_ids))
        ):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "REQUIREMENT_ANALYSIS_PROJECT_CONTEXT_INVALID",
                    "message": "Project context source IDs must be non-empty and unique.",
                },
            )
        request_payload = {
            "document_version_id": str(version_id),
            "model_config_id": str(model_config_id),
            "prompt_version_id": str(prompt_version_id),
            "analysis_contract_version": analysis_contract_version,
            "analysis_schema_version": analysis_schema_version,
            "project_context_sources": normalized_project_context_sources,
        }
        request_hash = canonical_request_hash(request_payload)
        legacy_request_hash = (
            canonical_request_hash(
                {
                    "document_version_id": str(version_id),
                    "model_config_id": str(model_config_id),
                    "prompt_version_id": str(prompt_version_id),
                    "analysis_schema_version": analysis_schema_version,
                }
            )
            if analysis_contract_version is None
            else None
        )
        endpoint_key = "requirements.analysis.create"
        task_service = AITaskService(self.session)
        existing = await task_service._existing_idempotency(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            endpoint_key=endpoint_key,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            legacy_request_hash=legacy_request_hash,
        )
        if existing is not None:
            analysis = await self.session.scalar(
                select(RequirementAnalysis).where(
                    RequirementAnalysis.id == existing.business_id,
                    RequirementAnalysis.ai_task_id == existing.id,
                    RequirementAnalysis.organization_id == organization_id,
                    RequirementAnalysis.project_id == project_id,
                )
            )
            if analysis is None:
                raise HTTPException(
                    status_code=409, detail="Idempotent analysis resource is unavailable"
                )
            return analysis, existing

        await self._lock_analysis_version(version_id)
        version_result = await self.session.execute(
            select(RequirementDocumentVersion).where(
                RequirementDocumentVersion.id == version_id,
                RequirementDocumentVersion.requirement_document_id == document_id,
                RequirementDocumentVersion.organization_id == organization_id,
                RequirementDocumentVersion.project_id == project_id,
                RequirementDocumentVersion.parse_status == "succeeded",
            )
        )
        version = version_result.scalar_one_or_none()
        if version is None:
            raise HTTPException(status_code=404, detail="Parsed requirement version not found")
        document = await self.session.scalar(
            select(RequirementDocument).where(
                RequirementDocument.id == document_id,
                RequirementDocument.organization_id == organization_id,
                RequirementDocument.project_id == project_id,
            )
        )
        if document is None:
            raise HTTPException(status_code=404, detail="Requirement document not found")

        model_result = await self.session.execute(
            select(AIModelConfig, AIProviderConfig, AIProviderCatalog)
            .join(AIProviderConfig, AIProviderConfig.id == AIModelConfig.provider_config_id)
            .join(AIProviderCatalog, AIProviderCatalog.id == AIProviderConfig.provider_catalog_id)
            .where(
                AIModelConfig.id == model_config_id,
                AIModelConfig.organization_id == organization_id,
                AIModelConfig.is_enabled.is_(True),
                AIProviderConfig.organization_id == organization_id,
                AIProviderConfig.status == "active",
                AIProviderCatalog.is_enabled.is_(True),
            )
        )
        model_row = model_result.one_or_none()
        if model_row is None:
            raise HTTPException(status_code=422, detail="Enabled AI model configuration not found")
        model, provider, catalog = model_row
        if not provider.base_url or not provider.credential_secret_ref:
            raise HTTPException(
                status_code=422,
                detail="Provider endpoint and encrypted credentials must be configured",
            )

        prompt_result = await self.session.execute(
            select(PromptVersion, PromptTemplate)
            .join(PromptTemplate, PromptTemplate.id == PromptVersion.prompt_template_id)
            .where(
                PromptVersion.id == prompt_version_id,
                PromptTemplate.is_enabled.is_(True),
                (PromptTemplate.organization_id == organization_id)
                | PromptTemplate.organization_id.is_(None),
            )
        )
        prompt_row = prompt_result.one_or_none()
        if prompt_row is None:
            raise HTTPException(status_code=422, detail="Enabled prompt version not found")
        prompt, template = prompt_row
        if analysis_contract_version == "requirement-analysis-1.0" and (
            template.business_type != "requirement_analysis"
            or prompt.output_schema != prompt_output_schema_v1()
            or prompt.variables_schema != PROMPT_VARIABLES_SCHEMA_V1
            or prompt.template_text != USER_PROMPT_TEMPLATE_V1
        ):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "REQUIREMENT_ANALYSIS_PROMPT_SCHEMA_MISMATCH",
                    "message": (
                        "Requirement Analysis 1.0 requires the immutable Prompt 1.0 "
                        "template, variables contract, and output schema."
                    ),
                },
            )
        if analysis_schema_version == "2.0" and (
            prompt.output_schema != prompt_output_schema_v2()
            or prompt.variables_schema
            != {
                "type": "object",
                "additionalProperties": False,
                "required": ["requirement"],
                "properties": {"requirement": {"type": "string", "minLength": 1}},
            }
            or prompt.template_text != USER_PROMPT_TEMPLATE_V2
        ):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "REQUIREMENT_ANALYSIS_PROMPT_SCHEMA_MISMATCH",
                    "message": (
                        "V2 execution requires the immutable V2 prompt text, variables "
                        "contract, and output schema to match schema version 2.0"
                    ),
                },
            )
        if analysis_schema_version not in {"1.0", "2.0"}:
            raise HTTPException(
                status_code=422, detail="Unsupported requirement analysis schema version"
            )

        requirement_context_text: str | None = None
        if analysis_contract_version == "requirement-analysis-1.0":
            project_context = []
            if project.description and project.description.strip():
                project_context.append(
                    {
                        "source_type": "project_context",
                        "source_ref": {
                            "source_id": str(project.id),
                            "source_name": project.name,
                            "source_version": project.updated_at.isoformat(),
                            "location": "Project.description",
                        },
                        "content": project.description,
                        "origin_kind": "project_description",
                    }
                )
            for item in normalized_project_context_sources:
                context_source_ref = {
                    "source_id": item["source_id"],
                    "source_name": item["source_name"],
                    "source_version": item["source_version"],
                    "location": item["location"],
                }
                source_id_collision = False
                for existing_context_source in project_context:
                    existing_context_ref = existing_context_source.get("source_ref")
                    if (
                        isinstance(existing_context_ref, dict)
                        and existing_context_ref.get("source_id") == context_source_ref["source_id"]
                    ):
                        source_id_collision = True
                        break
                if source_id_collision:
                    raise HTTPException(
                        status_code=422,
                        detail={
                            "code": "REQUIREMENT_ANALYSIS_PROJECT_CONTEXT_INVALID",
                            "message": (
                                "Project context source IDs must not collide with project metadata."
                            ),
                        },
                    )
                project_context.append(
                    {
                        "source_type": "project_context",
                        "source_ref": context_source_ref,
                        "content": item["content"],
                        "origin_kind": "explicit_task_context",
                    }
                )

            prior_analysis_ids = list(
                (
                    await self.session.scalars(
                        select(RequirementAnalysis.id).where(
                            RequirementAnalysis.document_version_id == version.id,
                            RequirementAnalysis.is_current.is_(True),
                            RequirementAnalysis.status == "succeeded",
                        )
                    )
                ).all()
            )
            confirmed_clarifications: list[dict[str, object]] = []
            if prior_analysis_ids:
                prior_questions = list(
                    (
                        await self.session.scalars(
                            select(RequirementQuestion).where(
                                RequirementQuestion.analysis_id.in_(prior_analysis_ids)
                            )
                        )
                    ).all()
                )
                prior_events = list(
                    (
                        await self.session.scalars(
                            select(QuestionResolutionEvent)
                            .where(QuestionResolutionEvent.analysis_id.in_(prior_analysis_ids))
                            .order_by(
                                QuestionResolutionEvent.revision_no,
                                QuestionResolutionEvent.created_at,
                            )
                        )
                    ).all()
                )
                latest_events: dict[UUID, QuestionResolutionEvent] = {}
                for prior_event in prior_events:
                    latest_events[prior_event.question_id] = prior_event
                for question in prior_questions:
                    latest_event = latest_events.get(question.id)
                    if latest_event is None or latest_event.action not in {"resolved", "revised"}:
                        continue
                    if not latest_event.resolution_text or not latest_event.resolution_text.strip():
                        continue
                    confirmed_clarifications.append(
                        {
                            "question_id": question.question_key,
                            "question_text": question.question_text,
                            "source_type": "project_context",
                            "source_ref": {
                                "source_id": str(latest_event.id),
                                "source_name": f"已确认需求补充：{question.question_key}",
                                "source_version": f"revision-{latest_event.revision_no}",
                                "location": (
                                    f"question:{question.question_key}/event:{latest_event.id}"
                                ),
                            },
                            "content": latest_event.resolution_text,
                            "origin_kind": "confirmed_clarification",
                        }
                    )
            confirmed_clarifications.sort(
                key=lambda item: (str(item["question_id"]), str(item["source_ref"]))
            )
            requirement_context = {
                "requirement_source": {
                    "source_type": "requirement_text",
                    "source_ref": {
                        "source_id": str(version.id),
                        "source_name": document.title,
                        "source_version": str(version.version_no),
                        "location": f"document_version:{version.id}",
                    },
                    "content": version.extracted_text,
                },
                "project_context_sources": project_context,
                "confirmed_clarifications": confirmed_clarifications,
            }
            requirement_context_text = serialize_requirement_context_v1(requirement_context)

        previous = await self.session.execute(
            select(RequirementAnalysis)
            .where(
                RequirementAnalysis.document_version_id == version_id,
                RequirementAnalysis.is_current.is_(True),
            )
            .with_for_update()
        )
        for old in previous.scalars():
            old.is_current = False
        await self.session.flush()
        revision = await self.session.scalar(
            select(func.coalesce(func.max(RequirementAnalysis.revision_no), 0) + 1).where(
                RequirementAnalysis.document_version_id == version_id
            )
        )
        analysis_id = uuid4()
        task_id = task_id or uuid4()
        analysis = RequirementAnalysis(
            id=analysis_id,
            organization_id=organization_id,
            project_id=project_id,
            requirement_document_id=document_id,
            document_version_id=version_id,
            revision_no=int(revision or 1),
            is_current=True,
            status="queued",
            analysis_contract_version=analysis_contract_version,
            analysis_schema_version=analysis_schema_version,
            analysis_result=None,
            analysis_sha256=None,
            source_content_sha256=version.content_sha256,
            prompt_version_id=prompt.id,
            model_config_id=model.id,
            ai_task_id=task_id,
            clarification_revision=0,
            created_by=actor_user_id,
        )
        self.session.add(analysis)
        execution_snapshot: dict[str, object] = {
            "business_type": "requirement_analysis",
            "analysis_id": str(analysis_id),
            "document_version_id": str(version.id),
            "source_content_sha256": version.content_sha256,
            "requirement_text": version.extracted_text,
            "analysis_contract_version": analysis_contract_version,
            "analysis_schema_version": analysis_schema_version,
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
            **(
                {
                    "system_prompt_version": SYSTEM_PROMPT_VERSION_V1,
                    "system_prompt_text": SYSTEM_PROMPT_V1,
                    "user_prompt_version": USER_PROMPT_VERSION_V1,
                    "prompt_contract_version": REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1,
                    "requirement_context": requirement_context_text,
                }
                if analysis_contract_version == "requirement-analysis-1.0"
                else (
                    {
                        "system_prompt_version": SYSTEM_PROMPT_VERSION_V2,
                        "system_prompt_text": SYSTEM_PROMPT_V2,
                    }
                    if analysis_schema_version == "2.0"
                    else {}
                )
            ),
        }
        try:
            task = await task_service.create_task(
                organization_id=organization_id,
                project_id=project_id,
                actor_user_id=actor_user_id,
                task_type="requirement_analysis",
                idempotency_key=idempotency_key,
                endpoint_key=endpoint_key,
                request_hash=request_hash,
                business_type="requirement_analysis",
                business_id=analysis_id,
                model_config_id=model.id,
                prompt_version_id=prompt.id,
                execution_snapshot=execution_snapshot,
                task_id=task_id,
                legacy_request_hash=legacy_request_hash,
            )
        except HTTPException:
            await self.session.rollback()
            raise
        if task.id != task_id:
            existing_task_id = task.id
            existing_analysis_id = task.business_id
            await self.session.rollback()
            existing_analysis = await self.session.scalar(
                select(RequirementAnalysis).where(
                    RequirementAnalysis.id == existing_analysis_id,
                    RequirementAnalysis.ai_task_id == existing_task_id,
                    RequirementAnalysis.organization_id == organization_id,
                    RequirementAnalysis.project_id == project_id,
                )
            )
            existing_task = await self.session.get(AITask, existing_task_id)
            if existing_analysis is None or existing_task is None:
                raise HTTPException(
                    status_code=409, detail="Idempotent analysis resource is unavailable"
                )
            return existing_analysis, existing_task
        await self.session.refresh(analysis)
        return analysis, task

    async def get_analysis(
        self, organization_id: UUID, project_id: UUID, analysis_id: UUID
    ) -> RequirementAnalysis:
        await self._project(organization_id, project_id)
        result = await self.session.execute(
            select(RequirementAnalysis).where(
                RequirementAnalysis.id == analysis_id,
                RequirementAnalysis.organization_id == organization_id,
                RequirementAnalysis.project_id == project_id,
            )
        )
        analysis = result.scalar_one_or_none()
        if analysis is None:
            raise HTTPException(status_code=404, detail="Requirement analysis not found")
        return analysis

    async def list_analyses(
        self, organization_id: UUID, project_id: UUID, document_id: UUID
    ) -> list[RequirementAnalysis]:
        await self.get_document(organization_id, project_id, document_id)
        result = await self.session.execute(
            select(RequirementAnalysis)
            .where(
                RequirementAnalysis.requirement_document_id == document_id,
                RequirementAnalysis.organization_id == organization_id,
                RequirementAnalysis.project_id == project_id,
            )
            .order_by(RequirementAnalysis.revision_no.desc())
        )
        return list(result.scalars())

    async def list_questions(
        self, organization_id: UUID, project_id: UUID, analysis_id: UUID
    ) -> list[dict[str, object]]:
        await self.get_analysis(organization_id, project_id, analysis_id)
        result = await self.session.execute(
            select(RequirementQuestion)
            .where(
                RequirementQuestion.analysis_id == analysis_id,
                RequirementQuestion.organization_id == organization_id,
                RequirementQuestion.project_id == project_id,
            )
            .order_by(RequirementQuestion.question_no)
        )
        questions = list(result.scalars())
        events = await self.session.execute(
            select(QuestionResolutionEvent)
            .where(QuestionResolutionEvent.analysis_id == analysis_id)
            .order_by(QuestionResolutionEvent.revision_no)
        )
        latest: dict[UUID, QuestionResolutionEvent] = {}
        for event in events.scalars():
            latest[event.question_id] = event
        return [
            {
                "id": q.id,
                "analysis_id": q.analysis_id,
                "question_no": q.question_no,
                "question_id": q.question_key,
                "question_key": q.question_key,
                "question_text": q.question_text,
                "source_text": q.source_text,
                "question_type": q.question_type,
                "related_rule_ids": q.related_rule_ids,
                "impact": q.impact,
                "suggested_resolution": q.suggested_resolution,
                "contract_payload": q.contract_payload,
                "current_status": "pending"
                if latest.get(q.id) is None or latest[q.id].action == "reopened"
                else "confirmed",
                "clarification_revision": latest[q.id].revision_no if latest.get(q.id) else 0,
                "latest_event": latest.get(q.id),
            }
            for q in questions
        ]

    async def list_events(
        self, organization_id: UUID, project_id: UUID, analysis_id: UUID, question_id: UUID
    ) -> list[QuestionResolutionEvent]:
        await self.get_analysis(organization_id, project_id, analysis_id)
        result = await self.session.execute(
            select(RequirementQuestion.id).where(
                RequirementQuestion.id == question_id,
                RequirementQuestion.analysis_id == analysis_id,
                RequirementQuestion.organization_id == organization_id,
                RequirementQuestion.project_id == project_id,
            )
        )
        if result.scalar_one_or_none() is None:
            raise HTTPException(status_code=404, detail="Requirement question not found")
        rows = await self.session.execute(
            select(QuestionResolutionEvent)
            .where(
                QuestionResolutionEvent.question_id == question_id,
                QuestionResolutionEvent.analysis_id == analysis_id,
            )
            .order_by(QuestionResolutionEvent.revision_no)
        )
        return list(rows.scalars())

    async def append_resolution_event(
        self,
        organization_id: UUID,
        project_id: UUID,
        analysis_id: UUID,
        question_id: UUID,
        actor_user_id: UUID,
        *,
        action: str,
        resolution_text: str | None,
        comment: str | None,
        expected_clarification_revision: int,
    ) -> QuestionResolutionEvent:
        await self._project(organization_id, project_id)
        analysis_result = await self.session.execute(
            select(RequirementAnalysis).where(
                RequirementAnalysis.id == analysis_id,
                RequirementAnalysis.organization_id == organization_id,
                RequirementAnalysis.project_id == project_id,
            )
        )
        analysis = analysis_result.scalar_one_or_none()
        if analysis is None:
            raise HTTPException(status_code=404, detail="Requirement analysis not found")
        if analysis.status != "succeeded":
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "ANALYSIS_NOT_READY",
                    "message": "Analysis is not ready for clarification",
                },
            )
        question_result = await self.session.execute(
            select(RequirementQuestion).where(
                RequirementQuestion.id == question_id,
                RequirementQuestion.analysis_id == analysis_id,
                RequirementQuestion.organization_id == organization_id,
                RequirementQuestion.project_id == project_id,
            )
        )
        question = question_result.scalar_one_or_none()
        if question is None:
            raise HTTPException(status_code=404, detail="Requirement question not found")

        # Revisions belong to one question. The question row is immutable, so
        # serialize writes with a transaction-scoped advisory lock instead.
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:lock_namespace), hashtext(:question_id))"),
            {
                "lock_namespace": "gametest.requirement-question-clarification",
                "question_id": str(question_id),
            },
        )
        latest_result = await self.session.execute(
            select(QuestionResolutionEvent)
            .where(QuestionResolutionEvent.question_id == question_id)
            .order_by(QuestionResolutionEvent.revision_no.desc())
            .limit(1)
        )
        latest = latest_result.scalar_one_or_none()
        current_revision = latest.revision_no if latest is not None else 0
        if current_revision != expected_clarification_revision:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CLARIFICATION_REVISION_CONFLICT",
                    "message": "Question clarification revision changed; refresh and retry",
                },
            )
        current_status = "pending" if latest is None or latest.action == "reopened" else "confirmed"
        if action == "resolved" and current_status != "pending":
            raise HTTPException(
                status_code=409, detail="Question is already confirmed; use revised"
            )
        if action == "revised" and current_status != "confirmed":
            raise HTTPException(status_code=409, detail="Only a confirmed question can be revised")
        if action == "reopened" and current_status != "confirmed":
            raise HTTPException(status_code=409, detail="Only a confirmed question can be reopened")
        if action not in {"resolved", "revised", "reopened"}:
            raise HTTPException(status_code=422, detail="Unsupported clarification event action")
        if action in {"resolved", "revised"} and not (resolution_text and resolution_text.strip()):
            raise HTTPException(status_code=422, detail="Resolution text is required")
        event = QuestionResolutionEvent(
            organization_id=organization_id,
            project_id=project_id,
            analysis_id=analysis_id,
            question_id=question_id,
            revision_no=current_revision + 1,
            action=action,
            resolution_text=resolution_text.strip() if resolution_text else None,
            comment=comment.strip() if comment else None,
            actor_user_id=actor_user_id,
        )
        self.session.add(event)
        # Keep the analysis-wide epoch as an aggregate invalidation token for
        # TestPoint generation snapshots. It is deliberately separate from the
        # per-question event revision used for this question's optimistic lock.
        await self.session.execute(
            update(RequirementAnalysis)
            .where(RequirementAnalysis.id == analysis_id)
            .values(clarification_revision=RequirementAnalysis.clarification_revision + 1)
            .execution_options(synchronize_session=False)
        )
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CLARIFICATION_REVISION_CONFLICT",
                    "message": "Question clarification revision changed; refresh and retry",
                },
            ) from exc
        await self.session.refresh(event)
        return event
