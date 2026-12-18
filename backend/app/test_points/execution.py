from __future__ import annotations

import json
import re
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai_platform.provider_adapters import (
    AIModelExecutionService,
    ProviderAdapterRegistry,
    ProviderCompletion,
    ProviderExecutionError,
    ProviderResponseError,
)
from app.ai_platform.secrets import SecretStore
from app.test_points.validator import TestPointContentValidator


class TestPointTaskExecutor:
    __test__ = False

    """Generates and validates TestPoints from an immutable AITask snapshot.

    This executor deliberately does not persist batches, points, versions, or
    validation runs. Those writes belong to the ResultWriter transaction.
    """

    _VARIABLE = re.compile(r"{{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*}}")
    MAX_GENERATION_ATTEMPTS = 3

    _REQUIRED_SNAPSHOT_FIELDS = (
        "provider_config_id",
        "provider_adapter_key",
        "provider_base_url",
        "model_code",
        "prompt_text",
        "context_snapshot",
        "context_sha256",
        "batch_id",
        "analysis_id",
    )

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        secret_store: SecretStore,
        registry: ProviderAdapterRegistry | None = None,
        validator: TestPointContentValidator | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.secret_store = secret_store
        self.registry = registry or ProviderAdapterRegistry()
        self.validator = validator or TestPointContentValidator()

    @staticmethod
    def _json_value(value: object) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    @classmethod
    def _render_prompt(cls, template: str, snapshot: dict[str, object]) -> str:
        context = snapshot.get("context_snapshot")
        if not isinstance(context, dict):
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Effective Requirement Context is missing from the task snapshot",
                retryable=False,
            )

        analysis_result = context.get("analysis_result", {})
        business_rules = context.get("business_rules", [])
        resolved_questions = context.get("resolved_questions", [])
        options = snapshot.get("options", {})
        values: dict[str, str] = {
            "requirement_context": cls._json_value(context),
            "context_snapshot": cls._json_value(context),
            "analysis_result": cls._json_value(analysis_result),
            "business_rules": cls._json_value(business_rules),
            "resolved_questions": cls._json_value(resolved_questions),
            "options": cls._json_value(options),
            "generation_profile": str(snapshot.get("generation_profile", "default")),
            "context_sha256": str(snapshot.get("context_sha256", "")),
            "batch_id": str(snapshot.get("batch_id", "")),
            "analysis_id": str(snapshot.get("analysis_id", "")),
        }

        def replace(match: re.Match[str]) -> str:
            key = match.group(1)
            if key not in values:
                raise ProviderResponseError(f"Prompt contains an unsupported variable: {key}")
            return values[key]

        rendered = cls._VARIABLE.sub(replace, template)
        if "{{" in rendered or "}}" in rendered:
            raise ProviderResponseError("Prompt contains an invalid variable expression")
        return rendered

    @staticmethod
    def _parse_completion(completion: ProviderCompletion) -> dict[str, object]:
        try:
            payload = json.loads(completion.content)
        except (json.JSONDecodeError, TypeError):
            raise ProviderResponseError("AI model response is not valid JSON") from None
        if not isinstance(payload, dict):
            raise ProviderResponseError("AI model response must be a JSON object")

        if "test_point_collection" in payload and set(payload) != {"test_point_collection"}:
            raise ProviderResponseError(
                "AI model response wrapper contains unsupported fields"
            )
        collection = payload.get("test_point_collection", payload)
        if not isinstance(collection, dict):
            raise ProviderResponseError(
                "AI model response must contain a TestPointCollection object"
            )
        if set(collection) != {"points"} or not isinstance(collection.get("points"), list):
            raise ProviderResponseError(
                "AI model response does not match the points-only TestPointCollection contract"
            )
        return {
            "test_point_collection": collection,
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
        if execution_snapshot.get("business_type") != "test_point_generation":
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Task snapshot business_type is not test_point_generation",
                retryable=False,
            )
        missing = [
            field for field in self._REQUIRED_SNAPSHOT_FIELDS if field not in execution_snapshot
        ]
        if missing:
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Task execution snapshot is incomplete",
                retryable=False,
            )

        prompt_text = execution_snapshot.get("prompt_text")
        if not isinstance(prompt_text, str) or not prompt_text.strip():
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Task prompt text is missing",
                retryable=False,
            )
        rendered_prompt = self._render_prompt(prompt_text, execution_snapshot)
        messages: list[dict[str, object]] = [
            {
                "role": "system",
                "content": (
                    "You are a senior game test analyst. Return one JSON object with exactly "
                    "one field: points. Every point must contain exactly point_id, requirement_id, "
                    "category, title, test_objective, coverage_description, priority, and "
                    "source_rule. Do not output module, module_id, module_key, or any other "
                    "module ownership field; the server derives each point's module from its "
                    "source business rule. category must be positive, negative, boundary, "
                    "exception, state, or data; priority must be P0, P1, P2, or P3. Each point "
                    "must map to one real confirmed business rule. Use the exact requirement_id "
                    "and source_rule text from the supplied confirmed business_rules; never "
                    "promote an open question or an unconfirmed rule into a confirmed test basis. "
                    "Do not invent UI, API, database, concurrency, retry, network, or recovery "
                    "behavior absent from the requirements. Return JSON only, without Markdown fences."
                ),
            },
            {"role": "user", "content": rendered_prompt},
        ]

        attempt_history: list[dict[str, object]] = []
        parsed: dict[str, object] | None = None
        validation: dict[str, object] = {}
        for generation_attempt in range(1, self.MAX_GENERATION_ATTEMPTS + 1):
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
                collection = parsed["test_point_collection"]
                context = execution_snapshot["context_snapshot"]
                validation = self.validator.validate(collection, context)
            except ProviderResponseError as exc:
                validation = {
                    "passed": False,
                    "errors": [{"code": exc.code, "message": str(exc)}],
                }
                completion = None
            attempt_history.append(
                {
                    "attempt": generation_attempt,
                    "passed": validation.get("passed") is True,
                    "errors": validation.get("errors", []),
                    "provider_request_id": completion.request_id if completion else None,
                    "usage": completion.usage if completion else {},
                }
            )
            if validation.get("passed") is True and parsed is not None:
                break
            errors = validation.get("errors")
            if generation_attempt >= self.MAX_GENERATION_ATTEMPTS:
                break
            correction = json.dumps(
                errors if isinstance(errors, list) else [],
                ensure_ascii=False,
                separators=(",", ":"),
            )[:6000]
            messages = [*messages]
            if completion is not None:
                messages.append({"role": "assistant", "content": completion.content})
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "上一次测试点输出未通过确定性校验。请根据以下错误重新生成完整 "
                        "TestPointCollection JSON。仅引用冻结上下文中 confirmed 的业务规则；"
                        "不要改变需求上下文、规则 ID 或原文。\n"
                        f"校验错误：{correction}"
                    ),
                }
            )

        if parsed is None or validation.get("passed") is not True:
            raise ProviderExecutionError(
                "TEST_POINT_VALIDATION_FAILED",
                "Generated TestPointCollection failed content validation after bounded correction",
                retryable=False,
            )

        return {
            **parsed,
            "generation_attempts": attempt_history,
            "generation_attempt_count": len(attempt_history),
            "validation": validation,
            "batch_id": str(execution_snapshot["batch_id"]),
            "context_sha256": str(execution_snapshot["context_sha256"]),
            "prompt_version_id": str(execution_snapshot.get("prompt_version_id", "")),
            "model_config_id": str(execution_snapshot.get("model_config_id", "")),
        }
