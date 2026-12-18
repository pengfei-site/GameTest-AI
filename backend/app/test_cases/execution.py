from __future__ import annotations

import hashlib
import json
import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai_platform.provider_adapters import (
    AIModelExecutionService,
    ProviderAdapterRegistry,
    ProviderExecutionError,
    ProviderResponseError,
)
from app.ai_platform.secrets import SecretStore
from app.test_cases.models import TestPointSnapshot
from app.test_cases.validator import TestCaseContentValidator
from app.test_points.models import TestPointGenerationBatch
from app.test_points.service import _sha256


class TestCaseTaskExecutor:
    """Generate and validate one TestCase payload per immutable TestPoint snapshot.

    Deterministic content validation runs inside each Snapshot Item loop.
    Asset persistence remains delegated to the transactional ResultWriter.
    """

    __test__ = False

    _VARIABLE = re.compile(r"{{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*}}")
    _REQUIRED_FIELDS = (
        "provider_config_id",
        "provider_adapter_key",
        "provider_base_url",
        "model_code",
        "prompt_text",
        "prompt_version_id",
        "context_snapshot",
        "context_sha256",
        "source_context_sha256",
        "source_test_point_batch_id",
        "project_id",
        "batch_id",
        "source_snapshots",
    )

    MAX_GENERATION_ATTEMPTS = 3

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        secret_store: SecretStore,
        registry: ProviderAdapterRegistry | None = None,
        validator: TestCaseContentValidator | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.secret_store = secret_store
        self.registry = registry or ProviderAdapterRegistry()
        self.validator = validator or TestCaseContentValidator()

    @staticmethod
    def _json(value: object) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    async def _load_frozen_snapshot(
        self,
        *,
        organization_id: UUID,
        execution_snapshot: dict[str, object],
        metadata: dict[str, object],
    ) -> dict[str, object]:
        try:
            snapshot_id = UUID(str(metadata["snapshot_id"]))
            source_test_point_id = UUID(str(metadata["source_test_point_id"]))
            source_test_point_version_id = UUID(str(metadata["source_test_point_version_id"]))
            batch_id = UUID(str(execution_snapshot["batch_id"]))
            project_id = UUID(str(execution_snapshot["project_id"]))
        except (KeyError, TypeError, ValueError):
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Source Snapshot identity is invalid",
                retryable=False,
            ) from None
        async with self.session_factory() as session:
            row = await session.scalar(
                select(TestPointSnapshot).where(
                    TestPointSnapshot.id == snapshot_id,
                    TestPointSnapshot.source_test_point_id == source_test_point_id,
                    TestPointSnapshot.source_test_point_version_id == source_test_point_version_id,
                    TestPointSnapshot.point_key == metadata.get("point_key"),
                    TestPointSnapshot.test_case_generation_batch_id == batch_id,
                    TestPointSnapshot.organization_id == organization_id,
                    TestPointSnapshot.project_id == project_id,
                    TestPointSnapshot.content_sha256 == metadata.get("content_sha256"),
                )
            )
            if row is None:
                raise ProviderExecutionError(
                    "SOURCE_SNAPSHOT_INTEGRITY_FAILED",
                    "Frozen TestPoint Snapshot could not be verified",
                    retryable=False,
                )
            content = dict(row.content_snapshot)
            encoded = self._json(content).encode("utf-8")
            if hashlib.sha256(encoded).hexdigest() != row.content_sha256:
                raise ProviderExecutionError(
                    "SOURCE_SNAPSHOT_INTEGRITY_FAILED",
                    "Frozen TestPoint Snapshot hash verification failed",
                    retryable=False,
                )
            return {**metadata, "content_snapshot": content}

    async def _load_frozen_context(
        self,
        *,
        organization_id: UUID,
        execution_snapshot: dict[str, object],
    ) -> dict[str, object]:
        """Read and verify the immutable G6 context before any Provider request."""
        try:
            source_batch_id = UUID(str(execution_snapshot["source_test_point_batch_id"]))
            project_id = UUID(str(execution_snapshot["project_id"]))
        except (KeyError, TypeError, ValueError):
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Frozen G6 source batch identity is invalid",
                retryable=False,
            ) from None

        async with self.session_factory() as session:
            source_batch = await session.scalar(
                select(TestPointGenerationBatch).where(
                    TestPointGenerationBatch.id == source_batch_id,
                    TestPointGenerationBatch.organization_id == organization_id,
                    TestPointGenerationBatch.project_id == project_id,
                )
            )
        if source_batch is None or not isinstance(source_batch.context_snapshot, dict):
            raise ProviderExecutionError(
                "SOURCE_CONTEXT_INTEGRITY_FAILED",
                "Frozen G6 source context could not be loaded",
                retryable=False,
            )

        context_snapshot = source_batch.context_snapshot
        try:
            context_digest = _sha256(context_snapshot)
        except (TypeError, ValueError):
            context_digest = ""
        if (
            context_digest != source_batch.context_sha256
            or context_digest != execution_snapshot.get("context_sha256")
            or context_digest != execution_snapshot.get("source_context_sha256")
            or context_snapshot != execution_snapshot.get("context_snapshot")
        ):
            raise ProviderExecutionError(
                "SOURCE_CONTEXT_INTEGRITY_FAILED",
                "Frozen G6 source context hash does not match the task snapshot",
                retryable=False,
            )
        return dict(context_snapshot)

    @classmethod
    def _render_prompt(
        cls,
        template: str,
        *,
        execution_snapshot: dict[str, object],
        source_snapshot: dict[str, object],
    ) -> str:
        context = execution_snapshot.get("context_snapshot")
        options = execution_snapshot.get("options", {})
        content = source_snapshot.get("content_snapshot")
        values: dict[str, str] = {
            "test_point": cls._json(content),
            "test_point_snapshot": cls._json(source_snapshot),
            "source_snapshot": cls._json(source_snapshot),
            "context_snapshot": cls._json(context),
            "requirement_context": cls._json(context),
            "business_rules": cls._json(
                context.get("business_rules", []) if isinstance(context, dict) else []
            ),
            "options": cls._json(options),
            "generation_profile": str(execution_snapshot.get("generation_profile", "default")),
            "snapshot_id": str(source_snapshot.get("snapshot_id", "")),
            "point_key": str(source_snapshot.get("point_key", "")),
            "context_sha256": str(execution_snapshot.get("context_sha256", "")),
        }

        def replace(match: re.Match[str]) -> str:
            name = match.group(1)
            if name not in values:
                raise ProviderResponseError(f"Prompt contains an unsupported variable: {name}")
            return values[name]

        rendered = cls._VARIABLE.sub(replace, template)
        if "{{" in rendered or "}}" in rendered:
            raise ProviderResponseError("Prompt contains an invalid variable expression")
        return rendered

    async def execute(
        self,
        *,
        organization_id: UUID,
        execution_snapshot: dict[str, object],
    ) -> dict[str, object]:
        if execution_snapshot.get("business_type") != "test_case_generation":
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Task snapshot business_type is not test_case_generation",
                retryable=False,
            )
        missing = [key for key in self._REQUIRED_FIELDS if key not in execution_snapshot]
        if missing:
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Task execution snapshot is incomplete",
                retryable=False,
            )
        prompt = execution_snapshot.get("prompt_text")
        snapshots = execution_snapshot.get("source_snapshots")
        if not isinstance(prompt, str) or not prompt.strip() or not isinstance(snapshots, list):
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Task prompt or source snapshots are invalid",
                retryable=False,
            )

        frozen_context = await self._load_frozen_context(
            organization_id=organization_id,
            execution_snapshot=execution_snapshot,
        )
        frozen_execution_snapshot = {
            **execution_snapshot,
            "context_snapshot": frozen_context,
        }
        results: list[dict[str, object]] = []
        seen_ids: set[str] = set()
        for source_snapshot in snapshots:
            if not isinstance(source_snapshot, dict):
                raise ProviderExecutionError(
                    "AI_EXECUTION_SNAPSHOT_INVALID",
                    "A source snapshot entry is invalid",
                    retryable=False,
                )
            snapshot_id = source_snapshot.get("snapshot_id")
            if not isinstance(snapshot_id, str) or not snapshot_id or snapshot_id in seen_ids:
                raise ProviderExecutionError(
                    "AI_EXECUTION_SNAPSHOT_INVALID",
                    "Source snapshot identifiers must be present and unique",
                    retryable=False,
                )
            seen_ids.add(snapshot_id)
            try:
                frozen_source = await self._load_frozen_snapshot(
                    organization_id=organization_id,
                    execution_snapshot=frozen_execution_snapshot,
                    metadata=source_snapshot,
                )
                rendered = self._render_prompt(
                    prompt,
                    execution_snapshot=frozen_execution_snapshot,
                    source_snapshot=frozen_source,
                )
                messages: list[dict[str, object]] = [
                    {
                        "role": "system",
                        "content": (
                            "You are a senior game test analyst. Generate candidate test cases "
                            "only for the single supplied immutable TestPoint snapshot. Return one "
                            "JSON object with exactly a candidates array; the array may be empty "
                            "when no legitimate test case can be derived. Each candidate must "
                            "contain title, objective, priority, preconditions, steps, and "
                            "postconditions; each step must contain step_no, action, and its own "
                            "expected_result. Include test_data only when useful. Step numbers "
                            "must start at 1 and be continuous. Every expected_result must be "
                            "observable and correspond to that step's action. Do not invent UI "
                            "paths, accounts, values, configuration, or system behavior absent "
                            "from the source snapshot and frozen requirements. Do not split or "
                            "duplicate cases to inflate quantity. Return JSON only, without "
                            "Markdown fences."
                        ),
                    },
                    {"role": "user", "content": rendered},
                ]
                attempt_history: list[dict[str, object]] = []
                completion = None
                raw_output: object = {"_invalid_json": True}
                validation: dict[str, object] = {}
                for generation_attempt in range(1, self.MAX_GENERATION_ATTEMPTS + 1):
                    try:
                        async with self.session_factory() as session:
                            completion = await AIModelExecutionService(
                                session, self.secret_store, self.registry
                            ).complete_snapshot(
                                organization_id=organization_id,
                                execution_snapshot=frozen_execution_snapshot,
                                messages=messages,
                            )
                    except ProviderExecutionError:
                        # Provider/infrastructure failures remain owned by Worker retry policy.
                        raise

                    try:
                        raw_output = json.loads(completion.content)
                    except (json.JSONDecodeError, TypeError):
                        raw_output = {"_invalid_json": True}
                    if not isinstance(raw_output, (dict, list)):
                        raw_output = {"_invalid_response_type": type(raw_output).__name__}

                    source_projection = {
                        "snapshot_id": str(frozen_source.get("snapshot_id", "")),
                        "source_test_point_id": str(frozen_source.get("source_test_point_id", "")),
                        "source_test_point_version_id": str(
                            frozen_source.get("source_test_point_version_id", "")
                        ),
                        "point_key": str(frozen_source.get("point_key", "")),
                        "content_sha256": str(frozen_source.get("content_sha256", "")),
                        "content_snapshot": frozen_source.get("content_snapshot"),
                    }
                    validation = self.validator.validate(
                        raw_output,
                        source_snapshot=source_projection,
                        requirement_context=frozen_context,
                    )
                    attempt_history.append(
                        {
                            "attempt": generation_attempt,
                            "passed": validation.get("passed") is True,
                            "errors": validation.get("errors", []),
                            "provider_request_id": completion.request_id,
                            "usage": completion.usage,
                        }
                    )
                    if validation.get("passed") is True:
                        break

                    errors = validation.get("errors")
                    repairable_errors = (
                        [
                            error
                            for error in errors
                            if isinstance(error, dict)
                            and not str(error.get("code", "")).startswith("SOURCE_")
                        ]
                        if isinstance(errors, list)
                        else []
                    )
                    if not repairable_errors or generation_attempt >= self.MAX_GENERATION_ATTEMPTS:
                        break
                    correction = json.dumps(
                        repairable_errors, ensure_ascii=False, separators=(",", ":")
                    )[:6000]
                    messages = [
                        *messages,
                        {
                            "role": "assistant",
                            "content": completion.content,
                        },
                        {
                            "role": "user",
                            "content": (
                                "上一次输出未通过确定性校验。请根据以下校验错误重新生成完整 JSON，"
                                "不要解释、不要只输出补丁。不得改变来源测试点或需求含义。\n"
                                f"校验错误：{correction}"
                            ),
                        },
                    ]
            except ProviderExecutionError as exc:
                if exc.retryable:
                    raise
                results.append(
                    {
                        "snapshot_id": snapshot_id,
                        "raw_output": {"_item_execution_error": exc.code},
                        "raw_content": "",
                        "usage": {},
                        "provider_request_id": None,
                        "finish_reason": None,
                        "execution_error": {"code": exc.code, "message": str(exc)},
                    }
                )
                continue

            assert completion is not None
            results.append(
                {
                    "snapshot_id": snapshot_id,
                    "raw_output": raw_output,
                    "raw_content": completion.content,
                    "usage": completion.usage,
                    "provider_request_id": completion.request_id,
                    "finish_reason": completion.finish_reason,
                    "generation_attempts": attempt_history,
                    "generation_attempt_count": len(attempt_history),
                    "executor_validation": validation,
                }
            )

        return {
            "business_type": "test_case_generation",
            "batch_id": str(execution_snapshot.get("batch_id", "")),
            "prompt_version_id": str(execution_snapshot.get("prompt_version_id", "")),
            "model_config_id": str(execution_snapshot.get("model_config_id", "")),
            "context_sha256": str(execution_snapshot.get("context_sha256", "")),
            "snapshot_results": results,
        }
