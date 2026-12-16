from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import select, text

from app.ai_platform.execution import RequirementAnalysisTaskExecutor
from app.ai_platform.models import AIModelConfig, AIProviderCatalog, AIProviderConfig
from app.ai_platform.provider_adapters import AIModelExecutionService, ProviderExecutionError
from app.ai_platform.secrets import create_secret_store
from app.core.config import get_settings
from app.infrastructure.db import models as _models  # noqa: F401
from app.infrastructure.db.session import create_engine, create_session_factory
from app.requirements.contracts import REQUIREMENT_ANALYSIS_CONTRACT_VERSION
from app.requirements.prompt_v1 import (
    REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1,
    SYSTEM_PROMPT_V1,
    SYSTEM_PROMPT_VERSION_V1,
    USER_PROMPT_TEMPLATE_V1,
    USER_PROMPT_VERSION_V1,
    serialize_requirement_context_v1,
)

FIXTURE_DIR = (
    Path(__file__).resolve().parents[1]
    / "tests"
    / "fixtures"
    / "requirement_analysis_v1"
)
SAMPLE_ID = "G4-SAMPLE-001"
EXPECTED_SOURCE_SHA256 = "81a2e53c8de37f781dfa75234412e57a32b456aef6825546e8e7d121b094df9a"
EXPECTED_SOURCE_SIZE = 13578


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run one isolated Requirement Analysis 1.0 real-provider sample. "
            "No AITask or business analysis records are created."
        )
    )
    parser.add_argument("--organization-id", required=True, type=UUID)
    parser.add_argument("--model-config-id", type=UUID)
    parser.add_argument("--input-file", type=Path)
    parser.add_argument("--output-file", type=Path)
    parser.add_argument(
        "--list-models",
        action="store_true",
        help="List enabled organization models without calling a Provider.",
    )
    parser.add_argument(
        "--experimental-max-tokens",
        type=int,
        default=None,
        help="G4-only experimental output token budget; omitted keeps the model configuration.",
    )
    parser.add_argument(
        "--disable-thinking",
        action="store_true",
        help="G4-only experiment: disable Provider thinking mode for this request.",
    )
    parser.add_argument(
        "--confirm-send",
        action="store_true",
        help="Confirm that the frozen sample content may be sent to the configured Provider.",
    )
    args = parser.parse_args()
    if args.list_models:
        if (args.model_config_id or args.input_file or args.output_file or args.confirm_send
                or args.experimental_max_tokens is not None or args.disable_thinking):
            parser.error("--list-models cannot be combined with run options")
        return args
    if not args.model_config_id or not args.input_file or not args.output_file:
        parser.error(
            "--model-config-id, --input-file, and --output-file are required "
            "unless --list-models is used"
        )
    if args.experimental_max_tokens is not None and not 1 <= args.experimental_max_tokens <= 384000:
        parser.error("--experimental-max-tokens must be between 1 and 384000")
    if not args.confirm_send:
        parser.error(
            "A real Provider call sends the frozen requirement sample externally; "
            "pass --confirm-send"
        )
    if args.input_file.suffix.lower() != ".docx":
        parser.error("--input-file must be a .docx file")
    return args


async def _load_model_rows(session, organization_id: UUID):
    result = await session.execute(
        select(AIModelConfig, AIProviderConfig, AIProviderCatalog)
        .join(AIProviderConfig, AIProviderConfig.id == AIModelConfig.provider_config_id)
        .join(AIProviderCatalog, AIProviderCatalog.id == AIProviderConfig.provider_catalog_id)
        .where(
            AIModelConfig.organization_id == organization_id,
            AIModelConfig.is_enabled.is_(True),
            AIProviderConfig.organization_id == organization_id,
            AIProviderConfig.status == "active",
            AIProviderConfig.credential_revoked_at.is_(None),
            AIProviderCatalog.is_enabled.is_(True),
        )
        .order_by(AIProviderConfig.display_name, AIModelConfig.model_code, AIModelConfig.id)
    )
    return result.all()


def _load_frozen_sample(input_file: Path) -> tuple[bytes, str, dict[str, object]]:
    source_bytes = input_file.read_bytes()
    source_sha256 = hashlib.sha256(source_bytes).hexdigest()
    if len(source_bytes) != EXPECTED_SOURCE_SIZE or source_sha256 != EXPECTED_SOURCE_SHA256:
        raise ValueError(
            "Input DOCX does not match the frozen G4-SAMPLE-001 source identity."
        )

    manifest_path = FIXTURE_DIR / f"{SAMPLE_ID}-context.json"
    text_path = FIXTURE_DIR / f"{SAMPLE_ID}-requirement.txt"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    requirement_text = text_path.read_text(encoding="utf-8")
    expected_text_hash = manifest["extraction"]["extracted_text_sha256"]
    actual_text_hash = hashlib.sha256(requirement_text.encode("utf-8")).hexdigest()
    if (
        manifest.get("sample_id") != SAMPLE_ID
        or manifest.get("source_sha256") != EXPECTED_SOURCE_SHA256
        or manifest.get("source_size_bytes") != EXPECTED_SOURCE_SIZE
        or actual_text_hash != expected_text_hash
        or len(requirement_text) != manifest["extraction"]["extracted_text_chars"]
    ):
        raise ValueError("Frozen G4-SAMPLE-001 extraction fixture failed identity checks.")

    source_ref = manifest.get("frozen_test_source_ref")
    if not isinstance(source_ref, dict):
        raise ValueError("Frozen sample source identity is missing.")
    context: dict[str, object] = {
        "requirement_source": {
            "source_ref": source_ref,
            "content": requirement_text,
        },
        "project_context_sources": manifest.get("project_context_sources", []),
        "confirmed_clarifications": manifest.get("confirmed_clarifications", []),
    }
    return source_bytes, requirement_text, {
        "manifest": manifest,
        "context": context,
        "source_sha256": source_sha256,
        "extracted_text_sha256": actual_text_hash,
    }


def _render_user_prompt(requirement_context: str) -> str:
    marker = "{{requirement_context}}"
    if USER_PROMPT_TEMPLATE_V1.count(marker) != 1:
        raise ValueError("Canonical Requirement Analysis 1.0 User Prompt is inconsistent.")
    return USER_PROMPT_TEMPLATE_V1.replace(marker, requirement_context)


def _apply_g4_experimental_overrides(
    parameters: dict[str, object],
    *,
    max_tokens: int | None,
    disable_thinking: bool,
) -> dict[str, object]:
    effective = dict(parameters)
    if max_tokens is not None:
        effective["max_tokens"] = max_tokens
    if disable_thinking:
        effective["thinking"] = {"type": "disabled"}
    return effective


def _safe_validation_error(exc: Exception) -> str:
    # Validation diagnostics may contain provider-controlled response fragments
    # or arbitrary exception details. Never include the exception text in audit.
    return "Provider response validation failed; details omitted for safety."


def _safe_model_parameters(parameters: dict[str, object]) -> dict[str, object]:
    safe: dict[str, object] = {}

    temperature = parameters.get("temperature")
    if (
        isinstance(temperature, (int, float))
        and not isinstance(temperature, bool)
        and (not isinstance(temperature, float) or math.isfinite(temperature))
        and 0 <= temperature <= 2
    ):
        safe["temperature"] = temperature

    top_p = parameters.get("top_p")
    if (
        isinstance(top_p, (int, float))
        and not isinstance(top_p, bool)
        and (not isinstance(top_p, float) or math.isfinite(top_p))
        and 0 <= top_p <= 1
    ):
        safe["top_p"] = top_p

    max_tokens = parameters.get("max_tokens")
    if (
        isinstance(max_tokens, int)
        and not isinstance(max_tokens, bool)
        and 1 <= max_tokens <= 384000
    ):
        safe["max_tokens"] = max_tokens

    seed = parameters.get("seed")
    if (
        isinstance(seed, int)
        and not isinstance(seed, bool)
        and 0 <= seed <= 2_147_483_647
    ):
        safe["seed"] = seed

    # Thinking is a nested Provider parameter. Keep only its documented mode
    # discriminator; never copy arbitrary nested values into the audit record.
    thinking = parameters.get("thinking")
    if isinstance(thinking, dict):
        thinking_type = thinking.get("type")
        if isinstance(thinking_type, str) and thinking_type in {"enabled", "disabled"}:
            safe["thinking"] = {"type": thinking_type}

    return safe


def _safe_provider_request_id(value: object) -> str | None:
    if not isinstance(value, str) or not 1 <= len(value) <= 256:
        return None
    if not all(char.isascii() and (char.isalnum() or char in "._:-") for char in value):
        return None
    return value


def _safe_finish_reason(value: object) -> str | None:
    allowed = {"stop", "length", "tool_calls", "content_filter", "function_call"}
    return value if isinstance(value, str) and value in allowed else None


def _safe_provider_error_code(value: object) -> str:
    allowed = {
        "PROVIDER_AUTHENTICATION_FAILED",
        "PROVIDER_RATE_LIMITED",
        "PROVIDER_UNAVAILABLE",
        "PROVIDER_INVALID_RESPONSE",
        "PROVIDER_REQUEST_REJECTED",
        "PROVIDER_ADAPTER_UNAVAILABLE",
        "PROVIDER_CREDENTIALS_UNAVAILABLE",
        "PROVIDER_API_KEY_MISSING",
        "PROVIDER_CONFIGURATION_UNAVAILABLE",
        "PROVIDER_CREDENTIALS_REVOKED",
        "PROVIDER_BASE_URL_MISSING",
        "AI_EXECUTION_SNAPSHOT_INVALID",
        "AI_MODEL_CONFIGURATION_UNAVAILABLE",
    }
    return value if isinstance(value, str) and value in allowed else "PROVIDER_EXECUTION_FAILED"


def _safe_provider_usage(value: object) -> dict[str, int]:
    """Keep only bounded, non-negative token counters in Runner audit output."""
    if not isinstance(value, dict):
        return {}

    safe: dict[str, int] = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        item = value.get(key)
        if (
            isinstance(item, int)
            and not isinstance(item, bool)
            and 0 <= item <= 1_000_000_000
        ):
            safe[key] = item
    return safe


def _safe_provider_diagnostics(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}

    safe: dict[str, object] = {}
    for key in ("content_length", "reasoning_content_length", "reasoning_tokens"):
        item = value.get(key)
        if isinstance(item, int) and not isinstance(item, bool) and 0 <= item <= 1_000_000_000:
            safe[key] = item

    for key in ("content_blank", "reasoning_content_present"):
        item = value.get(key)
        if isinstance(item, bool):
            safe[key] = item

    message_keys = value.get("message_keys")
    if isinstance(message_keys, list):
        allowed_message_keys = {"role", "content", "reasoning_content"}
        safe["message_keys"] = sorted({
            item for item in message_keys
            if isinstance(item, str) and item in allowed_message_keys
        })

    return safe


def _prompt_sha256(messages: list[dict[str, object]], role: str) -> str:
    contents = [
        message.get("content")
        for message in messages
        if message.get("role") == role
    ]
    if len(contents) != 1 or not isinstance(contents[0], str):
        raise ValueError(f"Expected exactly one text prompt for role {role}.")
    return hashlib.sha256(contents[0].encode("utf-8")).hexdigest()


def _safe_response_format(
    parameters: dict[str, object], capabilities: dict[str, object]
) -> dict[str, str] | None:
    value = parameters.get("response_format")
    if value is None and capabilities.get("json_mode") is True:
        value = {"type": "json_object"}
    if not isinstance(value, dict):
        return None
    format_type = value.get("type")
    if not isinstance(format_type, str) or format_type not in {"json_object", "json_schema", "text"}:
        return None
    return {"type": format_type}


def _write_result(output_file: Path, result: dict[str, object]) -> None:
    output_file.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=output_file.parent,
            prefix=f".{output_file.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(serialized)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())

        # A same-directory hard link publishes the complete file atomically
        # and fails if the destination already exists (no overwrite race).
        try:
            os.link(temporary_path, output_file)
        except FileExistsError:
            raise FileExistsError(
                "Output file already exists; choose a new path to preserve prior evidence."
            ) from None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


async def _run(args: argparse.Namespace) -> int:
    # Keep the send confirmation inside the execution boundary as well as in
    # argparse: callers may construct Namespace directly and bypass the CLI.
    if not args.list_models and not args.confirm_send:
        raise ValueError(
            "A real Provider call sends the frozen requirement sample externally; "
            "pass --confirm-send"
        )

    settings = get_settings()
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            await session.execute(text("SET TRANSACTION READ ONLY"))
            rows = await _load_model_rows(session, args.organization_id)
            if args.list_models:
                print(
                    json.dumps(
                        [
                            {
                                "model_config_id": str(model.id),
                                "provider_name": provider.display_name,
                                "provider_catalog": catalog.code,
                                "adapter_key": catalog.adapter_key,
                                "model_code": model.model_code,
                            }
                            for model, provider, catalog in rows
                        ],
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                await session.rollback()
                return 0

            selected = next(
                (row for row in rows if row[0].id == args.model_config_id),
                None,
            )
            if selected is None:
                raise ValueError(
                    "Requested model is not enabled for this organization, "
                    "or its Provider credentials are inactive/revoked."
                )
            model, provider, catalog = selected
            if not provider.base_url:
                raise ValueError("Configured Provider base URL is missing.")
            if args.output_file.exists():
                raise FileExistsError(
                    "Output file already exists; choose a new path to preserve prior evidence."
                )

            _, requirement_text, sample = _load_frozen_sample(args.input_file)
            requirement_context = serialize_requirement_context_v1(sample["context"])
            messages: list[dict[str, object]] = [
                {"role": "system", "content": SYSTEM_PROMPT_V1},
                {"role": "user", "content": _render_user_prompt(requirement_context)},
            ]
            execution_snapshot: dict[str, object] = {
                "provider_config_id": str(provider.id),
                "provider_adapter_key": catalog.adapter_key,
                "provider_base_url": provider.base_url,
                "model_code": model.model_code,
                "model_parameters": _apply_g4_experimental_overrides(
                    dict(model.parameters or {}),
                    max_tokens=args.experimental_max_tokens,
                    disable_thinking=args.disable_thinking,
                ),
                "model_capabilities": dict(model.capabilities or {}),
            }
            # complete_snapshot() rolls back its read transaction, which expires ORM
            # instances. Copy audit fields before that rollback to avoid async lazy loads.
            audit_model_config_id = str(model.id)
            audit_provider_name = provider.display_name
            audit_provider_catalog = catalog.code
            audit_provider_adapter_key = catalog.adapter_key
            audit_provider_host = urlsplit(provider.base_url).hostname
            audit_model_code = model.model_code
            audit_model_parameters = _safe_model_parameters(
                dict(execution_snapshot["model_parameters"])
            )
            audit_response_format = _safe_response_format(
                dict(execution_snapshot["model_parameters"]),
                dict(execution_snapshot["model_capabilities"]),
            )
            prompt_hashes = {
                "system_prompt_sha256": _prompt_sha256(messages, "system"),
                "user_prompt_sha256": _prompt_sha256(messages, "user"),
            }

            await session.rollback()
            await session.execute(text("SET TRANSACTION READ ONLY"))
            secret_store = create_secret_store(settings)
            started_at = datetime.now(UTC)
            started = time.perf_counter()
            try:
                completion = await AIModelExecutionService(
                    session, secret_store
                ).complete_snapshot(
                    organization_id=args.organization_id,
                    execution_snapshot=execution_snapshot,
                    messages=messages,
                )
            except ProviderExecutionError as exc:
                duration_ms = round((time.perf_counter() - started) * 1000, 2)
                finished_at = datetime.now(UTC)
                failure_audit: dict[str, object] = {
                    "sample_id": SAMPLE_ID,
                    "run_type": "real_provider_requirement_analysis_v1_isolated",
                    "started_at": started_at.isoformat(),
                    "finished_at": finished_at.isoformat(),
                    "duration_ms": duration_ms,
                    "organization_id": str(args.organization_id),
                    "model_config_id": audit_model_config_id,
                    "provider_name": audit_provider_name,
                    "provider_catalog": audit_provider_catalog,
                    "provider_adapter_key": audit_provider_adapter_key,
                    "provider_host": audit_provider_host,
                    "model_code": audit_model_code,
                    "model_parameters": audit_model_parameters,
                    "response_format": audit_response_format,
                    **prompt_hashes,
                    "source_filename": args.input_file.name,
                    "source_size_bytes": EXPECTED_SOURCE_SIZE,
                    "source_sha256": sample["source_sha256"],
                    "extracted_text_sha256": sample["extracted_text_sha256"],
                    "prompt_contract_version": REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1,
                    "system_prompt_version": SYSTEM_PROMPT_VERSION_V1,
                    "user_prompt_version": USER_PROMPT_VERSION_V1,
                    "schema_version": "1.0",
                    "analysis_contract_version": REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
                    "provider_request_id": None,
                    "finish_reason": None,
                    "usage": {},
                    "provider_diagnostics": {},
                    "attempt_status": "provider_call_failed",
                    "validation_status": "not_run",
                    "error_code": _safe_provider_error_code(exc.code),
                    "error_message": "Provider execution failed; details omitted for safety.",
                    "database_access": "read_only",
                    "database_writes": False,
                    "aitask_created": False,
                    "requirement_analysis_created": False,
                    "prompt_version_registered": False,
                    "formal_contract_gate_changed": False,
                }
                _write_result(args.output_file, {
                    "audit": failure_audit,
                    "provider_response_raw": None,
                    "validated_result": None,
                })
                print(json.dumps({
                    "status": "failed",
                    "output_file": str(args.output_file.resolve()),
                    "error_code": _safe_provider_error_code(exc.code),
                    "message": "Provider execution failed; details omitted for safety.",
                    "database_writes": False,
                }, ensure_ascii=False, indent=2), file=sys.stderr)
                return 2
            except Exception:
                duration_ms = round((time.perf_counter() - started) * 1000, 2)
                finished_at = datetime.now(UTC)
                failure_audit = {
                    "sample_id": SAMPLE_ID,
                    "run_type": "real_provider_requirement_analysis_v1_isolated",
                    "started_at": started_at.isoformat(),
                    "finished_at": finished_at.isoformat(),
                    "duration_ms": duration_ms,
                    "organization_id": str(args.organization_id),
                    "model_config_id": audit_model_config_id,
                    "provider_name": audit_provider_name,
                    "provider_catalog": audit_provider_catalog,
                    "provider_adapter_key": audit_provider_adapter_key,
                    "provider_host": audit_provider_host,
                    "model_code": audit_model_code,
                    "model_parameters": audit_model_parameters,
                    "response_format": audit_response_format,
                    **prompt_hashes,
                    "source_filename": args.input_file.name,
                    "source_size_bytes": EXPECTED_SOURCE_SIZE,
                    "source_sha256": sample["source_sha256"],
                    "extracted_text_sha256": sample["extracted_text_sha256"],
                    "prompt_contract_version": REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1,
                    "system_prompt_version": SYSTEM_PROMPT_VERSION_V1,
                    "user_prompt_version": USER_PROMPT_VERSION_V1,
                    "schema_version": "1.0",
                    "analysis_contract_version": REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
                    "provider_request_id": None,
                    "finish_reason": None,
                    "usage": {},
                    "provider_diagnostics": {},
                    "attempt_status": "provider_call_failed",
                    "validation_status": "not_run",
                    "error_code": "PROVIDER_EXECUTION_FAILED",
                    "error_message": "Provider execution failed unexpectedly; details omitted for safety.",
                    "database_access": "read_only",
                    "database_writes": False,
                    "aitask_created": False,
                    "requirement_analysis_created": False,
                    "prompt_version_registered": False,
                    "formal_contract_gate_changed": False,
                }
                _write_result(args.output_file, {
                    "audit": failure_audit,
                    "provider_response_raw": None,
                    "validated_result": None,
                })
                print(json.dumps({
                    "status": "failed",
                    "output_file": str(args.output_file.resolve()),
                    "error_code": "PROVIDER_EXECUTION_FAILED",
                    "message": "Provider execution failed unexpectedly; details omitted for safety.",
                    "database_writes": False,
                }, ensure_ascii=False, indent=2), file=sys.stderr)
                return 2

            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            finished_at = datetime.now(UTC)

            validation_status = "passed"
            validation_error: str | None = None
            validated: dict[str, object] | None = None
            try:
                if _safe_provider_diagnostics(completion.diagnostics).get("content_blank") is True:
                    if _safe_finish_reason(completion.finish_reason) == "length":
                        raise ProviderExecutionError(
                            "PROVIDER_RESPONSE_TRUNCATED",
                            "Provider returned blank JSON content after reaching the output token limit.",
                            retryable=False,
                        )
                    raise ProviderExecutionError(
                        "PROVIDER_BLANK_JSON_CONTENT",
                        "Provider returned blank JSON content; inspect finish_reason, token limits, and JSON-mode output.",
                        retryable=False,
                    )
                validated = RequirementAnalysisTaskExecutor._parse_completion(
                    completion,
                    analysis_schema_version="1.0",
                    analysis_contract_version=REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
                    requirement_context=requirement_context,
                )
            except Exception as exc:
                # Parser and schema-validation failures can originate in code paths
                # beyond ProviderExecutionError; keep all such details out of audit.
                validation_status = "failed"
                validation_error = _safe_validation_error(exc)

            manifest = sample["manifest"]
            audit: dict[str, object] = {
                "sample_id": SAMPLE_ID,
                "run_type": "real_provider_requirement_analysis_v1_isolated",
                "started_at": started_at.isoformat(),
                "finished_at": finished_at.isoformat(),
                "duration_ms": duration_ms,
                "organization_id": str(args.organization_id),
                "model_config_id": audit_model_config_id,
                "provider_name": audit_provider_name,
                "provider_catalog": audit_provider_catalog,
                "provider_adapter_key": audit_provider_adapter_key,
                "provider_host": audit_provider_host,
                "model_code": audit_model_code,
                "model_parameters": audit_model_parameters,
                "response_format": audit_response_format,
                **prompt_hashes,
                "attempt_status": "provider_call_succeeded",
                "source_filename": args.input_file.name,
                "source_size_bytes": EXPECTED_SOURCE_SIZE,
                "source_sha256": sample["source_sha256"],
                "extracted_text_sha256": sample["extracted_text_sha256"],
                "extraction_method": manifest["extraction"]["method"],
                "extracted_text_characters": len(requirement_text),
                "prompt_contract_version": REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1,
                "system_prompt_version": SYSTEM_PROMPT_VERSION_V1,
                "user_prompt_version": USER_PROMPT_VERSION_V1,
                "schema_version": "1.0",
                "analysis_contract_version": REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
                "provider_request_id": _safe_provider_request_id(completion.request_id),
                "finish_reason": _safe_finish_reason(completion.finish_reason),
                "usage": _safe_provider_usage(completion.usage),
                "provider_diagnostics": _safe_provider_diagnostics(completion.diagnostics),
                "validation_status": validation_status,
                "validation_error": validation_error,
                "database_access": "read_only",
                "database_writes": False,
                "aitask_created": False,
                "requirement_analysis_created": False,
                "prompt_version_registered": False,
                "formal_contract_gate_changed": False,
            }
            result: dict[str, object] = {
                "audit": audit,
                "provider_response_raw": completion.content,
                "validated_result": validated,
            }
            _write_result(args.output_file, result)
            print(
                json.dumps(
                    {
                        "status": "success" if validation_status == "passed" else "validation_failed",
                        "output_file": str(args.output_file.resolve()),
                        "provider_request_id": _safe_provider_request_id(completion.request_id),
                        "finish_reason": _safe_finish_reason(completion.finish_reason),
                        "usage": _safe_provider_usage(completion.usage),
                        "provider_diagnostics": _safe_provider_diagnostics(completion.diagnostics),
                        "duration_ms": duration_ms,
                        "schema_version": "1.0",
                        "validation_status": validation_status,
                        "database_writes": False,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0 if validation_status == "passed" else 3
    finally:
        await engine.dispose()


def main() -> int:
    args = _arguments()
    try:
        return asyncio.run(_run(args))
    except ProviderExecutionError:
        # Provider error codes and messages may originate outside this process.
        # Do not echo either into terminal output without an explicit safe mapping.
        print(
            json.dumps(
                {
                    "status": "failed",
                    "error_code": "PROVIDER_EXECUTION_FAILED",
                    "message": "Provider execution failed; details omitted for safety.",
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 2
    except Exception:
        # Unexpected exceptions may contain paths, URLs, request data, or credentials.
        print(
            json.dumps(
                {
                    "status": "failed",
                    "error_code": "RUNNER_EXECUTION_FAILED",
                    "message": "Runner execution failed; details omitted for safety.",
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
