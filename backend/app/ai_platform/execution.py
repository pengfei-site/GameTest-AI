from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from pydantic import ValidationError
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
from app.requirements.module_service import (
    build_analysis_result_snapshot,
    persist_analysis_modules,
)
from app.requirements.schemas import RequirementAnalysisCompletionPayload

MAX_REQUIREMENT_ANALYSIS_GENERATION_ATTEMPTS = 3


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
            validated = RequirementAnalysisCompletionPayload.model_validate(payload, strict=True)
        except json.JSONDecodeError as exc:
            raise ProviderResponseError(f"AI model response is not valid JSON: {exc.msg}") from None
        except (TypeError, ValidationError) as exc:
            detail = str(exc)[:4000]
            raise ProviderResponseError(
                f"AI model response does not match the strict requirement-analysis schema: {detail}"
            ) from None
        normalized = validated.model_dump(mode="json", exclude_none=True)
        return {
            **normalized,
            "usage": completion.usage,
            "provider_request_id": completion.request_id,
            "finish_reason": completion.finish_reason,
        }

    @staticmethod
    def _safe_response_diagnostics(completion: ProviderCompletion) -> dict[str, object]:
        """Describe response shape without retaining model text or credentials."""
        content = completion.content
        stripped = content.lstrip()
        if not stripped:
            prefix_kind = "empty"
        elif stripped.startswith("{"):
            prefix_kind = "json_object"
        elif stripped.startswith("["):
            prefix_kind = "json_array"
        elif stripped.startswith("```"):
            prefix_kind = "markdown_fence"
        elif stripped.startswith("<"):
            prefix_kind = "markup_or_error_page"
        else:
            prefix_kind = "other"
        return {
            "content_length": len(content),
            "prefix_kind": prefix_kind,
            "finish_reason": completion.finish_reason,
            "usage": completion.usage,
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
                    "You are a senior game requirements analyst. Extract only facts explicitly "
                    "supported by the supplied requirement; never turn assumptions into rules. "
                    "Return JSON only with exactly analysis_result and questions. "
                    "analysis_result must contain modules, summary, business_rules, preconditions, "
                    "states, numeric_constraints, and exception_cases. Each module must contain "
                    "module_key and module_name. Use unique uppercase module_key values; OTHER is "
                    "reserved for the canonical module named 其他模块. Every business rule must "
                    "contain rule_id, module_key, rule_text, source_text, and status. Every "
                    "clarification question must contain question_text and module_key, and may "
                    "contain question_key and source_text. All rule and question module_key values "
                    "must reference modules. Assign uncertain or unclassifiable items to OTHER. "
                    "Do not output open_questions; questions is the only clarification source."
                ),
            },
            {"role": "user", "content": rendered_prompt},
        ]
        attempt_history: list[dict[str, object]] = []
        for generation_attempt in range(1, MAX_REQUIREMENT_ANALYSIS_GENERATION_ATTEMPTS + 1):
            completion: ProviderCompletion | None = None
            try:
                async with self.session_factory() as session:
                    completion = await AIModelExecutionService(
                        session, self.secret_store, self.registry
                    ).complete_snapshot(
                        organization_id=organization_id,
                        execution_snapshot=execution_snapshot,
                        messages=messages,
                    )
                parsed = self._parse_completion(completion)
                parsed["generation_attempts"] = [
                    *attempt_history,
                    {
                        "attempt": generation_attempt,
                        "passed": True,
                        "provider_request_id": completion.request_id,
                        "usage": completion.usage,
                    },
                ]
                parsed["generation_attempt_count"] = generation_attempt
                return parsed
            except ProviderResponseError as exc:
                attempt_history.append(
                    {
                        "attempt": generation_attempt,
                        "passed": False,
                        "error_code": exc.code,
                        "error_message": str(exc),
                        **(
                            {"response_diagnostics": self._safe_response_diagnostics(completion)}
                            if completion is not None
                            else {}
                        ),
                    }
                )
                if generation_attempt >= MAX_REQUIREMENT_ANALYSIS_GENERATION_ATTEMPTS:
                    safe_history = json.dumps(
                        attempt_history, ensure_ascii=False, separators=(",", ":")
                    )
                    raise ProviderResponseError(
                        "Requirement analysis response validation failed after "
                        f"{generation_attempt} generation attempts; safe diagnostics={safe_history}"
                    ) from None
                correction = str(exc)[:4000]
                messages = [
                    *messages,
                    {
                        "role": "user",
                        "content": (
                            "上一次需求分析输出未通过严格 Schema 校验。"
                            "请依据原始需求重新生成完整 JSON，"
                            "不要添加推测，不要省略必需字段；确保 modules、business_rules、"
                            "questions 的 module_key 引用一致，并将无法归类的项目归入 OTHER。"
                            "不要输出 open_questions。\n校验错误："
                            f"{correction}"
                        ),
                    },
                ]
        raise ProviderExecutionError(
            "REQUIREMENT_ANALYSIS_VALIDATION_FAILED",
            "Requirement analysis failed strict validation after bounded correction",
            retryable=False,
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
        now = datetime.now(UTC)
        if outcome == "succeeded":
            if result is None:
                raise RuntimeError("Successful requirement analysis has no result payload")
            try:
                validated_payload = RequirementAnalysisCompletionPayload.model_validate(
                    {
                        "analysis_result": result.get("analysis_result"),
                        "questions": result.get("questions", []),
                    },
                    strict=True,
                )
            except ValidationError as exc:
                raise RuntimeError(
                    "Requirement analysis result violates the strict output schema"
                ) from exc
            module_records = await persist_analysis_modules(
                session,
                analysis_id=analysis.id,
                organization_id=analysis.organization_id,
                project_id=analysis.project_id,
                modules=validated_payload.analysis_result.modules,
            )
            analysis_result = build_analysis_result_snapshot(
                validated_payload.analysis_result,
                module_records,
            )
            questions = [
                question.model_dump(mode="json", exclude_none=True)
                for question in validated_payload.questions
            ]
            seen_keys: set[str] = set()
            normalized: list[tuple[int, str, str, str | None, UUID]] = []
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
                module_key = question.get("module_key")
                if not isinstance(module_key, str) or module_key not in module_records:
                    raise RuntimeError("Requirement analysis question module is invalid")
                source_text = question.get("source_text")
                normalized.append(
                    (
                        index,
                        key,
                        question_text.strip(),
                        source_text if isinstance(source_text, str) else None,
                        module_records[module_key].id,
                    )
                )
            encoded = json.dumps(
                analysis_result, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            analysis.analysis_result = analysis_result
            analysis.analysis_sha256 = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
            analysis.status = "succeeded"
            analysis.finished_at = now
            for index, key, question_text, source_text, module_id in normalized:
                session.add(
                    RequirementQuestion(
                        organization_id=analysis.organization_id,
                        project_id=analysis.project_id,
                        analysis_id=analysis.id,
                        module_id=module_id,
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
