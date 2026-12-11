#!/usr/bin/env python3
"""Run V2 requirement analysis and TestPoint generation through the local real Provider stack."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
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


def load_v2_requirement_prompt_contract() -> dict[str, Any]:
    """Load the canonical V2 prompt contract from the backend package."""
    python = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
    if not python.is_file():
        raise RuntimeError("Missing backend/.venv/Scripts/python.exe for V2 prompt contract")

    source = """
import json
from app.requirements.prompt_v2 import (
    PROMPT_VARIABLES_SCHEMA_V2,
    USER_PROMPT_TEMPLATE_V2,
    prompt_output_schema_v2,
)
print(json.dumps({
    "template_text": USER_PROMPT_TEMPLATE_V2,
    "variables_schema": PROMPT_VARIABLES_SCHEMA_V2,
    "output_schema": prompt_output_schema_v2(),
}, ensure_ascii=False))
"""
    env = os.environ.copy()
    for name in ("DEEPSEEK_API_KEY", "E2E_PASSWORD", "LOCAL_E2E_ADMIN_PASSWORD"):
        env.pop(name, None)
    try:
        result = subprocess.run(
            [str(python), "-c", source],
            cwd=ROOT / "backend",
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError("Could not load the canonical V2 requirement prompt contract") from None
    if result.returncode != 0:
        raise RuntimeError("Could not load the canonical V2 requirement prompt contract")
    try:
        contract = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise RuntimeError("Backend returned an invalid V2 requirement prompt contract") from None
    if not isinstance(contract, dict) or not all(
        isinstance(contract.get(key), expected)
        for key, expected in (
            ("template_text", str),
            ("variables_schema", dict),
            ("output_schema", dict),
        )
    ):
        raise RuntimeError("Backend returned an incomplete V2 requirement prompt contract")
    if "{{requirement}}" not in contract["template_text"]:
        raise RuntimeError("Canonical V2 requirement prompt is missing the requirement variable")
    if contract["variables_schema"].get("required") != ["requirement"]:
        raise RuntimeError("Canonical V2 requirement prompt variables contract is invalid")
    return contract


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
    raise RuntimeError(f"AI Task did not reach a terminal state within {timeout}s (last={last_status})")


def check_worker_logs(api_key: str, args: argparse.Namespace) -> None:
    command = [
        "docker", "compose", "--env-file", str(args.env_file),
        "-f", str(args.compose_file), "--profile", "runtime",
        "logs", "--no-color", "--tail", "2000", "api", "worker",
    ]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, check=False, timeout=30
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
        "docker", "compose", "--env-file", str(args.env_file),
        "-f", str(args.compose_file), "exec", "-T", "postgres",
        "psql", "-U", os.environ.get("LOCAL_E2E_POSTGRES_USER", "gametest_e2e"),
        "-d", os.environ.get("LOCAL_E2E_POSTGRES_DB", "gametest_ai_e2e"),
        "-At", "-c", sql,
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=20)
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
        "SELECT status FROM outbox_events "
        f"WHERE task_id = '{task_id}'::uuid ORDER BY created_at",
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
        "APP_ENV", "APP_NAME", "DATABASE_URL", "DATABASE_MIGRATION_ROLE",
        "DB_POOL_SIZE", "DB_MAX_OVERFLOW", "DB_POOL_TIMEOUT_SECONDS", "LOG_LEVEL",
        "AUTH_JWT_SECRET", "AUTH_JWT_ISSUER", "AUTH_JWT_AUDIENCE",
        "AUTH_ACCESS_TOKEN_TTL_MINUTES", "AUTH_REFRESH_TOKEN_TTL_DAYS", "AUTH_COOKIE_SECURE",
        "FILE_STORAGE_LOCAL_ROOT", "FILE_DELETED_RETENTION_DAYS",
        "AI_SECRET_ENCRYPTION_KEY", "AI_SECRET_ENCRYPTION_KEYRING",
        "AI_SECRET_ENCRYPTION_KEY_VERSION", "AI_WORKER_ID",
        "AI_WORKER_POLL_INTERVAL_SECONDS", "AI_WORKER_HEARTBEAT_INTERVAL_SECONDS",
        "AI_WORKER_LEASE_SECONDS", "AI_WORKER_MAX_ATTEMPTS", "AI_OUTBOX_POLL_INTERVAL_SECONDS",
        "AI_WORKER_PROCESS_HEARTBEAT_INTERVAL_SECONDS",
        "AI_WORKER_PROCESS_HEARTBEAT_STALE_SECONDS", "AI_METRICS_TOKEN",
        "DEEPSEEK_API_KEY", "E2E_EMAIL", "E2E_PASSWORD",
        "LOCAL_E2E_ADMIN_PASSWORD", "LOCAL_E2E_POSTGRES_BOOTSTRAP_PASSWORD",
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

    bootstrap_local_test_user(args, email, password)
    anonymous = API(base_url)
    login = data(anonymous.request(
        "POST", "/api/v1/auth/login",
        payload={"email": email, "password": password},
    ))
    token = login.get("access_token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("Login succeeded but no access token was returned")
    api = API(base_url, token)

    suffix = uuid4().hex[:10]
    organization = data(api.request(
        "POST", "/api/v1/organizations",
        payload={"name": f"Local Provider E2E {suffix}", "slug": f"provider-e2e-{suffix}"},
        expected=(201,),
    ))
    organization_id = str(organization["id"])
    project = data(api.request(
        "POST", f"/api/v1/organizations/{organization_id}/projects",
        payload={
            "name": f"DeepSeek E2E {suffix}",
            "key": f"E2E_{suffix[:8]}",
            "description": "Disposable local real-provider acceptance project",
        },
        expected=(201,),
    ))
    project_id = str(project["id"])

    catalogs = data(api.request("GET", "/api/v1/ai/providers/catalog"))
    catalog = next((item for item in catalogs if item.get("code") == "openai_compatible"), None)
    if catalog is None:
        raise RuntimeError("Enabled openai_compatible provider catalog entry was not found")

    provider = data(api.request(
        "POST", f"/api/v1/organizations/{organization_id}/ai/providers",
        payload={
            "provider_catalog_id": catalog["id"],
            "display_name": "DeepSeek Local E2E",
            "base_url": "https://api.deepseek.com",
            "credentials": {"api_key": api_key},
        },
        expected=(201,),
    ))
    if provider.get("credential_configured") is not True:
        raise RuntimeError("Provider credentials were not reported as configured")
    provider_id = str(provider["id"])

    model = data(api.request(
        "POST", f"/api/v1/organizations/{organization_id}/ai/models",
        payload={
            "provider_config_id": provider_id,
            "model_code": "deepseek-flash",
            "display_name": "DeepSeek Flash (E2E)",
            "parameters": {"temperature": 0.1, "max_tokens": 4000, "response_format": {"type": "json_object"}},
            "capabilities": {"json_mode": True},
        },
        expected=(201,),
    ))

    requirement_contract = load_v2_requirement_prompt_contract()
    analysis_prompt = data(api.request(
        "POST", f"/api/v1/organizations/{organization_id}/prompts",
        payload={
            "code": f"local_requirement_analysis_v2_{suffix}",
            "name": "Local E2E Requirement Analysis V2",
            "description": "Temporary organization-scoped V2 prompt for explicit schema admission acceptance",
            "business_type": "requirement_analysis",
            "template_text": requirement_contract["template_text"],
            "variables_schema": requirement_contract["variables_schema"],
            "output_schema": requirement_contract["output_schema"],
            "change_summary": "Created automatically for one local V2-to-TestPoint E2E run",
        },
        expected=(201,),
    ))
    analysis_prompt_version_id = str(analysis_prompt["initial_version"]["id"])

    test_point_prompt_text = """
你是一名资深软件测试分析师。请依据冻结的 Effective Requirement Context 生成可追溯的 TestPointCollection。

规则：
1. 只使用 business_rules 中 status=confirmed 的规则；不得补充、推断或改写业务事实。
2. 每个测试点的 requirement_id 必须精确等于对应 rule_id。
3. 每个测试点的 source_rule 必须逐字等于对应 rule_text。
4. 每条 confirmed 业务规则至少生成一个测试点；不得引用 needs_confirmation 规则。
5. category 只能是 positive、negative、boundary、exception、state、data；priority 只能是 P0、P1、P2、P3。
6. point_id 在本次集合内唯一。测试目标和覆盖描述必须具体、可执行，避免重复测试点。
7. 只返回 JSON 对象，顶层且仅包含 module、points；不得输出 Markdown 或解释。

冻结上下文：
{{requirement_context}}

上下文哈希：{{context_sha256}}
生成配置：{{generation_profile}}
生成选项：{{options}}
批次 ID：{{batch_id}}
分析 ID：{{analysis_id}}
""".strip()
    test_point_variables_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "requirement_context",
            "context_snapshot",
            "analysis_result",
            "business_rules",
            "resolved_questions",
            "options",
            "generation_profile",
            "context_sha256",
            "batch_id",
            "analysis_id",
        ],
        "properties": {
            "requirement_context": {"type": "object"},
            "context_snapshot": {"type": "object"},
            "analysis_result": {"type": "object"},
            "business_rules": {"type": "array", "items": {"type": "object"}},
            "resolved_questions": {"type": "array"},
            "options": {"type": "object"},
            "generation_profile": {"type": "string"},
            "context_sha256": {"type": "string", "minLength": 1},
            "batch_id": {"type": "string", "minLength": 1},
            "analysis_id": {"type": "string", "minLength": 1},
        },
    }
    point_fields = {
        "point_id": {"type": "string", "minLength": 1, "maxLength": 80},
        "requirement_id": {"type": "string", "minLength": 1},
        "category": {
            "type": "string",
            "enum": ["positive", "negative", "boundary", "exception", "state", "data"],
        },
        "title": {"type": "string", "minLength": 1},
        "test_objective": {"type": "string", "minLength": 1},
        "coverage_description": {"type": "string", "minLength": 1},
        "priority": {"type": "string", "enum": ["P0", "P1", "P2", "P3"]},
        "source_rule": {"type": "string", "minLength": 1},
    }
    test_point_output_schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["module", "points"],
        "properties": {
            "module": {"type": "string", "minLength": 1},
            "points": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": list(point_fields),
                    "properties": point_fields,
                },
            },
        },
    }
    generation_prompt = data(api.request(
        "POST", f"/api/v1/organizations/{organization_id}/prompts",
        payload={
            "code": "default",
            "name": "Local E2E TestPoint Generation",
            "description": "Organization-scoped default profile for real Provider TestPoint acceptance",
            "business_type": "test_point_generation",
            "template_text": test_point_prompt_text,
            "variables_schema": test_point_variables_schema,
            "output_schema": test_point_output_schema,
            "change_summary": "Created automatically for one local V2-to-TestPoint E2E run",
        },
        expected=(201,),
    ))
    test_point_prompt_version_id = str(generation_prompt["initial_version"]["id"])

    document = data(api.request(
        "POST", f"/api/v1/projects/{project_id}/requirement-documents",
        payload={
            "title": f"Local DeepSeek acceptance requirement {suffix}",
            "description": "Disposable test input; no production data",
        },
        expected=(201,),
    ))
    document_id = str(document["id"])
    version = data(api.request(
        "POST", f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions",
        payload={
            "extracted_text": (
                "The project administrator can create an invitation for a member by entering "
                "the member's email address. The invitation is sent to that email address. The invitation "
                "is valid for exactly 72 hours from its creation time and expires at the 72-hour boundary. "
                "An invitation that has expired cannot be accepted. After an invitation expires, the "
                "project administrator can create a replacement invitation for the same email address."
            ),
            "original_filename": "local-provider-e2e.txt",
            "content_type": "text/plain",
            "parser_name": "local-e2e",
            "parser_version": "1",
            "parse_metadata": {"source": "local-provider-e2e"},
        },
        expected=(201,),
    ))
    version_id = str(version["id"])
    if version.get("parse_status") != "succeeded":
        raise RuntimeError("Test requirement version was not created in succeeded parse state")

    idempotency_key = f"local-provider-e2e-{suffix}"
    print("[验收] 提交真实 DeepSeek V2 需求分析与 TestPoint 生成请求（预算：2 次模型调用）")
    created = data(api.request(
        "POST",
        f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions/{version_id}/analysis-tasks",
        payload={
            "model_config_id": model["id"],
            "prompt_version_id": analysis_prompt_version_id,
            "analysis_schema_version": "2.0",
        },
        headers={"Idempotency-Key": idempotency_key},
        expected=(202,),
    ))
    analysis_id = str(created["analysis"]["id"])
    task_id = str(created["task"]["id"])
    if str(created["task"].get("business_id")) != analysis_id:
        raise RuntimeError("AITask business_id does not reference the created RequirementAnalysis")
    task = wait_for_task(api, project_id, task_id, timeout)

    if task.get("status") != "succeeded":
        error_code = task.get("error_code") or "not_available"
        raise RuntimeError(f"Real Provider task did not succeed (status={task.get('status')}, code={error_code})")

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

    events = data(api.request("GET", f"/api/v1/projects/{project_id}/tasks/{task_id}/events"))
    sequence_numbers = [int(event["sequence_no"]) for event in events]
    if not sequence_numbers or sequence_numbers != sorted(set(sequence_numbers)):
        raise RuntimeError("TaskEvent sequence numbers are missing, duplicated, or not monotonic")
    if not any(event.get("event_type") in {"task.succeeded", "succeeded"} for event in events):
        # Event names are implementation-defined; a terminal event must still exist.
        if not any("succeed" in str(event.get("event_type", "")).lower() for event in events):
            raise RuntimeError("No successful terminal TaskEvent was persisted")

    questions = data(api.request(
        "GET", f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions"
    ))
    if not isinstance(questions, list):
        raise RuntimeError("Requirement analysis questions endpoint returned an invalid payload")
    if questions:
        raise RuntimeError(
            f"V2 analysis produced {len(questions)} clarification question(s); "
            "resolve them with an authorized product decision before generation"
        )
    if analysis.get("analysis_schema_version") != "2.0":
        raise RuntimeError("RequirementAnalysis was not persisted with schema version 2.0")

    analysis_result = analysis.get("analysis_result")
    if not isinstance(analysis_result, dict):
        raise RuntimeError("V2 analysis_result is not an object")
    raw_rules = analysis_result.get("business_rules")
    if not isinstance(raw_rules, list):
        raise RuntimeError("V2 analysis_result.business_rules is not an array")
    confirmed_rules = [
        rule
        for rule in raw_rules
        if isinstance(rule, dict) and rule.get("status") == "confirmed"
    ]
    confirmed_rule_ids = {
        str(rule["rule_id"])
        for rule in confirmed_rules
        if isinstance(rule.get("rule_id"), str) and rule["rule_id"]
    }
    if not confirmed_rule_ids:
        raise RuntimeError("V2 analysis produced no confirmed business rules")

    readiness = data(api.request(
        "GET",
        f"/api/v1/projects/{project_id}/analyses/{analysis_id}/generation-readiness",
    ))
    if readiness.get("can_generate_test_points") is not True:
        blocker_codes = [
            str(item.get("code", "unknown"))
            for item in readiness.get("blockers", [])
            if isinstance(item, dict)
        ]
        raise RuntimeError(
            "TestPoint generation readiness is blocked: " + ", ".join(blocker_codes)
        )

    generation_idempotency_key = f"local-test-point-generation-{suffix}"
    print("[验收] 提交第二次真实 DeepSeek 请求：TestPoint Generation")
    generation_created = data(api.request(
        "POST",
        f"/api/v1/projects/{project_id}/analyses/{analysis_id}/test-point-generation-batches",
        payload={
            "generation_profile": "default",
            "expected_clarification_revision": 0,
            "options": {
                "include_boundary_cases": True,
                "include_negative_cases": True,
            },
        },
        headers={"Idempotency-Key": generation_idempotency_key},
        expected=(202,),
    ))
    generation_task_id = str(generation_created["task_id"])
    batch_id = str(generation_created["resource_id"])
    if generation_created.get("resource_type") != "test_point_generation_batch":
        raise RuntimeError("Generation API returned an unexpected resource type")
    generation_task = wait_for_task(
        api, project_id, generation_task_id, timeout
    )
    if generation_task.get("status") != "succeeded":
        error_code = generation_task.get("error_code") or "not_available"
        raise RuntimeError(
            "Real Provider TestPoint task did not succeed "
            f"(status={generation_task.get('status')}, code={error_code})"
        )

    generation_events = data(api.request(
        "GET",
        f"/api/v1/projects/{project_id}/tasks/{generation_task_id}/events",
    ))
    generation_sequences = [
        int(event["sequence_no"]) for event in generation_events
    ]
    if not generation_sequences or generation_sequences != sorted(
        set(generation_sequences)
    ):
        raise RuntimeError(
            "TestPoint TaskEvent sequence numbers are missing, duplicated, or not monotonic"
        )
    if not any(
        "succeed" in str(event.get("event_type", "")).lower()
        for event in generation_events
    ):
        raise RuntimeError("No successful terminal TestPoint TaskEvent was persisted")

    batch = data(api.request(
        "GET",
        f"/api/v1/projects/{project_id}/test-point-generation-batches/{batch_id}",
    ))
    if batch.get("status") != "succeeded":
        raise RuntimeError(
            f"TestPoint generation batch did not succeed (status={batch.get('status')})"
        )
    if batch.get("context_schema_version") != "2.0" or not batch.get("context_sha256"):
        raise RuntimeError("TestPoint batch context schema/hash snapshot is missing")
    summary = batch.get("result_summary")
    validation = summary.get("validation") if isinstance(summary, dict) else None
    if not isinstance(validation, dict) or validation.get("result") not in {
        "passed",
        "passed_with_warnings",
    }:
        raise RuntimeError("Persisted TestPoint Validator summary is missing or unsuccessful")
    if validation.get("error_count") != 0:
        raise RuntimeError("Persisted TestPoint Validator summary contains errors")

    generated_points = data(api.request(
        "GET",
        f"/api/v1/projects/{project_id}/test-point-generation-batches/{batch_id}/test-points",
    ))
    if not isinstance(generated_points, list) or not generated_points:
        raise RuntimeError("Successful TestPoint batch contains no persisted TestPoints")
    covered_rule_ids = {
        str(point["content"]["requirement_id"])
        for point in generated_points
        if isinstance(point, dict)
        and isinstance(point.get("content"), dict)
        and isinstance(point["content"].get("requirement_id"), str)
    }
    missing_rule_ids = sorted(confirmed_rule_ids - covered_rule_ids)
    if missing_rule_ids:
        raise RuntimeError(
            "Generated TestPoints do not cover every confirmed business rule: "
            + ", ".join(missing_rule_ids)
        )

    check_database_consistency(
        args,
        organization_id=organization_id,
        task_id=task_id,
        idempotency_key=idempotency_key,
    )
    check_database_consistency(
        args,
        organization_id=organization_id,
        task_id=generation_task_id,
        idempotency_key=generation_idempotency_key,
        endpoint_key="test_points.generation_batches.create",
    )
    check_worker_logs(api_key, args)
    print("[验收] 真实 Provider V2 需求分析 -> TestPoint Generation 完整链路通过")
    print(f"[结果] organization_id={organization_id}")
    print(f"[结果] project_id={project_id}")
    print(f"[结果] document_version_id={version_id}")
    print(f"[结果] analysis_id={analysis_id}")
    print(f"[结果] analysis_task_id={task_id}")
    print(f"[结果] analysis_prompt_version_id={analysis_prompt_version_id}")
    print(f"[结果] test_point_prompt_version_id={test_point_prompt_version_id}")
    print(f"[结果] generation_batch_id={batch_id}")
    print(f"[结果] generation_task_id={generation_task_id}")
    print(
        f"[结果] analysis_events={len(events)}, questions={len(questions)}, "
        f"confirmed_rules={len(confirmed_rule_ids)}"
    )
    print(
        f"[结果] generation_events={len(generation_events)}, "
        f"test_points={len(generated_points)}, "
        f"validator={validation.get('result')}"
    )
    print("[说明] PostgreSQL 数据保留在 E2E named volume；文件数据位于 backend/var/files/local-e2e；不要使用 down -v 清理。")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one real DeepSeek Provider E2E acceptance")
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--compose-file", type=Path, default=DEFAULT_COMPOSE_FILE)
    args = parser.parse_args()
    try:
        run(args)
    except (RuntimeError, KeyError, ValueError, urllib.error.URLError) as exc:
        print(f"[失败] {exc}", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
