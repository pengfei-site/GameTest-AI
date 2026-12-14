from __future__ import annotations

import hashlib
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
from app.test_points.validator_v1 import TestPointV1ContentValidator

# Preserve the exact pre-snapshot Generation 1.0 prompt for already-created tasks.
_HISTORICAL_GENERATION_1_SYSTEM_PROMPT = (
    "You are a senior game software test analyst. Generate TestPoint Generation 1.0 "
    "as a JSON object with exactly these top-level fields: schema_version, modules, "
    "test_points, coverage_summary. Set schema_version to 1.0. Each test point must "
    "reference a declared module and only real business_rule, design_intent, or "
    "design_risk IDs from the supplied frozen analysis context. Include source_coverage "
    "for every source in that context, with test_point_ids consistent with "
    "test_points[].source_references. Use only the defined classification_tags. "
    "Do not invent source IDs or business facts. Return JSON only."
)


class TestPointTaskExecutor:
    __test__ = False

    """Generates and validates TestPoints from an immutable AITask snapshot.

    This executor deliberately does not persist batches, points, versions, or
    validation runs. Those writes belong to the ResultWriter transaction.
    """

    _VARIABLE = re.compile(r"{{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*}}")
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
        validator_v1: TestPointV1ContentValidator | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.secret_store = secret_store
        self.registry = registry or ProviderAdapterRegistry()
        self.validator = validator or TestPointContentValidator()
        self.validator_v1 = validator_v1 or TestPointV1ContentValidator()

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
    def _output_schema_version(snapshot: dict[str, object]) -> str:
        version = snapshot.get("output_schema_version")
        if version is not None:
            if version in ("legacy", "1.0"):
                return str(version)
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Task snapshot declares an unsupported TestPoint output schema version",
                retryable=False,
            )

        # Resolve older tasks only from their own frozen output schema.
        output_schema = snapshot.get("prompt_output_schema")
        if not isinstance(output_schema, dict):
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Legacy task snapshot has no frozen output schema declaration",
                retryable=False,
            )
        properties = output_schema.get("properties")
        if not isinstance(properties, dict) or "schema_version" not in properties:
            return "legacy"
        version_field = properties["schema_version"]
        if not isinstance(version_field, dict):
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Frozen TestPoint output schema version declaration is invalid",
                retryable=False,
            )
        frozen_version = version_field.get("const")
        if frozen_version is None:
            enum_values = version_field.get("enum")
            if isinstance(enum_values, list) and len(enum_values) == 1:
                frozen_version = enum_values[0]
        if frozen_version == "1.0":
            return "1.0"
        raise ProviderExecutionError(
            "AI_EXECUTION_SNAPSHOT_INVALID",
            "Frozen TestPoint output schema declares an unsupported version",
            retryable=False,
        )

    @staticmethod
    def _parse_completion(
        completion: ProviderCompletion,
        output_schema_version: str = "legacy",
    ) -> dict[str, object]:
        response_chars = len(completion.content) if isinstance(completion.content, str) else 0
        finish_reason = completion.finish_reason or "unknown"
        try:
            payload = json.loads(completion.content)
        except json.JSONDecodeError as exc:
            # Persist bounded structural diagnostics only; never include model content.
            diagnostic = (
                "AI model response is not valid JSON "
                f"(diagnostic_stage=model_content_invalid_json; finish_reason={finish_reason}; "
                f"response_chars={response_chars}; json_error_pos={exc.pos}; "
                f"json_error_line={exc.lineno}; json_error_column={exc.colno})"
            )
            raise ProviderResponseError(diagnostic) from None
        except TypeError:
            diagnostic = (
                "AI model response is not valid JSON "
                f"(diagnostic_stage=model_content_invalid_json; finish_reason={finish_reason}; "
                f"response_chars={response_chars}; json_error=invalid_content_type)"
            )
            raise ProviderResponseError(diagnostic) from None
        if not isinstance(payload, dict):
            raise ProviderResponseError("AI model response must be a JSON object")

        collection = payload.get("test_point_collection", payload)
        if not isinstance(collection, dict):
            raise ProviderResponseError(
                "AI model response must contain a TestPointCollection object"
            )
        if output_schema_version == "legacy":
            if not isinstance(collection.get("module"), str) or not isinstance(
                collection.get("points"), list
            ):
                raise ProviderResponseError(
                    "AI model response does not match the Legacy TestPoint contract"
                )
        elif output_schema_version == "1.0":
            if (
                collection.get("schema_version") != "1.0"
                or not isinstance(collection.get("modules"), list)
                or not isinstance(collection.get("test_points"), list)
                or not isinstance(collection.get("coverage_summary"), dict)
            ):
                raise ProviderResponseError(
                    "AI model response does not match TestPoint Generation 1.0"
                )
        else:
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Unsupported TestPoint output schema version",
                retryable=False,
            )
        return {
            "test_point_collection": collection,
            "usage": completion.usage,
            "provider_request_id": completion.request_id,
            "finish_reason": completion.finish_reason,
        }

    @staticmethod
    def _system_prompt(snapshot: dict[str, object], output_schema_version: str) -> str:
        if output_schema_version == "legacy":
            return (
                "You are a senior software test analyst. Generate a Legacy TestPoint "
                "collection as a JSON object with exactly the top-level fields module "
                "and points. Each point must include point_id, requirement_id, category, "
                "title, test_objective, coverage_description, priority, and source_rule. "
                "Use only requirement_id and source_rule values present in the supplied "
                "business_rules. Return JSON only; do not include Markdown fences."
            )

        fields = (
            "system_prompt_text",
            "system_prompt_version",
            "system_prompt_sha256",
        )
        present = [field in snapshot for field in fields]
        if not any(present):
            # Compatibility for tasks created before System Prompt snapshotting.
            return _HISTORICAL_GENERATION_1_SYSTEM_PROMPT
        if not all(present):
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Generation 1.0 System Prompt snapshot is incomplete",
                retryable=False,
            )

        prompt_text = snapshot["system_prompt_text"]
        prompt_version = snapshot["system_prompt_version"]
        prompt_sha256 = snapshot["system_prompt_sha256"]
        if (
            not isinstance(prompt_text, str)
            or not prompt_text.strip()
            or not isinstance(prompt_version, str)
            or not prompt_version.strip()
            or not isinstance(prompt_sha256, str)
            or not prompt_sha256.strip()
        ):
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Generation 1.0 System Prompt snapshot fields are invalid",
                retryable=False,
            )
        actual_sha256 = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()
        if actual_sha256 != prompt_sha256:
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Generation 1.0 System Prompt snapshot hash does not match its content",
                retryable=False,
            )
        return prompt_text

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
        output_schema_version = self._output_schema_version(execution_snapshot)
        rendered_prompt = self._render_prompt(prompt_text, execution_snapshot)
        system_prompt = self._system_prompt(execution_snapshot, output_schema_version)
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

        parsed = self._parse_completion(completion, output_schema_version)
        collection = parsed["test_point_collection"]
        context = execution_snapshot["context_snapshot"]
        if output_schema_version == "1.0":
            validation = self.validator_v1.validate(collection, context)
        else:
            validation = self.validator.validate(collection, context)
        if validation.get("passed") is not True:
            raise ProviderExecutionError(
                "TEST_POINT_VALIDATION_FAILED",
                "Generated TestPointCollection failed content validation",
                retryable=False,
            )

        return {
            **parsed,
            "validation": validation,
            "batch_id": str(execution_snapshot["batch_id"]),
            "context_sha256": str(execution_snapshot["context_sha256"]),
            "prompt_version_id": str(execution_snapshot.get("prompt_version_id", "")),
            "model_config_id": str(execution_snapshot.get("model_config_id", "")),
        }
