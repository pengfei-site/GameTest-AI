from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai_platform.models import AITask
from app.ai_platform.provider_adapters import (
    AIModelExecutionService,
    ProviderAdapterRegistry,
    ProviderCompletion,
    ProviderExecutionError,
    ProviderResponseError,
)
from app.ai_platform.secrets import SecretStore
from app.requirements.models import RequirementAnalysis, RequirementQuestion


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
    def _render_prompt(cls, template_text: str, requirement_text: str) -> str:
        values = {"requirement": requirement_text}

        def replace(match: re.Match[str]) -> str:
            variable = match.group(1)
            if variable not in values:
                raise ProviderResponseError("Prompt contains an unsupported variable")
            return values[variable]

        rendered = cls._VARIABLE.sub(replace, template_text)
        if "{{" in rendered or "}}" in rendered:
            raise ProviderResponseError("Prompt template contains an invalid variable expression")
        return rendered

    @staticmethod
    def _parse_completion(completion: ProviderCompletion) -> dict[str, object]:
        try:
            payload = json.loads(completion.content)
        except (json.JSONDecodeError, TypeError):
            raise ProviderResponseError("AI model response is not valid JSON") from None
        if not isinstance(payload, dict):
            raise ProviderResponseError("AI model response must be a JSON object")
        analysis_result = payload.get("analysis_result")
        questions = payload.get("questions", [])
        if not isinstance(analysis_result, dict) or not isinstance(questions, list):
            raise ProviderResponseError("AI model response does not match the analysis contract")
        normalized_questions: list[dict[str, str]] = []
        for question in questions:
            if not isinstance(question, dict):
                raise ProviderResponseError("AI model returned an invalid clarification question")
            question_text = question.get("question_text")
            if not isinstance(question_text, str) or not question_text.strip():
                raise ProviderResponseError("AI model returned a question without question_text")
            item = {"question_text": question_text.strip()}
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
        rendered_prompt = self._render_prompt(prompt_text, requirement_text)
        messages: list[dict[str, object]] = [
            {
                "role": "system",
                "content": (
                    "You are a senior software requirements analyst. Return only a JSON object "
                    "with analysis_result (object) and questions (array). Each question must "
                    "include question_text and may include question_key and source_text."
                ),
            },
            {"role": "user", "content": rendered_prompt},
        ]
        model_config_id = execution_snapshot.get("model_config_id")
        if not isinstance(model_config_id, str):
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Task model configuration reference is missing",
                retryable=False,
            )
        try:
            parsed_model_id = UUID(model_config_id)
        except ValueError:
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Task model configuration reference is invalid",
                retryable=False,
            ) from None
        async with self.session_factory() as session:
            completion = await AIModelExecutionService(
                session, self.secret_store, self.registry
            ).complete_snapshot(
                organization_id=organization_id,
                execution_snapshot=execution_snapshot,
                messages=messages,
            )
        return self._parse_completion(completion)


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
        now = datetime.now(UTC)
        if outcome == "succeeded":
            if result is None:
                raise RuntimeError("Successful requirement analysis has no result payload")
            analysis_result = result.get("analysis_result")
            questions = result.get("questions", [])
            if not isinstance(analysis_result, dict) or not isinstance(questions, list):
                raise RuntimeError("Requirement analysis result payload is invalid")
            seen_keys: set[str] = set()
            normalized: list[tuple[int, str, str, str | None]] = []
            for index, question in enumerate(questions, start=1):
                if not isinstance(question, dict):
                    raise RuntimeError("Requirement analysis question payload is invalid")
                question_text = question.get("question_text")
                if not isinstance(question_text, str) or not question_text.strip():
                    raise RuntimeError("Requirement analysis question text is missing")
                key = question.get("question_key")
                if not isinstance(key, str) or not key.strip():
                    key = f"Q-{index:03d}"
                if key in seen_keys:
                    raise RuntimeError("Requirement analysis question keys are not unique")
                seen_keys.add(key)
                source_text = question.get("source_text")
                normalized.append(
                    (
                        index,
                        key,
                        question_text.strip(),
                        source_text if isinstance(source_text, str) else None,
                    )
                )
            encoded = json.dumps(
                analysis_result, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            analysis.analysis_result = analysis_result
            analysis.analysis_sha256 = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
            analysis.status = "succeeded"
            analysis.finished_at = now
            for index, key, question_text, source_text in normalized:
                session.add(
                    RequirementQuestion(
                        organization_id=analysis.organization_id,
                        project_id=analysis.project_id,
                        analysis_id=analysis.id,
                        question_no=index,
                        question_key=key,
                        question_text=question_text,
                        source_text=source_text,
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
