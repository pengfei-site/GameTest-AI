#!/usr/bin/env python3
"""Run only TestPoint Generation 1.0 against an existing RequirementAnalysis."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from local_provider_e2e import (
    API,
    check_database_consistency,
    check_test_point_task_snapshot,
    check_worker_logs,
    data,
    database_query,
    load_env_file,
    load_test_point_prompt_assets,
    required_env,
    wait_for_task,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENV = ROOT / ".env.local-e2e"
DEFAULT_COMPOSE = ROOT / "docker-compose.local-e2e.yml"
ORG = "0a729237-fbb5-410e-a627-a1835c9caee5"
PROJECT = "30e75535-c1a4-452f-a4fd-3ef7f89955e2"
ANALYSIS = "5dde3c3f-d117-40e4-a167-e53d005024a9"
TEMPLATE = "ffa6ccb5-933a-4e6e-8825-aebcf8b8e4f0"
PROFILE = "test-point-generation-1"


def db_json(args: argparse.Namespace, sql: str) -> dict[str, Any]:
    raw = database_query(args, sql)
    if not raw:
        raise RuntimeError("Expected E2E database record was not found")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise RuntimeError("E2E database query returned an invalid object")
    return value


def check_api_ready(base_url: str) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/health/ready", timeout=5) as response:
                if response.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError):
            time.sleep(2)
    raise RuntimeError("Local API did not become ready within 60 seconds")


def preflight(args: argparse.Namespace, assets: dict[str, Any]) -> None:
    analysis_id, org_id, project_id, template_id = (
        str(UUID(args.analysis_id)),
        str(UUID(args.organization_id)),
        str(UUID(args.project_id)),
        str(UUID(args.template_id)),
    )
    state = db_json(
        args,
        (
            "SELECT json_build_object("
            "'organization_id',ra.organization_id::text,'project_id',ra.project_id::text,"
            "'status',ra.status,'is_current',ra.is_current,'schema_version',ra.analysis_schema_version,"
            "'clarification_revision',ra.clarification_revision,"
            "'rules',jsonb_array_length(COALESCE(ra.analysis_result->'business_rules','[]'::jsonb)),"
            "'intents_type',jsonb_typeof(ra.analysis_result->'design_intents'),"
            "'risks_type',jsonb_typeof(ra.analysis_result->'design_risks'),"
            "'task_status',t.status,'model_enabled',mc.is_enabled,'provider_status',pc.status,"
            "'batch_count',(SELECT count(*) FROM test_point_generation_batches b "
            "WHERE b.analysis_id=ra.id)"
            ")::text FROM requirement_analyses ra JOIN ai_tasks t ON t.id=ra.ai_task_id "
            "JOIN ai_model_configs mc ON mc.id=t.model_config_id "
            "JOIN ai_provider_configs pc ON pc.id=mc.provider_config_id "
            f"WHERE ra.id='{analysis_id}'::uuid"
        ),
    )
    expected = {
        "organization_id": org_id,
        "project_id": project_id,
        "status": "succeeded",
        "is_current": True,
        "schema_version": "1.0",
        "clarification_revision": 0,
        "task_status": "succeeded",
        "model_enabled": True,
        "provider_status": "active",
        "batch_count": 0,
    }
    for key, value in expected.items():
        if state.get(key) != value:
            raise RuntimeError(f"Analysis precondition failed: {key}")
    if (
        state.get("rules", 0) < 1
        or state.get("intents_type") != "array"
        or state.get("risks_type") != "array"
    ):
        raise RuntimeError("Analysis source arrays are missing or contain no business rules")

    prompt = db_json(
        args,
        (
            "SELECT json_build_object('template_id',pt.id::text,'code',pt.code,"
            "'business_type',pt.business_type,'is_enabled',pt.is_enabled,'version_no',pv.version_no,"
            "'template_text',pv.template_text,'variables_schema',pv.variables_schema,"
            "'output_schema',pv.output_schema)::text "
            "FROM prompt_templates pt JOIN prompt_versions pv ON pv.prompt_template_id=pt.id "
            f"WHERE pt.id='{template_id}'::uuid AND pt.organization_id='{org_id}'::uuid "
            "AND pv.version_no=(SELECT max(p.version_no) FROM prompt_versions p "
            "WHERE p.prompt_template_id=pt.id)"
        ),
    )
    canonical = {
        "template_id": template_id,
        "code": PROFILE,
        "business_type": "test_point_generation",
        "is_enabled": False,
        "version_no": 1,
        "template_text": assets["template_text"],
        "variables_schema": assets["variables_schema"],
        "output_schema": assets["output_schema"],
    }
    if prompt != canonical:
        raise RuntimeError(
            "Persisted PromptVersion differs from canonical assets; no model request submitted"
        )
    print("[验收] Analysis 与 PromptVersion 完整性检查通过，现有批次数为 0")


def run(args: argparse.Namespace) -> None:
    load_env_file(args.env_file)
    args.organization_id, args.project_id = (
        str(UUID(args.organization_id)),
        str(UUID(args.project_id)),
    )
    args.analysis_id, args.template_id = str(UUID(args.analysis_id)), str(UUID(args.template_id))
    base_url = "http://127.0.0.1:8000"
    check_api_ready(base_url)
    email, password = required_env("E2E_EMAIL"), required_env("E2E_PASSWORD")
    api_key = required_env("DEEPSEEK_API_KEY")
    login = data(
        API(base_url).request(
            "POST", "/api/v1/auth/login", payload={"email": email, "password": password}
        )
    )
    token = login.get("access_token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("Login succeeded but no access token was returned")
    api = API(base_url, token)
    assets = load_test_point_prompt_assets()
    preflight(args, assets)

    analysis = data(
        api.request("GET", f"/api/v1/projects/{args.project_id}/analyses/{args.analysis_id}")
    )
    result = analysis.get("analysis_result")
    if analysis.get("status") != "succeeded" or not isinstance(result, dict):
        raise RuntimeError("Analysis API readback is not a succeeded result")
    digest = hashlib.sha256(
        json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if digest != analysis.get("analysis_sha256"):
        raise RuntimeError("RequirementAnalysis SHA-256 integrity check failed")

    enabled = data(
        api.request(
            "PATCH",
            f"/api/v1/organizations/{args.organization_id}/prompts/{args.template_id}",
            payload={"is_enabled": True},
        )
    )
    if enabled.get("is_enabled") is not True:
        raise RuntimeError("Could not enable isolated Generation 1.0 profile")
    readiness = data(
        api.request(
            "GET",
            f"/api/v1/projects/{args.project_id}/analyses/{args.analysis_id}/generation-readiness",
        )
    )
    if readiness.get("can_generate_test_points") is not True:
        raise RuntimeError("RequirementAnalysis is not ready for TestPoint generation")
    if int(readiness.get("clarification_revision", -1)) != 0:
        raise RuntimeError("Clarification revision changed; refusing stale generation")

    count = database_query(
        args,
        "SELECT count(*) FROM test_point_generation_batches "
        f"WHERE analysis_id='{args.analysis_id}'::uuid",
    )
    if count != "0":
        raise RuntimeError("A generation batch exists; refusing duplicate model request")

    idem = f"local-test-point-only-{uuid4().hex}"
    print("[验收] 提交唯一一次真实 DeepSeek TestPoint Generation 1.0 请求")
    created = data(
        api.request(
            "POST",
            f"/api/v1/projects/{args.project_id}/analyses/{args.analysis_id}/test-point-generation-batches",
            payload={
                "generation_profile": PROFILE,
                "expected_clarification_revision": int(readiness["clarification_revision"]),
            },
            headers={"Idempotency-Key": idem},
            expected=(202,),
        )
    )
    if created.get("resource_type") != "test_point_generation_batch":
        raise RuntimeError("Unexpected generation resource type")
    task_id, batch_id = str(created["task_id"]), str(created["resource_id"])
    timeout = int(os.environ.get("E2E_TIMEOUT_SECONDS", "300"))
    task = wait_for_task(api, args.project_id, task_id, timeout)
    if task.get("status") != "succeeded":
        raise RuntimeError(f"TestPoint task failed: {task.get('error_code') or task.get('status')}")

    batch = data(
        api.request(
            "GET", f"/api/v1/projects/{args.project_id}/test-point-generation-batches/{batch_id}"
        )
    )
    summary = batch.get("result_summary") or {}
    collection = summary.get("test_point_collection")
    if (
        batch.get("status") != "succeeded"
        or summary.get("output_schema_version") != "1.0"
        or not isinstance(collection, dict)
        or collection.get("schema_version") != "1.0"
        or not collection.get("modules")
        or not collection.get("test_points")
        or not isinstance(collection.get("coverage_summary"), dict)
    ):
        raise RuntimeError("Persisted batch does not satisfy TestPoint Generation 1.0")
    points = data(
        api.request(
            "GET",
            f"/api/v1/projects/{args.project_id}/test-point-generation-batches/{batch_id}/test-points",
        )
    )
    expected = collection["test_points"]
    if len(points) != len(expected):
        raise RuntimeError("TestPoint list count differs from batch collection")
    for point, content in zip(points, expected, strict=True):
        point_id = str(point["id"])
        if point.get("content") != content:
            raise RuntimeError("TestPoint list content mismatch")
        detail = data(
            api.request("GET", f"/api/v1/projects/{args.project_id}/test-points/{point_id}")
        )
        versions = data(
            api.request(
                "GET", f"/api/v1/projects/{args.project_id}/test-points/{point_id}/versions"
            )
        )
        if (
            detail.get("content") != content
            or not versions
            or versions[0].get("content") != content
        ):
            raise RuntimeError("TestPoint detail/version readback mismatch")

    events = data(api.request("GET", f"/api/v1/projects/{args.project_id}/tasks/{task_id}/events"))
    seq = [int(event["sequence_no"]) for event in events]
    if (
        not seq
        or seq != sorted(set(seq))
        or not any("succeed" in str(event.get("event_type", "")).lower() for event in events)
    ):
        raise RuntimeError("TaskEvent sequence or success terminal event check failed")
    check_database_consistency(
        args,
        organization_id=args.organization_id,
        task_id=task_id,
        idempotency_key=idem,
        endpoint_key="test_points.generation_batches.create",
    )
    check_test_point_task_snapshot(
        args,
        task_id=task_id,
        system_prompt_version=str(assets["system_prompt_version"]),
        system_prompt_sha256=str(assets["system_prompt_sha256"]),
    )
    check_worker_logs(api_key, args)
    print("[验收] 单阶段真实 Provider TestPoint Generation 1.0 E2E 通过")
    print(f"[结果] analysis_id={args.analysis_id}")
    print(f"[结果] batch_id={batch_id}")
    print(f"[结果] task_id={task_id}")
    print(f"[结果] modules={len(collection['modules'])}, test_points={len(points)}")
    print("[说明] 本脚本不创建组织/项目、不重跑需求分析；仅发起一次真实模型请求。")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV)
    parser.add_argument("--compose-file", type=Path, default=DEFAULT_COMPOSE)
    parser.add_argument("--organization-id", default=ORG)
    parser.add_argument("--project-id", default=PROJECT)
    parser.add_argument("--analysis-id", default=ANALYSIS)
    parser.add_argument("--template-id", default=TEMPLATE)
    args = parser.parse_args()
    try:
        run(args)
    except (RuntimeError, KeyError, ValueError, urllib.error.URLError) as exc:
        print(f"[失败] {exc}", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
