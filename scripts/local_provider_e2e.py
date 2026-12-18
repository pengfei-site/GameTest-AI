#!/usr/bin/env python3
"""Run one real DeepSeek-backed requirement-analysis task against the local E2E stack."""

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
# Keep aligned with RequirementAnalysisTaskExecutor's bounded correction loop.
MAX_REQUIREMENT_ANALYSIS_GENERATION_ATTEMPTS = 3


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
        "AND endpoint_key = 'requirements.analysis.create' "
        f"AND idempotency_key = '{idempotency_key}'",
    )
    if idempotency_count != "1":
        raise RuntimeError("Expected exactly one matching IdempotencyRecord")
    print("[验收] AITask / Attempt / Outbox / IdempotencyRecord 数据一致")


def verify_clarification_flow(
    api: API, project_id: str, analysis_id: str, questions: list[dict[str, Any]]
) -> str:
    """Exercise the real clarification API, revision conflict, and readiness gate."""
    if len(questions) != 1:
        raise RuntimeError(
            "The disposable clarification fixture must produce exactly one question; "
            f"got {len(questions)}"
        )

    question_id = str(questions[0]["id"])
    question_path = (
        f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions/{question_id}"
    )
    readiness_path = (
        f"/api/v1/projects/{project_id}/analyses/{analysis_id}/generation-readiness"
    )
    initial_readiness = data(api.request("GET", readiness_path))
    initial_revision = int(initial_readiness["clarification_revision"])
    if initial_readiness["can_generate_test_points"] is not False:
        raise RuntimeError("Unresolved clarification question did not block generation")
    if not any(
        blocker.get("code") == "UNRESOLVED_QUESTIONS"
        for blocker in initial_readiness.get("blockers", [])
    ):
        raise RuntimeError("Readiness response is missing the unresolved-question blocker")

    initial_events = data(api.request("GET", f"{question_path}/events"))
    if initial_events:
        raise RuntimeError("Fresh E2E clarification question unexpectedly has prior events")

    resolution_text = (
        "本地 E2E 测试决策：每次补发邀请都创建新的唯一 token；补发成功后立即使原邀请失效。"
    )
    created_event = data(api.request(
        "POST",
        f"{question_path}/resolution-events",
        payload={
            "action": "resolved",
            "resolution_text": resolution_text,
            "comment": "Disposable local E2E fixture decision; not production requirement data.",
            "expected_clarification_revision": initial_revision,
        },
        expected=(201,),
    ))
    if created_event.get("action") != "resolved":
        raise RuntimeError("Clarification resolution event was not persisted as resolved")
    if int(created_event.get("revision_no", -1)) != initial_revision + 1:
        raise RuntimeError("Clarification event did not advance the expected revision")

    persisted_events = data(api.request("GET", f"{question_path}/events"))
    if len(persisted_events) != 1 or persisted_events[0].get("id") != created_event.get("id"):
        raise RuntimeError("Clarification event history did not persist the appended event")

    stale = api.request(
        "POST",
        f"{question_path}/resolution-events",
        payload={
            "action": "revised",
            "resolution_text": "This stale revision must not overwrite the decision.",
            "comment": "Expected 409 conflict probe.",
            "expected_clarification_revision": initial_revision,
        },
        expected=(409,),
    )
    if stale.get("error", {}).get("code") != "CLARIFICATION_REVISION_CONFLICT":
        raise RuntimeError("Stale clarification revision did not return the stable 409 conflict")

    final_readiness = data(api.request("GET", readiness_path))
    if final_readiness.get("can_generate_test_points") is not True:
        raise RuntimeError("Resolved clarification did not unlock TestPoint readiness")
    if int(final_readiness.get("clarification_revision", -1)) != initial_revision + 1:
        raise RuntimeError("Readiness did not return the persisted clarification revision")

    final_questions = data(api.request(
        "GET", f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions"
    ))
    resolved = next((item for item in final_questions if str(item.get("id")) == question_id), None)
    if resolved is None or resolved.get("current_status") != "confirmed":
        raise RuntimeError("Question list did not reflect the persisted resolved status")

    final_events = data(api.request("GET", f"{question_path}/events"))
    if len(final_events) != 1:
        raise RuntimeError("Stale 409 request unexpectedly appended a clarification event")

    print(
        "[验收] 真实需求确认 API：事件持久化、revision 递增、旧 revision 返回 409、"
        "readiness 阻断解除均通过"
    )
    return question_id


def check_clarification_database(
    args: argparse.Namespace, *, analysis_id: str, question_id: str
) -> None:
    event_count = database_query(
        args,
        "SELECT count(*) FROM question_resolution_events "
        f"WHERE analysis_id = '{analysis_id}'::uuid "
        f"AND question_id = '{question_id}'::uuid",
    )
    revision = database_query(
        args,
        "SELECT clarification_revision FROM requirement_analyses "
        f"WHERE id = '{analysis_id}'::uuid",
    )
    if event_count != "1" or revision != "1":
        raise RuntimeError(
            "PostgreSQL clarification persistence mismatch "
            f"(events={event_count}, revision={revision})"
        )
    print("[验收] PostgreSQL 已持久化 1 条确认事件，Analysis clarification_revision=1")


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
            else:
                # This database is dedicated to local E2E. Keep the existing
                # test identity's password aligned with E2E_PASSWORD so login
                # remains deterministic across repeated runs.
                user.password_hash = hash_password(credentials["password"])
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
        "LOCAL_E2E_POSTGRES_BOOTSTRAP_PASSWORD",
        "LOCAL_E2E_MIGRATOR_PASSWORD",
    ):
        env.pop(setting_name, None)
    env["APP_SETTINGS_FILE"] = str(args.env_file.resolve())
    database = os.environ.get("LOCAL_E2E_POSTGRES_DB", "gametest_ai_e2e")
    if database != "gametest_ai_e2e":
        raise RuntimeError("Refusing privileged E2E identity bootstrap outside gametest_ai_e2e")
    user = os.environ.get("LOCAL_E2E_ADMIN_USER", "gametest_admin")
    password_value = required_env("LOCAL_E2E_ADMIN_PASSWORD")
    port = os.environ.get("LOCAL_E2E_POSTGRES_PORT", "55432")
    from urllib.parse import quote

    # The runtime role is intentionally read/write-restricted. Use the isolated
    # E2E database administrator only for this local test-identity bootstrap.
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
        # Surface a short, redacted diagnostic instead of hiding the cause.
        diagnostic = (result.stderr or result.stdout or "").strip().splitlines()
        safe_lines = diagnostic[-8:]
        secrets_to_redact = (
            password,
            os.environ.get("LOCAL_E2E_POSTGRES_PASSWORD", ""),
            os.environ.get("LOCAL_E2E_ADMIN_PASSWORD", ""),
            os.environ.get("LOCAL_E2E_POSTGRES_BOOTSTRAP_PASSWORD", ""),
            os.environ.get("LOCAL_E2E_MIGRATOR_PASSWORD", ""),
            os.environ.get("DEEPSEEK_API_KEY", ""),
        )
        for secret in secrets_to_redact:
            if secret:
                safe_lines = [line.replace(secret, "[REDACTED]") for line in safe_lines]
        detail = " | ".join(safe_lines) if safe_lines else "no subprocess diagnostic"
        raise RuntimeError(
            "Could not bootstrap the isolated local E2E test identity: " + detail
        )
    print("[验收] 本地 E2E 测试身份已就绪")


def sync_existing_provider(api: API, api_key: str) -> None:
    organizations = data(api.request("GET", "/api/v1/me/organizations"))
    if not isinstance(organizations, list):
        raise RuntimeError("The current user organization list is invalid")

    requested_slug = os.environ.get("E2E_ORGANIZATION_SLUG", "").strip()
    if requested_slug:
        matches = [org for org in organizations if org.get("slug") == requested_slug]
    else:
        matches = [org for org in organizations if org.get("name") == "GameTest AI"]
        if not matches and len(organizations) == 1:
            matches = organizations

    if len(matches) != 1:
        raise RuntimeError(
            "Could not uniquely identify the target organization; set E2E_ORGANIZATION_SLUG in .env.local-e2e"
        )
    organization = matches[0]
    organization_id = str(organization["id"])

    catalogs = data(api.request("GET", "/api/v1/ai/providers/catalog"))
    catalog = next(
        (item for item in catalogs if item.get("code") == "openai_compatible"),
        None,
    )
    if catalog is None:
        raise RuntimeError("The OpenAI-compatible provider catalog entry is unavailable")

    providers = data(
        api.request("GET", f"/api/v1/organizations/{organization_id}/ai/providers")
    )
    matches = [
        provider
        for provider in providers
        if provider.get("display_name", "").strip().casefold() == "deepseek"
        and str(provider.get("provider_catalog_id")) == str(catalog["id"])
    ]
    if len(matches) != 1:
        raise RuntimeError(
            "Could not uniquely identify the existing DeepSeek provider in the target organization"
        )

    provider = matches[0]
    updated = data(
        api.request(
            "PATCH",
            f"/api/v1/organizations/{organization_id}/ai/providers/{provider['id']}",
            payload={"credentials": {"api_key": api_key}},
        )
    )
    if updated.get("credential_configured") is not True:
        raise RuntimeError("The existing DeepSeek provider did not confirm configured credentials")

    print("[同步] 已将 .env.local-e2e 中的 DeepSeek API Key 写入现有 Provider")
    print(f"[同步] organization_id={organization_id}")
    print(f"[同步] provider_id={provider['id']}")
    print("[同步] 未创建新组织、Provider、Model 或 Prompt；未调用真实模型")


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

    if args.sync_existing_provider:
        sync_existing_provider(api, api_key)
        return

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
            "parameters": {
                "temperature": 0.1,
                "max_tokens": 4096,
                "response_format": {"type": "json_object"},
            },
            "capabilities": {"json_mode": True},
        },
        expected=(201,),
    ))

    prompt = data(api.request(
        "POST", f"/api/v1/organizations/{organization_id}/prompts",
        payload={
            "code": f"local_requirement_analysis_{suffix}",
            "name": "Local E2E Requirement Analysis",
            "description": "Temporary prompt created by the local real-provider acceptance script",
            "business_type": "requirement_analysis",
            "template_text": (
                "Analyze the following software requirement. Return a JSON object only, "
                "with exactly these top-level keys: analysis_result (object) and questions (array). "
                "analysis_result must contain module, summary, business_rules, preconditions, states, "
                "numeric_constraints, exception_cases, and open_questions. Each business_rules item must "
                "contain rule_id, rule_text, source_text, and status (confirmed or needs_confirmation). "
                "Each questions item must contain question_key, question_text, and source_text. "
                "questions should contain only genuine ambiguities. This disposable E2E requirement "
                "deliberately leaves exactly one policy unresolved: whether a replacement invitation uses "
                "a new token and invalidates the original. Return exactly one clarification question about "
                "that policy.\n\n"
                "Requirement:\n{{requirement}}"
            ),
            "variables_schema": {"requirement": {"type": "string"}},
            "output_schema": {
                "type": "object",
                "required": ["analysis_result", "questions"],
                "properties": {
                    "analysis_result": {"type": "object"},
                    "questions": {"type": "array"},
                },
            },
            "change_summary": "Created automatically for one local DeepSeek E2E run",
        },
        expected=(201,),
    ))
    prompt_version_id = str(prompt["initial_version"]["id"])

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
                "The application shall allow a project administrator to invite a member by email. "
                "The invitation expires 72 hours after creation. An expired invitation cannot be accepted. "
                "The administrator can issue a replacement invitation. The requirement intentionally does "
                "not specify whether a replacement invitation reuses the original token or creates a new "
                "token, nor whether issuing a replacement immediately invalidates the original invitation."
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
    print(
        "[验收] 提交一个真实 DeepSeek 分析任务 "
        f"（Provider 调用预算上限：{MAX_REQUIREMENT_ANALYSIS_GENERATION_ATTEMPTS} 次，"
        "包括 Schema 校验失败后的重生成）"
    )
    created = data(api.request(
        "POST",
        f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions/{version_id}/analysis-tasks",
        payload={
            "model_config_id": model["id"],
            "prompt_version_id": prompt_version_id,
            "analysis_schema_version": "1.0",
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
    question_id = verify_clarification_flow(api, project_id, analysis_id, questions)
    check_clarification_database(
        args, analysis_id=analysis_id, question_id=question_id
    )

    check_database_consistency(
        args,
        organization_id=organization_id,
        task_id=task_id,
        idempotency_key=idempotency_key,
    )
    check_worker_logs(api_key, args)
    print("[验收] 真实 Provider E2E 通过")
    print(f"[结果] organization_id={organization_id}")
    print(f"[结果] project_id={project_id}")
    print(f"[结果] project_name={project['name']}")
    print(f"[结果] document_id={document_id}")
    print(f"[结果] document_title={document['title']}")
    print(f"[结果] document_version_id={version_id}")
    print(f"[结果] analysis_id={analysis_id}")
    print(f"[结果] question_id={question_id}")
    print(f"[结果] question_text={questions[0]['question_text']}")
    print(f"[结果] task_id={task_id}")
    print(f"[结果] task_events={len(events)}, questions={len(questions)}")
    print("[说明] PostgreSQL 数据保留在 E2E named volume；文件数据位于 backend/var/files/local-e2e；不要使用 down -v 清理。")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one real DeepSeek Provider E2E acceptance")
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--compose-file", type=Path, default=DEFAULT_COMPOSE_FILE)
    parser.add_argument(
        "--sync-existing-provider",
        action="store_true",
        help="Sync DEEPSEEK_API_KEY into the existing DeepSeek provider without running a model",
    )
    args = parser.parse_args()
    try:
        run(args)
    except (RuntimeError, KeyError, ValueError, urllib.error.URLError) as exc:
        print(f"[失败] {exc}", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
