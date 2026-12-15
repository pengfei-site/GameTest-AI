from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any, Protocol, cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai_platform.models import AITask, PromptVersion
from app.ai_platform.provider_adapters import (
    AIModelExecutionService,
    ProviderAdapterRegistry,
    ProviderCompletion,
    ProviderExecutionError,
    ProviderResponseError,
)
from app.ai_platform.secrets import SecretStore
from app.requirements.analysis_schema_v1 import RequirementAnalysisV1Payload
from app.requirements.analysis_schema_v2 import (
    REQUIREMENT_ANALYSIS_SCHEMA_VERSION,
    RequirementAnalysisV2Payload,
    validate_requirement_analysis_v2_evidence,
)
from app.requirements.analysis_validator_v1 import RequirementAnalysisV1BusinessValidator
from app.requirements.analysis_evidence_v1 import (
    validate_requirement_analysis_v1_evidence_sources,
)
from app.requirements.prompt_v1 import (
    REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1,
    SYSTEM_PROMPT_V1,
    SYSTEM_PROMPT_VERSION_V1,
    USER_PROMPT_TEMPLATE_V1,
    USER_PROMPT_VERSION_V1,
)
from app.requirements.contracts import (
    REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
    ensure_requirement_analysis_contract_enabled,
    validate_requirement_analysis_identity,
)
from app.requirements.models import (
    RequirementAnalysis,
    RequirementDocument,
    RequirementDocumentVersion,
    RequirementQuestion,
)


class RequirementAnalysisTaskExecutor:
    """Executes a frozen requirement-analysis snapshot through its configured adapter."""

    _VARIABLE = re.compile(r"{{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*}}")

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        secret_store: SecretStore,
        registry: ProviderAdapterRegistry | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.secret_store = secret_store
        self.registry = registry or ProviderAdapterRegistry()

    @classmethod
    def _render_prompt(
        cls,
        template_text: str,
        requirement_text: str,
        *,
        variables: dict[str, str] | None = None,
    ) -> str:
        values = variables if variables is not None else {"requirement": requirement_text}

        def replace(match: re.Match[str]) -> str:
            variable = match.group(1)
            if variable not in values:
                raise ProviderResponseError("Prompt contains an unsupported variable")
            return values[variable]

        unresolved_template = cls._VARIABLE.sub("", template_text)
        if "{{" in unresolved_template or "}}" in unresolved_template:
            raise ProviderResponseError("Prompt template contains an invalid variable expression")
        return cls._VARIABLE.sub(replace, template_text)

    @staticmethod
    def _parse_completion(
        completion: ProviderCompletion,
        *,
        analysis_schema_version: str = "1.0",
        analysis_contract_version: str | None = None,
        requirement_text: str = "",
        requirement_context: str = "",
    ) -> dict[str, object]:
        try:
            validate_requirement_analysis_identity(
                analysis_contract_version, analysis_schema_version
            )
        except ValueError as exc:
            raise ProviderResponseError(str(exc)) from None
        try:
            payload = json.loads(completion.content)
        except (json.JSONDecodeError, TypeError):
            raise ProviderResponseError("AI model response is not valid JSON") from None
        if not isinstance(payload, dict):
            raise ProviderResponseError("AI model response must be a JSON object")
        if analysis_contract_version == REQUIREMENT_ANALYSIS_CONTRACT_VERSION:
            try:
                validated_v1 = RequirementAnalysisV1Payload.model_validate(payload)
                RequirementAnalysisV1BusinessValidator().validate_or_raise(validated_v1)
                frozen_context = json.loads(requirement_context)
                if not isinstance(frozen_context, dict):
                    raise ValueError("Frozen Requirement Analysis 1.0 context must be an object")
                validate_requirement_analysis_v1_evidence_sources(validated_v1, frozen_context)
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                raise ProviderResponseError(
                    f"AI model response does not match Requirement Analysis 1.0: {exc}"
                ) from None
            return {
                "analysis_result": validated_v1.analysis_result.model_dump(mode="json"),
                "questions": [
                    question.model_dump(mode="json") for question in validated_v1.questions
                ],
                "analysis_contract_version": REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
                "analysis_schema_version": "1.0",
                "usage": completion.usage,
                "provider_request_id": completion.request_id,
                "finish_reason": completion.finish_reason,
            }
        if analysis_schema_version == REQUIREMENT_ANALYSIS_SCHEMA_VERSION:
            try:
                validated = RequirementAnalysisV2Payload.model_validate(payload)
                validate_requirement_analysis_v2_evidence(validated, requirement_text)
            except (ValueError, TypeError) as exc:
                raise ProviderResponseError(
                    f"AI model response does not match requirement analysis V2: {exc}"
                ) from None
            normalized_v2_questions: list[dict[str, object]] = []
            for question in validated.questions:
                normalized_v2_questions.append(
                    {
                        "question_key": question.question_id,
                        "question_text": question.question_text,
                        "question_type": question.question_type,
                        "related_rule_ids": question.related_rule_ids,
                        "source_text": question.source_text,
                        "impact": question.impact,
                        "suggested_resolution": question.suggested_resolution,
                    }
                )
            return {
                "analysis_result": validated.analysis_result.model_dump(mode="json"),
                "questions": normalized_v2_questions,
                "analysis_contract_version": analysis_contract_version,
                "analysis_schema_version": REQUIREMENT_ANALYSIS_SCHEMA_VERSION,
                "usage": completion.usage,
                "provider_request_id": completion.request_id,
                "finish_reason": completion.finish_reason,
            }
        if analysis_schema_version != "1.0":
            raise ProviderResponseError("Unsupported requirement analysis schema version")
        analysis_result = payload.get("analysis_result")
        questions = payload.get("questions", [])
        if not isinstance(analysis_result, dict) or not isinstance(questions, list):
            raise ProviderResponseError("AI model response does not match the analysis contract")
        normalized_questions: list[dict[str, object]] = []
        for question in questions:
            if not isinstance(question, dict):
                raise ProviderResponseError("AI model returned an invalid clarification question")
            question_text = question.get("question_text")
            if not isinstance(question_text, str) or not question_text.strip():
                raise ProviderResponseError("AI model returned a question without question_text")
            item: dict[str, object] = {"question_text": question_text.strip()}
            question_key = question.get("question_key")
            source_text = question.get("source_text")
            if isinstance(question_key, str) and question_key.strip():
                item["question_key"] = question_key.strip()
            if isinstance(source_text, str):
                item["source_text"] = source_text
            normalized_questions.append(item)
        return {
            "analysis_result": analysis_result,
            "questions": normalized_questions,
            "analysis_contract_version": analysis_contract_version,
            "analysis_schema_version": analysis_schema_version,
            "usage": completion.usage,
            "provider_request_id": completion.request_id,
            "finish_reason": completion.finish_reason,
        }

    async def execute(
        self,
        *,
        organization_id: UUID,
        execution_snapshot: dict[str, object],
    ) -> dict[str, object]:
        prompt_text = execution_snapshot.get("prompt_text")
        requirement_text = execution_snapshot.get("requirement_text")
        if not isinstance(prompt_text, str) or not isinstance(requirement_text, str):
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Task prompt or requirement content is missing",
                retryable=False,
            )
        analysis_schema_version = execution_snapshot.get("analysis_schema_version", "1.0")
        analysis_contract_version = execution_snapshot.get("analysis_contract_version")
        if analysis_contract_version is not None and not isinstance(analysis_contract_version, str):
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Analysis contract version is invalid",
                retryable=False,
            )
        if not isinstance(analysis_schema_version, str):
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Analysis schema version is invalid",
                retryable=False,
            )
        try:
            validate_requirement_analysis_identity(
                analysis_contract_version, analysis_schema_version
            )
            ensure_requirement_analysis_contract_enabled(analysis_contract_version)
        except ValueError as exc:
            raise ProviderExecutionError(
                "AI_ANALYSIS_CONTRACT_NOT_ENABLED",
                str(exc),
                retryable=False,
            ) from exc
        if analysis_schema_version not in {"1.0", REQUIREMENT_ANALYSIS_SCHEMA_VERSION}:
            raise ProviderExecutionError(
                "AI_ANALYSIS_SCHEMA_UNSUPPORTED",
                "Unsupported requirement analysis schema version",
                retryable=False,
            )
        requirement_context: str | None = None
        if analysis_contract_version == REQUIREMENT_ANALYSIS_CONTRACT_VERSION:
            system_prompt = execution_snapshot.get("system_prompt_text")
            system_prompt_version = execution_snapshot.get("system_prompt_version")
            user_prompt_version = execution_snapshot.get("user_prompt_version")
            prompt_contract_version = execution_snapshot.get("prompt_contract_version")
            raw_requirement_context = execution_snapshot.get("requirement_context")
            if (
                not isinstance(system_prompt, str)
                or system_prompt != SYSTEM_PROMPT_V1
                or system_prompt_version != SYSTEM_PROMPT_VERSION_V1
                or prompt_text != USER_PROMPT_TEMPLATE_V1
                or user_prompt_version != USER_PROMPT_VERSION_V1
                or prompt_contract_version != REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1
                or not isinstance(raw_requirement_context, str)
                or not raw_requirement_context.strip()
            ):
                raise ProviderExecutionError(
                    "AI_PROMPT_SNAPSHOT_INVALID",
                    "Requirement Analysis 1.0 prompt or source context snapshot is missing "
                    "or unsupported",
                    retryable=False,
                )
            requirement_context = raw_requirement_context
            try:
                context_payload = json.loads(requirement_context)
            except json.JSONDecodeError as exc:
                raise ProviderExecutionError(
                    "AI_EXECUTION_SNAPSHOT_INVALID",
                    "Requirement Analysis 1.0 source context is not valid JSON",
                    retryable=False,
                ) from exc
            if (
                not isinstance(context_payload, dict)
                or not isinstance(context_payload.get("requirement_source"), dict)
                or context_payload["requirement_source"].get("source_type") != "requirement_text"
                or context_payload["requirement_source"].get("content") != requirement_text
                or not isinstance(context_payload.get("project_context_sources"), list)
                or not isinstance(context_payload.get("confirmed_clarifications"), list)
            ):
                raise ProviderExecutionError(
                    "AI_EXECUTION_SNAPSHOT_INVALID",
                    "Requirement Analysis 1.0 source context does not match its snapshot",
                    retryable=False,
                )
            rendered_prompt = self._render_prompt(
                prompt_text,
                requirement_text,
                variables={"requirement_context": requirement_context},
            )
        elif analysis_schema_version == REQUIREMENT_ANALYSIS_SCHEMA_VERSION:
            system_prompt = execution_snapshot.get("system_prompt_text")
            system_prompt_version = execution_snapshot.get("system_prompt_version")
            if (
                not isinstance(system_prompt, str)
                or not system_prompt.strip()
                or not isinstance(system_prompt_version, str)
                or not system_prompt_version.strip()
            ):
                raise ProviderExecutionError(
                    "AI_PROMPT_SNAPSHOT_INVALID",
                    "V2 system prompt snapshot is missing or unsupported",
                    retryable=False,
                )
            rendered_prompt = self._render_prompt(prompt_text, requirement_text)
        else:
            system_prompt = (
                "You are a senior software requirements analyst. Return only a JSON object "
                "with analysis_result (object) and questions (array). Each question must "
                "include question_text and may include question_key and source_text."
            )
            rendered_prompt = self._render_prompt(prompt_text, requirement_text)
        messages: list[dict[str, object]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": rendered_prompt},
        ]
        async with self.session_factory() as session:
            completion = await AIModelExecutionService(
                session, self.secret_store, self.registry
            ).complete_snapshot(
                organization_id=organization_id,
                execution_snapshot=execution_snapshot,
                messages=messages,
            )
        return self._parse_completion(
            completion,
            analysis_schema_version=analysis_schema_version,
            analysis_contract_version=analysis_contract_version,
            requirement_text=requirement_text,
            requirement_context=requirement_context or "",
        )


class TaskResultWriter(Protocol):
    async def apply(
        self,
        session: AsyncSession,
        task: AITask,
        *,
        outcome: str,
        result: dict[str, object] | None,
    ) -> None: ...


class RequirementAnalysisResultWriter:
    """Persists the analysis snapshot and questions in the same transaction as task finish."""

    async def apply(
        self,
        session: AsyncSession,
        task: AITask,
        *,
        outcome: str,
        result: dict[str, object] | None,
    ) -> None:
        analysis = await session.scalar(
            select(RequirementAnalysis)
            .where(
                RequirementAnalysis.ai_task_id == task.id,
                RequirementAnalysis.organization_id == task.organization_id,
                RequirementAnalysis.status.in_({"queued", "running"}),
            )
            .with_for_update()
        )
        if analysis is None:
            raise RuntimeError("Queued requirement analysis for task was not found")
        snapshot = task.execution_snapshot
        if not isinstance(snapshot, dict):
            raise RuntimeError("Requirement analysis task snapshot is invalid")
        snapshot_contract_version = snapshot.get("analysis_contract_version")
        if snapshot_contract_version != analysis.analysis_contract_version:
            raise RuntimeError("Requirement analysis contract identity does not match its snapshot")
        try:
            validate_requirement_analysis_identity(
                analysis.analysis_contract_version, analysis.analysis_schema_version
            )
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc
        if task.business_id != analysis.id:
            raise RuntimeError("Requirement analysis business ID does not match its task")
        if snapshot.get("analysis_id") != str(analysis.id):
            raise RuntimeError("Requirement analysis ID does not match its task snapshot")
        if snapshot.get("analysis_schema_version") != analysis.analysis_schema_version:
            raise RuntimeError("Requirement analysis schema version does not match its snapshot")
        context: dict[str, Any] = {}
        if analysis.prompt_version_id != task.prompt_version_id:
            raise RuntimeError("Requirement analysis PromptVersion does not match its task")
        if snapshot.get("prompt_version_id") != str(task.prompt_version_id):
            raise RuntimeError("Requirement analysis PromptVersion does not match its snapshot")
        prompt_template_id = await session.scalar(
            select(PromptVersion.prompt_template_id).where(
                PromptVersion.id == task.prompt_version_id
            )
        )
        if prompt_template_id is None or snapshot.get("prompt_template_id") != str(
            prompt_template_id
        ):
            raise RuntimeError("Requirement analysis PromptTemplate does not match its snapshot")
        if analysis.analysis_contract_version == REQUIREMENT_ANALYSIS_CONTRACT_VERSION:
            if (
                snapshot.get("prompt_contract_version")
                != REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1
                or snapshot.get("system_prompt_version") != SYSTEM_PROMPT_VERSION_V1
                or snapshot.get("system_prompt_text") != SYSTEM_PROMPT_V1
                or snapshot.get("user_prompt_version") != USER_PROMPT_VERSION_V1
                or snapshot.get("prompt_text") != USER_PROMPT_TEMPLATE_V1
                or not isinstance(snapshot.get("requirement_context"), str)
                or not str(snapshot.get("requirement_context")).strip()
            ):
                raise RuntimeError("Requirement Analysis 1.0 prompt snapshot is invalid")
            try:
                context = json.loads(str(snapshot["requirement_context"]))
            except (json.JSONDecodeError, TypeError) as exc:
                raise RuntimeError("Requirement Analysis 1.0 source context is invalid") from exc
            if not isinstance(context, dict):
                raise RuntimeError("Requirement Analysis 1.0 source context is invalid")
            requirement_source = context.get("requirement_source")
            source_version = await session.scalar(
                select(RequirementDocumentVersion).where(
                    RequirementDocumentVersion.id == analysis.document_version_id,
                    RequirementDocumentVersion.organization_id == analysis.organization_id,
                    RequirementDocumentVersion.project_id == analysis.project_id,
                )
            )
            source_document = await session.scalar(
                select(RequirementDocument).where(
                    RequirementDocument.id == analysis.requirement_document_id,
                    RequirementDocument.organization_id == analysis.organization_id,
                    RequirementDocument.project_id == analysis.project_id,
                )
            )
            source_ref = (
                requirement_source.get("source_ref")
                if isinstance(requirement_source, dict)
                else None
            )
            requirement_text = snapshot.get("requirement_text")
            if (
                source_version is None
                or source_document is None
                or not isinstance(requirement_source, dict)
                or requirement_source.get("source_type") != "requirement_text"
                or not isinstance(source_ref, dict)
                or source_ref.get("source_id") != str(analysis.document_version_id)
                or source_ref.get("source_name") != source_document.title
                or source_ref.get("source_version") != str(source_version.version_no)
                or source_ref.get("location")
                != f"document_version:{analysis.document_version_id}"
                or requirement_source.get("content") != source_version.extracted_text
                or requirement_text != source_version.extracted_text
                or snapshot.get("source_content_sha256") != source_version.content_sha256
                or analysis.source_content_sha256 != source_version.content_sha256
                or hashlib.sha256(source_version.extracted_text.encode("utf-8")).hexdigest()
                != source_version.content_sha256
            ):
                raise RuntimeError(
                    "Requirement Analysis 1.0 requirement source does not match its snapshot"
                )
        if result is not None and result.get("analysis_contract_version") not in (
            None,
            analysis.analysis_contract_version,
        ):
            raise RuntimeError("Requirement analysis result contract identity is invalid")
        now = datetime.now(UTC)
        if outcome == "succeeded":
            if result is None:
                raise RuntimeError("Successful requirement analysis has no result payload")
            analysis_result = result.get("analysis_result")
            questions = result.get("questions", [])
            if not isinstance(analysis_result, dict) or not isinstance(questions, list):
                raise RuntimeError("Requirement analysis result payload is invalid")
            validated_v1: RequirementAnalysisV1Payload | None = None
            if analysis.analysis_contract_version == REQUIREMENT_ANALYSIS_CONTRACT_VERSION:
                if (
                    result.get("analysis_contract_version") != REQUIREMENT_ANALYSIS_CONTRACT_VERSION
                    or result.get("analysis_schema_version") != "1.0"
                ):
                    raise RuntimeError(
                        "Requirement Analysis 1.0 result identity does not match its snapshot"
                    )
                try:
                    validated_v1 = RequirementAnalysisV1Payload.model_validate(
                        {
                            "schema_version": "1.0",
                            "analysis_result": analysis_result,
                            "questions": questions,
                        }
                    )
                    RequirementAnalysisV1BusinessValidator().validate_or_raise(validated_v1)
                    validate_requirement_analysis_v1_evidence_sources(
                        validated_v1, context
                    )
                except (ValueError, TypeError) as exc:
                    raise RuntimeError(
                        f"Requirement Analysis 1.0 result failed validation: {exc}"
                    ) from exc
                analysis_result = validated_v1.analysis_result.model_dump(mode="json")
                questions = [
                    question.model_dump(mode="json") for question in validated_v1.questions
                ]
            elif analysis.analysis_schema_version == REQUIREMENT_ANALYSIS_SCHEMA_VERSION:
                if result.get("analysis_schema_version") != REQUIREMENT_ANALYSIS_SCHEMA_VERSION:
                    raise RuntimeError(
                        "Requirement analysis schema version does not match its snapshot"
                    )
                source_version = await session.scalar(
                    select(RequirementDocumentVersion).where(
                        RequirementDocumentVersion.id == analysis.document_version_id,
                        RequirementDocumentVersion.organization_id == analysis.organization_id,
                        RequirementDocumentVersion.project_id == analysis.project_id,
                    )
                )
                if source_version is None:
                    raise RuntimeError("Requirement analysis source version was not found")
                try:
                    validated_v2 = RequirementAnalysisV2Payload.model_validate(
                        {
                            "analysis_result": analysis_result,
                            "questions": [
                                {
                                    "question_id": question.get("question_key"),
                                    "question_text": question.get("question_text"),
                                    "question_type": question.get("question_type"),
                                    "related_rule_ids": question.get("related_rule_ids", []),
                                    "source_text": question.get("source_text", ""),
                                    "impact": question.get("impact"),
                                    "suggested_resolution": question.get("suggested_resolution"),
                                }
                                for question in questions
                                if isinstance(question, dict)
                            ],
                        }
                    )
                    validate_requirement_analysis_v2_evidence(
                        validated_v2, source_version.extracted_text
                    )
                except (ValueError, TypeError) as exc:
                    raise RuntimeError(
                        f"Requirement analysis V2 result failed validation: {exc}"
                    ) from exc
            elif analysis.analysis_schema_version != "1.0":
                raise RuntimeError("Unsupported requirement analysis schema version")
            seen_keys: set[str] = set()
            normalized: list[dict[str, object]] = []
            for index, question in enumerate(questions, start=1):
                if not isinstance(question, dict):
                    raise RuntimeError("Requirement analysis question payload is invalid")
                question_text = question.get("question_text")
                if not isinstance(question_text, str) or not question_text.strip():
                    raise RuntimeError("Requirement analysis question text is missing")
                key = (
                    question.get("question_id")
                    if validated_v1 is not None
                    else question.get("question_key")
                )
                if not isinstance(key, str) or not key.strip():
                    key = f"Q-{index:03d}"
                if key in seen_keys:
                    raise RuntimeError("Requirement analysis question keys are not unique")
                seen_keys.add(key)
                source_text = None if validated_v1 is not None else question.get("source_text")
                question_type = question.get("question_type")
                related_rule_ids = (
                    [] if validated_v1 is not None else question.get("related_rule_ids", [])
                )
                impact = None if validated_v1 is not None else question.get("impact")
                suggested_resolution = question.get("suggested_resolution")
                if question_type is not None and not isinstance(question_type, str):
                    raise RuntimeError("Requirement analysis question_type is invalid")
                if not isinstance(related_rule_ids, list) or not all(
                    isinstance(rule_id, str) for rule_id in related_rule_ids
                ):
                    raise RuntimeError("Requirement analysis related_rule_ids are invalid")
                if impact is not None and not isinstance(impact, str):
                    raise RuntimeError("Requirement analysis impact is invalid")
                if suggested_resolution is not None and not isinstance(suggested_resolution, str):
                    raise RuntimeError("Requirement analysis suggested_resolution is invalid")
                normalized.append(
                    {
                        "question_no": index,
                        "question_key": key,
                        "question_text": question_text.strip(),
                        "source_text": source_text if isinstance(source_text, str) else None,
                        "question_type": question_type,
                        "related_rule_ids": related_rule_ids,
                        "impact": impact,
                        "suggested_resolution": suggested_resolution,
                        "contract_payload": question if validated_v1 is not None else None,
                    }
                )
            hash_payload: dict[str, object] = (
                validated_v1.model_dump(mode="json")
                if validated_v1 is not None
                else analysis_result
            )
            encoded = json.dumps(
                hash_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            analysis.analysis_result = analysis_result
            analysis.analysis_sha256 = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
            analysis.status = "succeeded"
            analysis.finished_at = now
            for question in normalized:
                question_no = question.get("question_no")
                if not isinstance(question_no, int):
                    raise RuntimeError("Requirement analysis question_no is invalid")
                question_text = str(question["question_text"])
                session.add(
                    RequirementQuestion(
                        organization_id=analysis.organization_id,
                        project_id=analysis.project_id,
                        analysis_id=analysis.id,
                        question_no=question_no,
                        question_key=str(question["question_key"]),
                        question_text=question_text,
                        source_text=cast(str | None, question["source_text"]),
                        question_type=cast(str | None, question["question_type"]),
                        related_rule_ids=cast(list[str], question["related_rule_ids"]),
                        impact=cast(str | None, question["impact"]),
                        suggested_resolution=cast(str | None, question["suggested_resolution"]),
                        contract_payload=cast(
                            dict[str, object] | None, question["contract_payload"]
                        ),
                        question_fingerprint=hashlib.sha256(
                            question_text.encode("utf-8")
                        ).hexdigest(),
                    )
                )
        elif outcome == "failed":
            analysis.status = "failed"
            analysis.finished_at = now
        elif outcome == "cancelled":
            analysis.status = "cancelled"
            analysis.finished_at = now
