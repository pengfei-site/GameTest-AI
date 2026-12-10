"""Run one real-provider V2 requirement analysis for the G4 quality gate.

This command reads an existing organization-scoped model configuration and its
encrypted provider credential. It does not create an AITask, register a PromptVersion,
write analysis data to the application database, or print provider credentials.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import select

from app.ai_platform.execution import RequirementAnalysisTaskExecutor
from app.ai_platform.models import AIModelConfig, AIProviderCatalog, AIProviderConfig
from app.ai_platform.provider_adapters import AIModelExecutionService, ProviderExecutionError
from app.ai_platform.secrets import create_secret_store
from app.core.config import get_settings
from app.infrastructure.db import models as _models  # noqa: F401
from app.infrastructure.db.session import create_engine, create_session_factory
from app.requirements.parser import parse_requirement_file
from app.requirements.prompt_v2 import SYSTEM_PROMPT_V2, USER_PROMPT_TEMPLATE_V2


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the G4 V2 prompt against a DOCX using an existing project Provider."
    )
    parser.add_argument("--organization-id", required=True, type=UUID)
    parser.add_argument("--model-config-id", type=UUID)
    parser.add_argument("--input-file", type=Path)
    parser.add_argument("--output-file", type=Path)
    parser.add_argument(
        "--list-models",
        action="store_true",
        help="List enabled models for the organization without calling a Provider.",
    )
    parser.add_argument(
        "--confirm-send",
        action="store_true",
        help="Confirm that the input document may be sent to the configured external Provider.",
    )
    args = parser.parse_args()
    if args.list_models:
        if args.model_config_id or args.input_file or args.output_file or args.confirm_send:
            parser.error("--list-models cannot be combined with run options")
        return args
    if not args.model_config_id or not args.input_file or not args.output_file:
        parser.error(
            "--model-config-id, --input-file, and --output-file are required "
            "unless --list-models is used"
        )
    if not args.confirm_send:
        parser.error(
            "A real Provider call sends extracted requirement text externally; pass --confirm-send"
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


async def _run(args: argparse.Namespace) -> int:
    settings = get_settings()
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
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
                return 0

            selected = next(
                (row for row in rows if row[0].id == args.model_config_id),
                None,
            )
            if selected is None:
                raise ValueError(
                    "The requested model is not enabled for this organization, "
                    "or its Provider credentials are inactive/revoked."
                )
            model, provider, catalog = selected

            if args.output_file.exists():
                raise FileExistsError(
                    "Output file already exists; choose a new path to preserve prior evidence."
                )
            source_bytes = args.input_file.read_bytes()
            parsed = parse_requirement_file(
                args.input_file.name,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                source_bytes,
            )
            requirement_text = parsed.extracted_text
            user_prompt = USER_PROMPT_TEMPLATE_V2.replace(
                "{{requirement}}", requirement_text
            )
            messages: list[dict[str, object]] = [
                {"role": "system", "content": SYSTEM_PROMPT_V2},
                {"role": "user", "content": user_prompt},
            ]
            snapshot: dict[str, object] = {
                "provider_config_id": str(provider.id),
                "provider_adapter_key": catalog.adapter_key,
                "provider_base_url": provider.base_url or "",
                "model_code": model.model_code,
                "model_parameters": dict(model.parameters or {}),
                "model_capabilities": dict(model.capabilities or {}),
            }

            secret_store = create_secret_store(settings)
            started_at = datetime.now(UTC)
            started = time.perf_counter()
            completion = await AIModelExecutionService(
                session, secret_store
            ).complete_snapshot(
                organization_id=args.organization_id,
                execution_snapshot=snapshot,
                messages=messages,
            )
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            finished_at = datetime.now(UTC)

            validated = RequirementAnalysisTaskExecutor._parse_completion(
                completion,
                analysis_schema_version="2.0",
                requirement_text=requirement_text,
            )
            raw_response = json.loads(completion.content)
            safe_parameters = {
                key: model.parameters[key]
                for key in ("temperature", "top_p", "max_tokens", "seed")
                if key in (model.parameters or {})
            }
            result = {
                "audit": {
                    "sample_id": "G4-SAMPLE-001",
                    "run_type": "real_provider_v2_direct_adapter",
                    "started_at": started_at.isoformat(),
                    "finished_at": finished_at.isoformat(),
                    "duration_ms": duration_ms,
                    "organization_id": str(args.organization_id),
                    "model_config_id": str(model.id),
                    "provider_name": provider.display_name,
                    "provider_catalog": catalog.code,
                    "provider_adapter_key": catalog.adapter_key,
                    "provider_host": urlsplit(provider.base_url or "").hostname,
                    "model_code": model.model_code,
                    "model_parameters": safe_parameters,
                    "source_filename": args.input_file.name,
                    "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
                    "extracted_text_sha256": hashlib.sha256(
                        requirement_text.encode("utf-8")
                    ).hexdigest(),
                    "parser_name": parsed.parser_name,
                    "parser_version": parsed.parser_version,
                    "character_count": len(requirement_text),
                    "provider_request_id": completion.request_id,
                    "finish_reason": completion.finish_reason,
                    "usage": completion.usage,
                    "schema_version": "2.0",
                    "system_prompt_version": "2",
                    "database_writes": False,
                    "aitask_created": False,
                    "prompt_version_registered": False,
                },
                "provider_response_raw": raw_response,
                "validated_analysis_result": validated["analysis_result"],
                "validated_questions": validated["questions"],
            }
            args.output_file.parent.mkdir(parents=True, exist_ok=True)
            args.output_file.write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            print(
                json.dumps(
                    {
                        "status": "success",
                        "output_file": str(args.output_file.resolve()),
                        "provider_request_id": completion.request_id,
                        "finish_reason": completion.finish_reason,
                        "usage": completion.usage,
                        "duration_ms": duration_ms,
                        "schema_version": "2.0",
                        "evidence_validation": "passed",
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
    finally:
        await engine.dispose()


def main() -> int:
    args = _arguments()
    try:
        return asyncio.run(_run(args))
    except (ProviderExecutionError, ValueError, OSError) as exc:
        code = getattr(exc, "code", None)
        print(
            json.dumps(
                {"status": "failed", "error_code": code, "message": str(exc)},
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
