#!/usr/bin/env python3
"""Run real DeepSeek Requirement Analysis and TestPoint Generation 1.0 tasks locally."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENV_FILE = ROOT / ".env.local-e2e"
DEFAULT_COMPOSE_FILE = ROOT / "docker-compose.local-e2e.yml"


def load_env_file(path: Path) -> None:
    if not path.exists():
        raise SystemExit(
            f"Missing {path}. Copy .env.local-e2e.example to .env.local-e2e and fill local values."
        )
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        os.environ[key.strip()] = value


class API:
    def __init__(self, base_url: str, token: str | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token

    def request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        expected: tuple[int, ...] = (200,),
    ) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request_headers = {"Accept": "application/json"}
        if body is not None:
            request_headers["Content-Type"] = "application/json"
        if self.token:
            request_headers["Authorization"] = f"Bearer {self.token}"
        if headers:
            request_headers.update(headers)
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=body,
            headers=request_headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                status = response.status
                raw = response.read()
        except urllib.error.HTTPError as exc:
            status = exc.code
            raw = exc.read()
        except (urllib.error.URLError, TimeoutError):
            raise RuntimeError(f"{method} {path} failed to connect to the local API") from None
        if status not in expected:
            # Avoid echoing provider/API response bodies; they may contain sensitive diagnostics.
            raise RuntimeError(f"{method} {path} returned HTTP {status}; response body withheld")
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            raise RuntimeError(f"{method} {path} returned a non-JSON response") from None
        if not isinstance(parsed, dict):
            raise RuntimeError(f"{method} {path} returned an unexpected response shape")
        return parsed


def data(response: dict[str, Any]) -> Any:
    if "data" not in response:
        raise RuntimeError("API response is missing its data field")
    return response["data"]


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value or value.startswith("replace-with"):
        raise SystemExit(f"Set {name} in .env.local-e2e before running the acceptance script.")
    return value


def wait_for_task(api: API, project_id: str, task_id: str, timeout: int) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_status = "unknown"
    while time.monotonic() < deadline:
        response = api.request("GET", f"/api/v1/projects/{project_id}/tasks/{task_id}")
        task = data(response)
        last_status = str(task.get("status", "unknown"))
        print(f"[验收] AI Task 状态：{last_status}")
        if last_status in {"succeeded", "partial", "failed", "cancelled"}:
            return task
        time.sleep(2)
    raise RuntimeError(
        f"AI Task did not reach a terminal state within {timeout}s (last={last_status})"
    )


def check_worker_logs(api_key: str, args: argparse.Namespace) -> None:
    command = [
        "docker",
        "compose",
        "--env-file",
        str(args.env_file),
        "-f",
        str(args.compose_file),
        "--profile",
        "runtime",
        "logs",
        "--no-color",
        "--tail",
        "2000",
        "api",
        "worker",
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError("Could not read Docker API/Worker container logs") from None
    if result.returncode != 0:
        raise RuntimeError("Could not read Docker API/Worker container logs")
    combined = result.stdout + result.stderr
    if not combined.strip():
        raise RuntimeError("Docker API/Worker logs are empty; cannot verify secret redaction")
    if api_key in combined:
        raise RuntimeError("SECURITY FAILURE: DeepSeek API key was found in Docker API/Worker logs")
    print("[验收] Docker API/Worker 容器日志未发现 DeepSeek API Key")


def database_query(args: argparse.Namespace, sql: str) -> str:
    command = [
        "docker",
        "compose",
        "--env-file",
        str(args.env_file),
        "-f",
        str(args.compose_file),
        "exec",
        "-T",
        "postgres",
        "psql",
        "-U",
        os.environ.get("LOCAL_E2E_POSTGRES_USER", "gametest_e2e"),
        "-d",
        os.environ.get("LOCAL_E2E_POSTGRES_DB", "gametest_ai_e2e"),
        "-At",
        "-c",
        sql,
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError("Could not query the isolated E2E PostgreSQL database") from None
    if result.returncode != 0:
        raise RuntimeError("Could not query the isolated E2E PostgreSQL database")
    return result.stdout.strip()


def check_database_consistency(
    args: argparse.Namespace,
    *,
    organization_id: str,
    task_id: str,
    idempotency_key: str,
    endpoint_key: str = "requirements.analysis.create",
) -> None:
    attempt_rows = database_query(
        args,
        "SELECT status FROM ai_task_attempts "
        f"WHERE task_id = '{task_id}'::uuid ORDER BY attempt_no",
    ).splitlines()
    if attempt_rows != ["succeeded"]:
        raise RuntimeError(f"Expected exactly one succeeded AITaskAttempt; got {attempt_rows!r}")

    outbox_rows = database_query(
        args,
        f"SELECT status FROM outbox_events WHERE task_id = '{task_id}'::uuid ORDER BY created_at",
    ).splitlines()
    if not outbox_rows or any(status != "dispatched" for status in outbox_rows):
        raise RuntimeError(f"OutboxEvent rows are not all dispatched: {outbox_rows!r}")

    idempotency_count = database_query(
        args,
        "SELECT count(*) FROM idempotency_records "
        f"WHERE organization_id = '{organization_id}'::uuid "
        f"AND endpoint_key = '{endpoint_key}' "
        f"AND idempotency_key = '{idempotency_key}'",
    )
    if idempotency_count != "1":
        raise RuntimeError("Expected exactly one matching IdempotencyRecord")
    print("[验收] AITask / Attempt / Outbox / IdempotencyRecord 数据一致")


def check_test_point_task_snapshot(
    args: argparse.Namespace,
    *,
    task_id: str,
    system_prompt_version: str,
    system_prompt_sha256: str,
) -> None:
    snapshot = database_query(
        args,
        "SELECT concat_ws('|', "
        "execution_snapshot->>'generation_profile', "
        "execution_snapshot->>'output_schema_version', "
        "execution_snapshot->>'prompt_code', "
        "execution_snapshot->>'system_prompt_version', "
        "execution_snapshot->>'system_prompt_sha256') "
        "FROM ai_tasks "
        f"WHERE id = '{task_id}'::uuid",
    )
    expected = "|".join(
        (
            "test-point-generation-1",
            "1.0",
            "test-point-generation-1",
            system_prompt_version,
            system_prompt_sha256,
        )
    )
    if snapshot != expected:
        raise RuntimeError("TestPoint task execution snapshot does not match the frozen profile")
    print("[验收] Generation 1.0 Profile / Schema / System Prompt 快照冻结一致")


def bootstrap_local_test_user(args: argparse.Namespace, email: str, password: str) -> None:
    credentials_json = json.dumps({"email": email, "password": password})
    bootstrap_source = f"""
import asyncio
import json
from datetime import UTC, datetime
from sqlalchemy import select
from app.core.config import get_settings
from app.identity.models import User
from app.identity.service import hash_password
from app.infrastructure.db.session import create_engine, create_session_factory

credentials = json.loads({credentials_json!r})

async def main():
    settings = get_settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        email = credentials["email"].strip().casefold()
        async with factory() as session:
            user = await session.scalar(select(User).where(User.email_normalized == email))
            if user is None:
                session.add(User(
                    email_normalized=email,
                    password_hash=hash_password(credentials["password"]),
                    display_name="Local Provider E2E User",
                    status="active",
                    email_verified_at=datetime.now(UTC),
                ))
                await session.commit()
    finally:
        await engine.dispose()

asyncio.run(main())
"""
    env = os.environ.copy()
    for setting_name in (
        "APP_ENV",
        "APP_NAME",
        "DATABASE_URL",
        "DATABASE_MIGRATION_ROLE",
        "DB_POOL_SIZE",
        "DB_MAX_OVERFLOW",
        "DB_POOL_TIMEOUT_SECONDS",
        "LOG_LEVEL",
        "AUTH_JWT_SECRET",
        "AUTH_JWT_ISSUER",
        "AUTH_JWT_AUDIENCE",
        "AUTH_ACCESS_TOKEN_TTL_MINUTES",
        "AUTH_REFRESH_TOKEN_TTL_DAYS",
        "AUTH_COOKIE_SECURE",
        "FILE_STORAGE_LOCAL_ROOT",
        "FILE_DELETED_RETENTION_DAYS",
        "AI_SECRET_ENCRYPTION_KEY",
        "AI_SECRET_ENCRYPTION_KEYRING",
        "AI_SECRET_ENCRYPTION_KEY_VERSION",
        "AI_WORKER_ID",
        "AI_WORKER_POLL_INTERVAL_SECONDS",
        "AI_WORKER_HEARTBEAT_INTERVAL_SECONDS",
        "AI_WORKER_LEASE_SECONDS",
        "AI_WORKER_MAX_ATTEMPTS",
        "AI_OUTBOX_POLL_INTERVAL_SECONDS",
        "AI_WORKER_PROCESS_HEARTBEAT_INTERVAL_SECONDS",
        "AI_WORKER_PROCESS_HEARTBEAT_STALE_SECONDS",
        "AI_METRICS_TOKEN",
        "DEEPSEEK_API_KEY",
        "E2E_EMAIL",
        "E2E_PASSWORD",
        "LOCAL_E2E_ADMIN_PASSWORD",
        "LOCAL_E2E_POSTGRES_BOOTSTRAP_PASSWORD",
        "LOCAL_E2E_MIGRATOR_PASSWORD",
    ):
        env.pop(setting_name, None)
    env["APP_SETTINGS_FILE"] = str(args.env_file.resolve())
    user = os.environ.get("LOCAL_E2E_POSTGRES_USER", "gametest_e2e")
    password_value = os.environ.get("LOCAL_E2E_POSTGRES_PASSWORD", "")
    database = os.environ.get("LOCAL_E2E_POSTGRES_DB", "gametest_ai_e2e")
    port = os.environ.get("LOCAL_E2E_POSTGRES_PORT", "55432")
    from urllib.parse import quote

    env["DATABASE_URL"] = (
        f"postgresql+asyncpg://{quote(user, safe='')}:{quote(password_value, safe='')}"
        f"@127.0.0.1:{port}/{database}"
    )
    env["FILE_STORAGE_LOCAL_ROOT"] = str(ROOT / "backend" / "var" / "files" / "local-e2e")
    python = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
    if not python.is_file():
        raise RuntimeError("Missing backend/.venv/Scripts/python.exe for local E2E bootstrap")
    try:
        result = subprocess.run(
            [str(python), "-c", bootstrap_source],
            cwd=ROOT / "backend",
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=45,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError("Could not bootstrap the isolated local E2E test identity") from None
    if result.returncode != 0:
        raise RuntimeError("Could not bootstrap the isolated local E2E test identity")
    print("[验收] 本地 E2E 测试身份已就绪")


def load_test_point_prompt_assets() -> dict[str, Any]:
    """Load the canonical Generation 1.0 prompt assets from the backend venv."""
    python = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
    if not python.is_file():
        raise RuntimeError("Missing backend/.venv/Scripts/python.exe for prompt asset loading")
    source = """
import hashlib
import json
from app.test_points.prompt_v1 import (
    PROMPT_VARIABLES_SCHEMA_V1,
    SYSTEM_PROMPT_VERSION_V1,
    SYSTEM_PROMPT_V1,
    USER_PROMPT_TEMPLATE_V1,
    prompt_output_schema_v1,
)
print(json.dumps({
    "template_text": USER_PROMPT_TEMPLATE_V1,
    "variables_schema": PROMPT_VARIABLES_SCHEMA_V1,
    "output_schema": prompt_output_schema_v1(),
    "system_prompt_version": SYSTEM_PROMPT_VERSION_V1,
    "system_prompt_sha256": hashlib.sha256(SYSTEM_PROMPT_V1.encode("utf-8")).hexdigest(),
}, ensure_ascii=False))
"""
    try:
        result = subprocess.run(
            [str(python), "-c", source],
            cwd=ROOT / "backend",
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError(
            "Could not load canonical TestPoint Generation 1.0 prompt assets"
        ) from None
    if result.returncode != 0:
        raise RuntimeError("Could not load canonical TestPoint Generation 1.0 prompt assets")
    try:
        assets = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RuntimeError("Canonical TestPoint prompt assets were not valid JSON") from None
    if not isinstance(assets, dict) or not all(
        key in assets for key in ("template_text", "variables_schema", "output_schema")
    ):
        raise RuntimeError("Canonical TestPoint prompt assets are incomplete")
    return assets


def load_requirement_analysis_prompt_assets() -> dict[str, Any]:
    """Load the canonical Requirement Analysis 1.0 prompt assets from the backend venv."""
    python = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
    if not python.is_file():
        raise RuntimeError("Missing backend/.venv/Scripts/python.exe for prompt asset loading")
    source = """
import hashlib
import json
from app.requirements.prompt_v1 import (
    PROMPT_VARIABLES_SCHEMA_V1,
    REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1,
    SYSTEM_PROMPT_VERSION_V1,
    SYSTEM_PROMPT_V1,
    USER_PROMPT_TEMPLATE_V1,
    prompt_output_schema_v1,
    prompt_version_metadata_v1,
)
print(json.dumps({
    "template_text": USER_PROMPT_TEMPLATE_V1,
    "variables_schema": PROMPT_VARIABLES_SCHEMA_V1,
    "output_schema": prompt_output_schema_v1(),
    "system_prompt_version": SYSTEM_PROMPT_VERSION_V1,
    "system_prompt_sha256": hashlib.sha256(SYSTEM_PROMPT_V1.encode("utf-8")).hexdigest(),
    "prompt_contract_version": REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1,
    "metadata": prompt_version_metadata_v1(),
}, ensure_ascii=False))
"""
    try:
        result = subprocess.run(
            [str(python), "-c", source],
            cwd=ROOT / "backend",
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError(
            "Could not load canonical Requirement Analysis 1.0 prompt assets"
        ) from None
    if result.returncode != 0:
        raise RuntimeError("Could not load canonical Requirement Analysis 1.0 prompt assets")
    try:
        assets = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(
            "Canonical Requirement Analysis prompt assets were not valid JSON"
        ) from None
    required = (
        "template_text",
        "variables_schema",
        "output_schema",
        "system_prompt_version",
        "system_prompt_sha256",
        "prompt_contract_version",
        "metadata",
    )
    if not isinstance(assets, dict) or not all(key in assets for key in required):
        raise RuntimeError("Canonical Requirement Analysis prompt assets are incomplete")
    expected_metadata = {
        "contract_version": "requirement-analysis-1.0",
        "prompt_contract_version": assets["prompt_contract_version"],
        "schema_version": "1.0",
        "system_prompt_version": assets["system_prompt_version"],
        "user_prompt_version": "1",
    }
    if (
        assets["metadata"] != expected_metadata
        or assets["prompt_contract_version"] != "requirement-analysis-prompt-1.0"
        or assets["system_prompt_version"] != "1"
    ):
        raise RuntimeError("Canonical Requirement Analysis prompt metadata is inconsistent")
    return assets


def run(args: argparse.Namespace) -> None:
    load_env_file(args.env_file)
    base_url = "http://127.0.0.1:8000"
    timeout = int(os.environ.get("E2E_TIMEOUT_SECONDS", "240"))
    email = required_env("E2E_EMAIL")
    password = required_env("E2E_PASSWORD")
    api_key = required_env("DEEPSEEK_API_KEY")

    print("[验收] 等待本地 API 健康检查通过")
    health_deadline = time.monotonic() + 60
    while time.monotonic() < health_deadline:
        try:
            with urllib.request.urlopen(f"{base_url.rstrip('/')}/health/live", timeout=5) as health:
                if health.status == 200:
                    break
        except (urllib.error.URLError, TimeoutError):
            time.sleep(2)
    else:
        raise RuntimeError("Local API did not become healthy within 60 seconds")

    anonymous = API(base_url)
    gate_status = anonymous.request("GET", "/health/requirement-analysis-contract")
    if (
        gate_status.get("contract_version") != "requirement-analysis-1.0"
        or gate_status.get("enabled") is not True
    ):
        raise RuntimeError(
            "Requirement Analysis 1.0 gate is not explicitly enabled; "
            "stopping before creating any E2E resources"
        )
    print("[验收] Requirement Analysis 1.0 Gate 已开放，允许继续准备 E2E 资源")

    bootstrap_local_test_user(args, email, password)
    login = data(
        anonymous.request(
            "POST",
            "/api/v1/auth/login",
            payload={"email": email, "password": password},
        )
    )
    token = login.get("access_token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("Login succeeded but no access token was returned")
    api = API(base_url, token)

    suffix = uuid4().hex[:10]
    organization = data(
        api.request(
            "POST",
            "/api/v1/organizations",
            payload={"name": f"Local Provider E2E {suffix}", "slug": f"provider-e2e-{suffix}"},
            expected=(201,),
        )
    )
    organization_id = str(organization["id"])
    project = data(
        api.request(
            "POST",
            f"/api/v1/organizations/{organization_id}/projects",
            payload={
                "name": f"DeepSeek E2E {suffix}",
                "key": f"E2E_{suffix[:8]}",
                "description": "Disposable local real-provider acceptance project",
            },
            expected=(201,),
        )
    )
    project_id = str(project["id"])

    catalogs = data(api.request("GET", "/api/v1/ai/providers/catalog"))
    catalog = next((item for item in catalogs if item.get("code") == "openai_compatible"), None)
    if catalog is None:
        raise RuntimeError("Enabled openai_compatible provider catalog entry was not found")

    provider = data(
        api.request(
            "POST",
            f"/api/v1/organizations/{organization_id}/ai/providers",
            payload={
                "provider_catalog_id": catalog["id"],
                "display_name": "DeepSeek Local E2E",
                "base_url": "https://api.deepseek.com",
                "credentials": {"api_key": api_key},
            },
            expected=(201,),
        )
    )
    if provider.get("credential_configured") is not True:
        raise RuntimeError("Provider credentials were not reported as configured")
    provider_id = str(provider["id"])

    model = data(
        api.request(
            "POST",
            f"/api/v1/organizations/{organization_id}/ai/models",
            payload={
                "provider_config_id": provider_id,
                "model_code": "deepseek-flash",
                "display_name": "DeepSeek Flash (E2E)",
                "parameters": {
                    "temperature": 0.1,
                    "max_tokens": 1800,
                    "response_format": {"type": "json_object"},
                },
                "capabilities": {"json_mode": True},
            },
            expected=(201,),
        )
    )

    prompt_assets = load_requirement_analysis_prompt_assets()
    prompt = data(
        api.request(
            "POST",
            f"/api/v1/organizations/{organization_id}/prompts",
            payload={
                "code": f"local_requirement_analysis_{suffix}",
                "name": "Local E2E Requirement Analysis 1.0",
                "description": (
                    "Temporary Requirement Analysis 1.0 prompt created by the local E2E script"
                ),
                "business_type": "requirement_analysis",
                "template_text": prompt_assets["template_text"],
                "variables_schema": prompt_assets["variables_schema"],
                "output_schema": prompt_assets["output_schema"],
                "change_summary": (
                    "Registered canonical Requirement Analysis 1.0 prompt assets for local E2E"
                ),
            },
            expected=(201,),
        )
    )
    template = prompt.get("template")
    prompt_version = prompt.get("initial_version")
    if (
        not isinstance(template, dict)
        or template.get("organization_id") != organization_id
        or template.get("business_type") != "requirement_analysis"
        or template.get("is_enabled") is not True
    ):
        raise RuntimeError(
            "Registered Requirement Analysis PromptTemplate has an invalid identity or state"
        )
    if not isinstance(prompt_version, dict):
        raise RuntimeError("Requirement Analysis Prompt registration returned no initial version")
    template_id = str(template.get("id", ""))
    prompt_version_id = str(prompt_version.get("id", ""))
    if (
        not template_id
        or not prompt_version_id
        or prompt_version.get("prompt_template_id") != template_id
        or prompt_version.get("version_no") != 1
        or prompt_version.get("template_text") != prompt_assets["template_text"]
        or prompt_version.get("variables_schema") != prompt_assets["variables_schema"]
        or prompt_version.get("output_schema") != prompt_assets["output_schema"]
    ):
        raise RuntimeError(
            "Registered Requirement Analysis PromptVersion does not match the canonical 1.0 assets"
        )

    persisted_versions = data(
        api.request(
            "GET",
            f"/api/v1/organizations/{organization_id}/prompts/{template_id}/versions",
        )
    )
    if (
        not isinstance(persisted_versions, list)
        or len(persisted_versions) != 1
        or persisted_versions[0].get("id") != prompt_version_id
        or persisted_versions[0].get("prompt_template_id") != template_id
        or persisted_versions[0].get("version_no") != 1
        or persisted_versions[0].get("template_text") != prompt_assets["template_text"]
        or persisted_versions[0].get("variables_schema") != prompt_assets["variables_schema"]
        or persisted_versions[0].get("output_schema") != prompt_assets["output_schema"]
    ):
        raise RuntimeError(
            "Persisted Requirement Analysis PromptVersion readback does not match "
            "canonical 1.0 assets"
        )
    print(
        "[验收] Requirement Analysis Prompt 1.0 注册、初始版本及持久化回读核验通过 "
        f"(contract={prompt_assets['prompt_contract_version']}, "
        f"system_prompt_version={prompt_assets['system_prompt_version']}, "
        f"user_prompt_version={prompt_assets['metadata']['user_prompt_version']})"
    )

    document = data(
        api.request(
            "POST",
            f"/api/v1/projects/{project_id}/requirement-documents",
            payload={
                "title": f"Local DeepSeek acceptance requirement {suffix}",
                "description": "Disposable test input; no production data",
            },
            expected=(201,),
        )
    )
    document_id = str(document["id"])
    version = data(
        api.request(
            "POST",
            f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions",
            payload={
                "extracted_text": (
                    "The application shall allow a project administrator to invite a "
                    "member by email. The invitation must expire after 72 hours. "
                    "An expired invitation cannot be accepted, and the administrator "
                    "can issue a replacement invitation."
                ),
                "original_filename": "local-provider-e2e.txt",
                "content_type": "text/plain",
                "parser_name": "local-e2e",
                "parser_version": "1",
                "parse_metadata": {"source": "local-provider-e2e"},
            },
            expected=(201,),
        )
    )
    version_id = str(version["id"])
    if version.get("parse_status") != "succeeded":
        raise RuntimeError("Test requirement version was not created in succeeded parse state")

    idempotency_key = f"local-provider-e2e-{suffix}"
    print("[验收] 提交真实 DeepSeek 需求分析请求（总预算：2 次模型调用）")
    created = data(
        api.request(
            "POST",
            f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions/{version_id}/analysis-tasks",
            payload={
                "model_config_id": model["id"],
                "prompt_version_id": prompt_version_id,
                "analysis_contract_version": "requirement-analysis-1.0",
                "analysis_schema_version": "1.0",
            },
            headers={"Idempotency-Key": idempotency_key},
            expected=(202,),
        )
    )
    analysis_id = str(created["analysis"]["id"])
    task_id = str(created["task"]["id"])
    if str(created["task"].get("business_id")) != analysis_id:
        raise RuntimeError("AITask business_id does not reference the created RequirementAnalysis")
    task = wait_for_task(api, project_id, task_id, timeout)

    if task.get("status") != "succeeded":
        error_code = task.get("error_code") or "not_available"
        raise RuntimeError(
            f"Real Provider task did not succeed (status={task.get('status')}, code={error_code})"
        )

    analysis = data(api.request("GET", f"/api/v1/projects/{project_id}/analyses/{analysis_id}"))
    if analysis.get("status") != "succeeded":
        raise RuntimeError("RequirementAnalysis did not reach succeeded state")
    if not isinstance(analysis.get("analysis_result"), dict):
        raise RuntimeError("RequirementAnalysis result was not persisted as a JSON object")
    if not analysis.get("analysis_sha256") or not analysis.get("source_content_sha256"):
        raise RuntimeError("Analysis/source integrity hashes are missing")
    canonical_result = json.dumps(
        analysis["analysis_result"], ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    expected_analysis_sha = hashlib.sha256(canonical_result.encode("utf-8")).hexdigest()
    if analysis["analysis_sha256"] != expected_analysis_sha:
        raise RuntimeError("Persisted analysis_sha256 does not match the stored analysis result")
    if analysis["source_content_sha256"] != version.get("content_sha256"):
        raise RuntimeError("Analysis source hash does not match its frozen document version")
    analysis_result = analysis["analysis_result"]
    business_object_arrays = (
        "business_rules",
        "preconditions",
        "states",
        "state_transitions",
        "numeric_constraints",
        "exception_cases",
        "non_functional_requirements",
        "design_risks",
    )
    if any(not isinstance(analysis_result.get(name), list) for name in business_object_arrays):
        raise RuntimeError("Requirement Analysis 1.0 is missing one or more business-object arrays")
    if not isinstance(analysis_result.get("analysis_warnings"), list):
        raise RuntimeError("Requirement Analysis 1.0 analysis_warnings must be an array")
    business_rules = analysis_result["business_rules"]
    if not business_rules:
        raise RuntimeError("Requirement analysis did not produce business rules for this fixture")
    for rule in business_rules:
        if (
            not isinstance(rule, dict)
            or not isinstance(rule.get("business_rule_id"), str)
            or re.fullmatch(r"BR[0-9]{3,}", rule["business_rule_id"]) is None
            or not isinstance(rule.get("description"), str)
            or not rule["description"].strip()
        ):
            raise RuntimeError("Requirement analysis contains an invalid business rule source")

    events = data(api.request("GET", f"/api/v1/projects/{project_id}/tasks/{task_id}/events"))
    sequence_numbers = [int(event["sequence_no"]) for event in events]
    if not sequence_numbers or sequence_numbers != sorted(set(sequence_numbers)):
        raise RuntimeError("TaskEvent sequence numbers are missing, duplicated, or not monotonic")
    if not any(event.get("event_type") in {"task.succeeded", "succeeded"} for event in events):
        # Event names are implementation-defined; a terminal event must still exist.
        if not any("succeed" in str(event.get("event_type", "")).lower() for event in events):
            raise RuntimeError("No successful terminal TaskEvent was persisted")

    questions = data(
        api.request("GET", f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions")
    )
    if not isinstance(questions, list):
        raise RuntimeError("Requirement analysis questions endpoint returned an invalid payload")
    if questions:
        raise RuntimeError(
            "Requirement analysis produced clarification questions; resolve them before generation"
        )

    check_database_consistency(
        args,
        organization_id=organization_id,
        task_id=task_id,
        idempotency_key=idempotency_key,
    )

    # Register and explicitly enable only the independent Generation 1.0 profile.
    prompt_assets = load_test_point_prompt_assets()
    gen1_prompt = data(
        api.request(
            "POST",
            f"/api/v1/organizations/{organization_id}/prompts",
            payload={
                "code": "test-point-generation-1",
                "name": "TestPoint Generation 1.0 Local E2E",
                "description": "Isolated local real-provider acceptance profile",
                "business_type": "test_point_generation",
                "template_text": prompt_assets["template_text"],
                "variables_schema": prompt_assets["variables_schema"],
                "output_schema": prompt_assets["output_schema"],
                "change_summary": "Created for one isolated local real-provider E2E run",
            },
            expected=(201,),
        )
    )
    template = gen1_prompt["template"]
    if template.get("is_enabled") is not False:
        raise RuntimeError("Generation 1.0 Prompt must be disabled immediately after registration")
    template_id = str(template["id"])
    enabled = data(
        api.request(
            "PATCH",
            f"/api/v1/organizations/{organization_id}/prompts/{template_id}",
            payload={"is_enabled": True},
        )
    )
    if enabled.get("is_enabled") is not True:
        raise RuntimeError("Could not enable the isolated Generation 1.0 profile")

    readiness = data(
        api.request(
            "GET",
            f"/api/v1/projects/{project_id}/analyses/{analysis_id}/generation-readiness",
        )
    )
    if readiness.get("can_generate_test_points") is not True:
        raise RuntimeError("Requirement analysis is not ready for TestPoint generation")
    generation_idempotency_key = f"local-test-point-e2e-{suffix}"
    print("[验收] 提交第二次真实 DeepSeek 请求：TestPoint Generation 1.0（总预算：2 次模型调用）")
    generation = data(
        api.request(
            "POST",
            f"/api/v1/projects/{project_id}/analyses/{analysis_id}/test-point-generation-batches",
            payload={
                "generation_profile": "test-point-generation-1",
                "expected_clarification_revision": int(readiness["clarification_revision"]),
            },
            headers={"Idempotency-Key": generation_idempotency_key},
            expected=(202,),
        )
    )
    generation_task_id = str(generation["task_id"])
    generation_batch_id = str(generation["resource_id"])
    if generation.get("resource_type") != "test_point_generation_batch":
        raise RuntimeError("TestPoint generation API returned an unexpected resource type")
    generation_task = wait_for_task(api, project_id, generation_task_id, timeout)
    if generation_task.get("status") != "succeeded":
        error_code = generation_task.get("error_code") or "not_available"
        raise RuntimeError(
            "Real Provider TestPoint task did not succeed "
            f"(status={generation_task.get('status')}, code={error_code})"
        )

    batch = data(
        api.request(
            "GET",
            f"/api/v1/projects/{project_id}/test-point-generation-batches/{generation_batch_id}",
        )
    )
    if batch.get("status") != "succeeded":
        raise RuntimeError("TestPoint generation batch did not reach succeeded state")
    result_summary = batch.get("result_summary")
    if not isinstance(result_summary, dict) or result_summary.get("output_schema_version") != "1.0":
        raise RuntimeError("TestPoint batch did not preserve output_schema_version=1.0")
    collection = (
        result_summary.get("test_point_collection") if isinstance(result_summary, dict) else None
    )
    if (
        not isinstance(collection, dict)
        or collection.get("schema_version") != "1.0"
        or not isinstance(collection.get("modules"), list)
        or not collection["modules"]
        or not isinstance(collection.get("test_points"), list)
        or not collection["test_points"]
        or not isinstance(collection.get("coverage_summary"), dict)
    ):
        raise RuntimeError("Persisted result does not match TestPoint Generation 1.0")

    generated_points = data(
        api.request(
            "GET",
            (
                f"/api/v1/projects/{project_id}/test-point-generation-batches/"
                f"{generation_batch_id}/test-points"
            ),
        )
    )
    expected_points = collection["test_points"]
    if len(generated_points) != len(expected_points):
        raise RuntimeError("Persisted TestPoint count does not match the batch collection")
    for generated_point, expected_point in zip(generated_points, expected_points, strict=True):
        if generated_point.get("content") != expected_point:
            raise RuntimeError("TestPoint API readback differs from the generated collection")
        point_id = str(generated_point["id"])
        detail = data(api.request("GET", f"/api/v1/projects/{project_id}/test-points/{point_id}"))
        if detail.get("content") != expected_point:
            raise RuntimeError("TestPoint detail API readback differs from the generated content")
        versions = data(
            api.request("GET", f"/api/v1/projects/{project_id}/test-points/{point_id}/versions")
        )
        if not versions or versions[0].get("content") != expected_point:
            raise RuntimeError("TestPoint version history does not preserve generated content")

    generation_events = data(
        api.request(
            "GET",
            f"/api/v1/projects/{project_id}/tasks/{generation_task_id}/events",
        )
    )
    generation_sequences = [int(event["sequence_no"]) for event in generation_events]
    if not generation_sequences or generation_sequences != sorted(set(generation_sequences)):
        raise RuntimeError("TestPoint TaskEvent sequence numbers are missing or not monotonic")
    if not any(
        "succeed" in str(event.get("event_type", "")).lower() for event in generation_events
    ):
        raise RuntimeError("No successful terminal TestPoint TaskEvent was persisted")

    check_database_consistency(
        args,
        organization_id=organization_id,
        task_id=generation_task_id,
        idempotency_key=generation_idempotency_key,
        endpoint_key="test_points.generation_batches.create",
    )
    check_test_point_task_snapshot(
        args,
        task_id=generation_task_id,
        system_prompt_version=str(prompt_assets["system_prompt_version"]),
        system_prompt_sha256=str(prompt_assets["system_prompt_sha256"]),
    )
    check_worker_logs(api_key, args)
    print("[验收] 真实 Provider Requirement Analysis + TestPoint Generation 1.0 E2E 通过")
    print(f"[结果] organization_id={organization_id}")
    print(f"[结果] project_id={project_id}")
    print(f"[结果] document_version_id={version_id}")
    print(f"[结果] analysis_id={analysis_id}")
    print(f"[结果] analysis_task_id={task_id}")
    print(f"[结果] analysis_events={len(events)}, questions={len(questions)}")
    print(f"[结果] test_point_batch_id={generation_batch_id}")
    print(f"[结果] test_point_task_id={generation_task_id}")
    print(
        f"[结果] generation_1_0_modules={len(collection['modules'])}, "
        f"test_points={len(generated_points)}"
    )
    print("[结果] Generation 1.0 profile=test-point-generation-1；default Legacy profile 未修改")
    print("[说明] 共执行两次真实 Provider 请求；PostgreSQL 数据保留在 E2E named volume；")
    print("[说明] 文件数据位于 backend/var/files/local-e2e；不要使用 down -v 清理。")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run real DeepSeek Requirement Analysis and TestPoint Generation 1.0 E2E"
    )
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--compose-file", type=Path, default=DEFAULT_COMPOSE_FILE)
    parser.add_argument(
        "--execute-real-provider",
        action="store_true",
        help=(
            "Explicitly allow resource creation and real Provider requests; never used by default."
        ),
    )
    args = parser.parse_args()
    if not args.execute_real_provider:
        parser.error(
            "real Provider execution is disabled by default; pass --execute-real-provider "
            "only after the Requirement Analysis 1.0 gate has been explicitly activated"
        )
    try:
        run(args)
    except (RuntimeError, KeyError, ValueError, urllib.error.URLError) as exc:
        print(f"[失败] {exc}", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
