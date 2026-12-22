import asyncio
import base64
import hashlib
import json
import os
import subprocess
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, event, func, insert, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.config_service import AIConfigurationService, provider_secret_aad
from app.ai_platform.models import (
    AIModelConfig,
    AIProviderCatalog,
    AIProviderConfig,
    AITask,
    AITaskAttempt,
    AITaskEvent,
    IdempotencyRecord,
    OutboxEvent,
    PromptTemplate,
    PromptVersion,
)
from app.ai_platform.secrets import AESGCMSecretStore
from app.ai_platform.worker import (
    AITaskRuntime,
    AITaskWorker,
    OutboxDispatcher,
    PostgresNotifyPublisher,
)
from app.core.config import Settings
from app.identity.models import Membership, Organization, Permission, Role, RolePermission, User
from app.identity.service import hash_password
from app.infrastructure.db.session import create_engine, create_session_factory
from app.main import create_app
from app.projects.models import Project
from app.requirements.models import (
    QuestionResolutionEvent,
    RequirementAnalysis,
    RequirementAnalysisModule,
    RequirementDocument,
    RequirementDocumentVersion,
    RequirementQuestion,
)
from app.test_cases.assets import TestCaseAssetService as _TestCaseAssetService
from app.test_cases.execution import TestCaseTaskExecutor as _TestCaseTaskExecutor
from app.test_cases.models import (
    TestCase as _TestCase,
)
from app.test_cases.models import (
    TestCaseGenerationBatch as _TestCaseGenerationBatch,
)
from app.test_cases.models import (
    TestCaseGenerationItem as _TestCaseGenerationItem,
)
from app.test_cases.models import (
    TestCaseVersion as _TestCaseVersion,
)
from app.test_cases.models import (
    TestPointSnapshot as _TestPointSnapshot,
)
from app.test_cases.repository import TestCaseGenerationRepository as _TestCaseGenerationRepository
from app.test_cases.result_writer import (
    TestCaseTaskResultWriterRouter as _TestCaseTaskResultWriterRouter,
)
from app.test_cases.service import TestCaseGenerationService as _TestCaseGenerationService
from app.test_points.assets import TestPointAssetService as _TestPointAssetService
from app.test_points.execution import TestPointTaskExecutor as _TestPointTaskExecutor
from app.test_points.models import (
    TestPoint as _TestPoint,
)
from app.test_points.models import (
    TestPointGenerationBatch as _TestPointGenerationBatch,
)
from app.test_points.models import (
    TestPointVersion as _TestPointVersion,
)
from app.test_points.result_writer import (
    TestPointTaskResultWriterRouter as _TestPointTaskResultWriterRouter,
)
from db_config import get_test_database_url


def _settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
        ai_secret_encryption_key=base64.b64encode(bytes(range(32))).decode("ascii"),
        ai_configuration_audit_writes_enabled=True,
        ai_configuration_provider_writes_enabled=True,
        ai_configuration_model_writes_enabled=True,
        ai_configuration_prompt_writes_enabled=True,
    )


@pytest.fixture(autouse=True)
def _enable_legacy_configuration_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    """既有集成测试显式启用旧配置写路径；生产默认 Gate 仍保持关闭。"""
    monkeypatch.setattr(AIConfigurationService, "AUDIT_WRITES_ENABLED", True)
    monkeypatch.setattr(AIConfigurationService, "PROVIDER_WRITES_ENABLED", True)
    monkeypatch.setattr(AIConfigurationService, "MODEL_WRITES_ENABLED", True)
    monkeypatch.setattr(AIConfigurationService, "PROMPT_WRITES_ENABLED", True)


@pytest.mark.asyncio
async def test_test_point_api_http_readiness_generation_and_versioned_edit_flow() -> None:
    """验证 PostgreSQL HTTP/G6 契约、G7 Validator 聚合与专属 Worker Runtime 全链路。"""
    settings = _settings()
    provider_requests: list[dict[str, object]] = []
    g7_crash_provider_entered = threading.Event()
    g7_crash_provider_release = threading.Event()
    g7_crash_gate_enabled = threading.Event()
    provider_collection = {
        "points": [
            {
                "point_id": "TP-G6-S74-001",
                "requirement_id": "REQ-001",
                "category": "positive",
                "title": "Submit a valid refund",
                "test_objective": "Verify a valid refund request is accepted",
                "coverage_description": "A valid refund request is submitted once",
                "priority": "P1",
                "source_rule": "A refund request can be submitted.",
            }
        ],
    }
    provider_case_output = {
        "candidates": [
            {
                "title": "Submit a valid refund request",
                "preconditions": ["A user has an active account"],
                "steps": [
                    {
                        "step_no": 1,
                        "action": "Open the refund page",
                        "expected_result": "The refund page is displayed",
                    },
                    {
                        "step_no": 2,
                        "action": "Submit a valid refund request",
                        "expected_result": "The refund request is accepted",
                    },
                ],
                "objective": "Verify a valid refund request is accepted",
                "postconditions": [],
                "priority": "P1",
                "test_data": {"refund_amount": 25},
            }
        ]
    }

    class TestPointProviderHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length))
            provider_requests.append({"headers": dict(self.headers), "body": body})
            if (
                g7_crash_gate_enabled.is_set()
                and "Generate test cases from frozen TestPoint snapshots"
                in json.dumps(body, ensure_ascii=False)
                and not g7_crash_provider_entered.is_set()
            ):
                g7_crash_provider_entered.set()
                g7_crash_provider_release.wait(timeout=90)
            provider_output = (
                provider_collection if len(provider_requests) == 1 else provider_case_output
            )
            response_body = json.dumps(
                {
                    "id": "g6-s7-4-provider-response",
                    "choices": [
                        {
                            "message": {"content": json.dumps(provider_output, ensure_ascii=False)},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 100,
                        "completion_tokens": 80,
                        "total_tokens": 180,
                    },
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response_body)))
            self.end_headers()
            try:
                self.wfile.write(response_body)
            except OSError:
                # The first G7 request is intentionally interrupted by a killed Worker.
                pass

        def log_message(self, _format: str, *_args: object) -> None:
            return

    provider_server = ThreadingHTTPServer(("127.0.0.1", 0), TestPointProviderHandler)
    provider_server.daemon_threads = True
    provider_thread = threading.Thread(target=provider_server.serve_forever, daemon=True)
    provider_thread.start()
    provider_base_url = f"http://127.0.0.1:{provider_server.server_port}/v1"
    secret_store = AESGCMSecretStore.from_base64_key(
        settings.ai_secret_encryption_key.get_secret_value(),
        key_version=settings.ai_secret_encryption_key_version,
    )
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    suffix = uuid4().hex
    now = datetime.now(UTC)
    user_id, organization_id, project_id = uuid4(), uuid4(), uuid4()
    other_user_id, other_organization_id, other_project_id = uuid4(), uuid4(), uuid4()
    read_only_user_id, update_only_user_id = uuid4(), uuid4()
    same_org_other_project_id = uuid4()
    document_id, document_version_id, analysis_id, question_id = uuid4(), uuid4(), uuid4(), uuid4()
    analysis_module_id, other_module_id = uuid4(), uuid4()
    not_ready_analysis_id = uuid4()
    provider_id, model_id, template_id, prompt_version_id = uuid4(), uuid4(), uuid4(), uuid4()
    task_id, batch_id, point_id, version_id = uuid4(), uuid4(), uuid4(), uuid4()
    try:
        async with factory() as session:
            user = User(
                id=user_id,
                email_normalized=f"g6-s7-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="G6 S7 API Integration",
                status="active",
                email_verified_at=now,
            )
            organization = Organization(
                id=organization_id, name="G6 S7 API Org", slug=f"g6-s7-{suffix[:16]}"
            )
            other_user = User(
                id=other_user_id,
                email_normalized=f"g6-s7-4-other-{suffix}@example.com",
                password_hash=hash_password("Correct-Horse-Battery-12!"),
                display_name="G6 S7 Other Tenant",
                status="active",
                email_verified_at=now,
            )
            other_organization = Organization(
                id=other_organization_id,
                name="G6 S7 Other Tenant",
                slug=f"g6-s7-4-other-{suffix[:16]}",
            )
            session.add_all(
                [
                    user,
                    organization,
                    other_user,
                    other_organization,
                    User(
                        id=read_only_user_id,
                        email_normalized=f"g7-read-{suffix}@example.com",
                        password_hash=hash_password("Correct-Horse-Battery-12!"),
                        display_name="G7 Read Only",
                        status="active",
                        email_verified_at=now,
                    ),
                    User(
                        id=update_only_user_id,
                        email_normalized=f"g7-update-{suffix}@example.com",
                        password_hash=hash_password("Correct-Horse-Battery-12!"),
                        display_name="G7 Update Only",
                        status="active",
                        email_verified_at=now,
                    ),
                ]
            )
            await session.flush()
            owner_role = (
                await session.execute(
                    select(Role).where(
                        Role.code == "owner",
                        Role.organization_id.is_(None),
                        Role.is_system.is_(True),
                    )
                )
            ).scalar_one()
            read_only_role = Role(
                id=uuid4(),
                organization_id=organization_id,
                code=f"g7-read-{suffix[:12]}",
                name="G7 TestCase Read Only",
                is_system=False,
            )
            update_only_role = Role(
                id=uuid4(),
                organization_id=organization_id,
                code=f"g7-update-{suffix[:12]}",
                name="G7 TestCase Update Only",
                is_system=False,
            )
            session.add_all([read_only_role, update_only_role])
            await session.flush()
            test_point_permissions = list(
                (
                    await session.scalars(
                        select(Permission).where(
                            Permission.code.in_(
                                [
                                    "test_case.read",
                                    "test_case.update",
                                    "test_point.read",
                                    "test_point.update",
                                ]
                            )
                        )
                    )
                ).all()
            )
            permission_ids = {
                permission.code: permission.id for permission in test_point_permissions
            }
            assert set(permission_ids) == {
                "test_case.read",
                "test_case.update",
                "test_point.read",
                "test_point.update",
            }

            # Assert the migration-seeded TestPoint permission matrix itself:
            # Owner / Admin / Test Lead can edit; Tester / Viewer remain read-only.
            system_role_codes = ("owner", "admin", "test_lead", "tester", "viewer")
            system_role_rows = list(
                (
                    await session.execute(
                        select(Role.code, Permission.code)
                        .join(RolePermission, RolePermission.role_id == Role.id)
                        .join(Permission, Permission.id == RolePermission.permission_id)
                        .where(
                            Role.organization_id.is_(None),
                            Role.is_system.is_(True),
                            Role.code.in_(system_role_codes),
                            Permission.code.in_(["test_point.read", "test_point.update"]),
                        )
                    )
                ).all()
            )
            system_grants: dict[str, set[str]] = {code: set() for code in system_role_codes}
            for role_code, permission_code in system_role_rows:
                system_grants[role_code].add(permission_code)
            for role_code in ("owner", "admin", "test_lead"):
                assert system_grants[role_code] == {
                    "test_point.read",
                    "test_point.update",
                }
            for role_code in ("tester", "viewer"):
                assert system_grants[role_code] == {"test_point.read"}
            session.add_all(
                [
                    RolePermission(
                        role_id=read_only_role.id,
                        permission_id=next(
                            permission.id
                            for permission in test_point_permissions
                            if permission.code == "test_case.read"
                        ),
                    ),
                    RolePermission(
                        role_id=update_only_role.id,
                        permission_id=next(
                            permission.id
                            for permission in test_point_permissions
                            if permission.code == "test_case.update"
                        ),
                    ),
                    RolePermission(
                        role_id=read_only_role.id,
                        permission_id=permission_ids["test_point.read"],
                    ),
                    RolePermission(
                        role_id=update_only_role.id,
                        permission_id=permission_ids["test_point.update"],
                    ),
                    Membership(
                        organization_id=organization_id,
                        user_id=read_only_user_id,
                        role_id=read_only_role.id,
                        status="active",
                        joined_at=now,
                    ),
                    Membership(
                        organization_id=organization_id,
                        user_id=update_only_user_id,
                        role_id=update_only_role.id,
                        status="active",
                        joined_at=now,
                    ),
                    Membership(
                        organization_id=organization_id,
                        user_id=user_id,
                        role_id=owner_role.id,
                        status="active",
                        joined_at=now,
                    ),
                    Membership(
                        organization_id=other_organization_id,
                        user_id=other_user_id,
                        role_id=owner_role.id,
                        status="active",
                        joined_at=now,
                    ),
                    Project(
                        id=other_project_id,
                        organization_id=other_organization_id,
                        name="G6 S7-4 Other Project",
                        key=f"OT{suffix[:8].upper()}",
                        created_by=other_user_id,
                    ),
                    Project(
                        id=same_org_other_project_id,
                        organization_id=organization_id,
                        name="G6 S7 Same-Org Other Project",
                        key=f"SO{suffix[:8].upper()}",
                        created_by=user_id,
                    ),
                ]
            )
            session.add_all(
                [
                    Project(
                        id=project_id,
                        organization_id=organization_id,
                        name="G6 S7 API Project",
                        key=f"S7{suffix[:8].upper()}",
                        created_by=user_id,
                    ),
                    RequirementDocument(
                        id=document_id,
                        organization_id=organization_id,
                        project_id=project_id,
                        title="API integration requirement",
                        created_by=user_id,
                    ),
                ]
            )
            await session.flush()
            session.add(
                RequirementDocumentVersion(
                    id=document_version_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    requirement_document_id=document_id,
                    version_no=1,
                    extracted_text="A refund request can be submitted.",
                    content_sha256="a" * 64,
                    parse_status="succeeded",
                    created_by=user_id,
                )
            )
            catalog = (
                await session.execute(
                    select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
                )
            ).scalar_one()
            provider = AIProviderConfig(
                id=provider_id,
                organization_id=organization_id,
                provider_catalog_id=catalog.id,
                display_name="G6 S7 API Provider",
                base_url=provider_base_url,
                credential_secret_ref="pending-envelope",
                created_by=user_id,
            )
            session.add(provider)
            await session.flush()
            provider.credential_secret_ref = secret_store.encrypt(
                json.dumps({"api_key": "g6-s7-4-provider-key"}),
                associated_data=provider_secret_aad(organization_id, provider_id),
            )
            g7_template_id, g7_prompt_version_id = uuid4(), uuid4()
            g7_generation_profile = f"g7-test-case-{suffix[:16]}"
            session.add_all(
                [
                    AIModelConfig(
                        id=model_id,
                        organization_id=organization_id,
                        provider_config_id=provider_id,
                        model_code="g6-s7-api-model",
                        display_name="G6 S7 API Model",
                    ),
                    PromptTemplate(
                        id=template_id,
                        organization_id=organization_id,
                        code="default",
                        name="G6 S7 _TestPoint Prompt",
                        business_type="test_point_generation",
                    ),
                    PromptTemplate(
                        id=g7_template_id,
                        organization_id=None,
                        # System-level prompt codes are globally unique. Give this
                        # isolated integration-test template a per-run code rather
                        # than colliding with the seeded system "default" template.
                        code=g7_generation_profile,
                        name="G7 S7 TestCase Prompt",
                        business_type="test_case_generation",
                    ),
                ]
            )
            await session.flush()
            session.add(
                PromptVersion(
                    id=prompt_version_id,
                    organization_id=organization_id,
                    prompt_template_id=template_id,
                    version_no=1,
                    template_text="Generate test points for {{ requirement_context }}",
                    variables_schema={"type": "object"},
                    output_schema={"type": "object"},
                    created_by=user_id,
                )
            )
            await session.flush()
            session.add(
                PromptVersion(
                    id=g7_prompt_version_id,
                    organization_id=None,
                    prompt_template_id=g7_template_id,
                    version_no=1,
                    template_text="Generate test cases from frozen TestPoint snapshots",
                    variables_schema={"type": "object"},
                    output_schema={"type": "object"},
                    created_by=user_id,
                )
            )
            await session.flush()
            session.add(
                RequirementAnalysis(
                    id=analysis_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    requirement_document_id=document_id,
                    document_version_id=document_version_id,
                    revision_no=1,
                    is_current=True,
                    status="succeeded",
                    analysis_schema_version="1.0",
                    analysis_result={
                        "summary": "Refund submission",
                        "modules": [
                            {
                                "module_id": str(analysis_module_id),
                                "module_key": "REFUND",
                                "module_name": "Refund",
                                "is_other": False,
                            },
                            {
                                "module_id": str(other_module_id),
                                "module_key": "OTHER",
                                "module_name": "其他模块",
                                "is_other": True,
                            },
                        ],
                        "business_rules": [
                            {
                                "rule_id": "REQ-001",
                                "rule_text": "A refund request can be submitted.",
                                "module_id": str(analysis_module_id),
                                "module_key": "REFUND",
                                "status": "confirmed",
                            }
                        ],
                    },
                    analysis_sha256="b" * 64,
                    source_content_sha256="a" * 64,
                    model_config_id=model_id,
                    prompt_version_id=prompt_version_id,
                    clarification_revision=0,
                    created_by=user_id,
                    finished_at=now,
                )
            )
            session.add(
                RequirementAnalysis(
                    id=not_ready_analysis_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    requirement_document_id=document_id,
                    document_version_id=document_version_id,
                    revision_no=2,
                    is_current=False,
                    status="running",
                    analysis_schema_version="1.0",
                    analysis_result={},
                    analysis_sha256="f" * 64,
                    source_content_sha256="a" * 64,
                    model_config_id=model_id,
                    prompt_version_id=prompt_version_id,
                    clarification_revision=0,
                    created_by=user_id,
                )
            )
            await session.flush()
            analysis_module = RequirementAnalysisModule(
                id=analysis_module_id,
                organization_id=organization_id,
                project_id=project_id,
                analysis_id=analysis_id,
                module_key="REFUND",
                module_name="Refund",
                module_order=0,
                is_other=False,
            )
            other_module = RequirementAnalysisModule(
                id=other_module_id,
                organization_id=organization_id,
                project_id=project_id,
                analysis_id=analysis_id,
                module_key="OTHER",
                module_name="其他模块",
                module_order=1,
                is_other=True,
            )
            not_ready_module = RequirementAnalysisModule(
                id=uuid4(),
                organization_id=organization_id,
                project_id=project_id,
                analysis_id=not_ready_analysis_id,
                module_key="OTHER",
                module_name="其他模块",
                is_other=True,
            )
            session.add_all([analysis_module, other_module, not_ready_module])
            await session.flush()
            point_content = {
                "module": "Refund",
                "point_id": "TP-001",
                "requirement_id": "REQ-001",
                "category": "positive",
                "title": "Submit refund",
                "test_objective": "Verify a refund can be submitted",
                "coverage_description": "Valid refund submission",
                "priority": "P1",
                "source_rule": "A refund request can be submitted.",
            }
            source_context_snapshot = {
                "analysis_id": str(analysis_id),
                "analysis_result": {
                    "modules": [
                        {
                            "module_id": str(analysis_module_id),
                            "module_key": "REFUND",
                            "module_name": "Refund",
                            "is_other": False,
                        },
                        {
                            "module_id": str(other_module_id),
                            "module_key": "OTHER",
                            "module_name": "其他模块",
                            "is_other": True,
                        },
                    ]
                },
                "business_rules": [
                    {
                        "rule_id": "REQ-001",
                        "rule_text": "A refund request can be submitted.",
                        "module_id": str(analysis_module_id),
                        "module_key": "REFUND",
                        "status": "confirmed",
                    }
                ],
            }
            source_context_sha256 = hashlib.sha256(
                json.dumps(
                    source_context_snapshot,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()
            session.add_all(
                [
                    RequirementQuestion(
                        id=question_id,
                        organization_id=organization_id,
                        project_id=project_id,
                        analysis_id=analysis_id,
                        module_id=analysis_module.id,
                        question_no=1,
                        question_key="Q-001",
                        question_text="Can the same refund be submitted twice?",
                        question_fingerprint="c" * 64,
                    ),
                    AITask(
                        id=task_id,
                        organization_id=organization_id,
                        project_id=project_id,
                        task_type="test_point_generation",
                        status="succeeded",
                        idempotency_key=f"g6-s7-seed-{suffix}",
                        business_type="test_point_generation",
                        business_id=batch_id,
                        model_config_id=model_id,
                        prompt_version_id=prompt_version_id,
                        execution_snapshot={"business_type": "test_point_generation"},
                        created_by=user_id,
                        finished_at=now,
                    ),
                    _TestPointGenerationBatch(
                        id=batch_id,
                        organization_id=organization_id,
                        project_id=project_id,
                        document_id=document_id,
                        document_version_id=document_version_id,
                        analysis_id=analysis_id,
                        ai_task_id=task_id,
                        batch_no=1,
                        status="succeeded",
                        clarification_revision=0,
                        context_schema_version="1.0",
                        context_snapshot=source_context_snapshot,
                        context_sha256=source_context_sha256,
                        prompt_version_id=prompt_version_id,
                        model_config_id=model_id,
                        requested_by=user_id,
                        started_at=now,
                        finished_at=now,
                        result_summary={"generated_count": 1},
                    ),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    _TestPoint(
                        id=point_id,
                        organization_id=organization_id,
                        project_id=project_id,
                        generation_batch_id=batch_id,
                        point_key="TP-001",
                        current_version_id=version_id,
                        current_version_no=1,
                        current_content=point_content,
                        status="active",
                    ),
                    _TestPointVersion(
                        id=version_id,
                        organization_id=organization_id,
                        project_id=project_id,
                        test_point_id=point_id,
                        version_no=1,
                        content=point_content,
                        content_sha256=hashlib.sha256(
                            json.dumps(
                                point_content,
                                ensure_ascii=False,
                                sort_keys=True,
                                separators=(",", ":"),
                            ).encode("utf-8")
                        ).hexdigest(),
                        change_source="generated",
                        created_by=user_id,
                    ),
                ]
            )
            await session.commit()

        # G6-A: database derives module ownership from the frozen source rule.
        async with factory() as verify_module_session:
            stored_point = await verify_module_session.get(_TestPoint, point_id)
            assert stored_point is not None
            assert stored_point.analysis_id == analysis_id
            assert stored_point.module_id == analysis_module.id

        # A different valid module in the same analysis still cannot replace it.
        alternate_module = RequirementAnalysisModule(
            id=uuid4(),
            organization_id=organization_id,
            project_id=project_id,
            analysis_id=analysis_id,
            module_key="G6-IMMUTABLE-PROBE",
            module_name="G6 immutable assignment probe",
            is_other=False,
        )
        async with factory() as mutation_session:
            with pytest.raises(DBAPIError):
                async with mutation_session.begin():
                    mutation_session.add(alternate_module)
                    await mutation_session.flush()
                    await mutation_session.execute(
                        update(_TestPoint)
                        .where(_TestPoint.id == point_id)
                        .values(module_id=alternate_module.id)
                    )
        async with factory() as verify_module_session:
            unchanged_point = await verify_module_session.get(_TestPoint, point_id)
            assert unchanged_point is not None
            assert unchanged_point.analysis_id == analysis_id
            assert unchanged_point.module_id == analysis_module.id

        # Exercise DB-14 append-only guards with a complete, valid source chain.
        case_batch_id, case_task_id = uuid4(), uuid4()
        snapshot_id, item_id, case_id, case_version_id = (uuid4(), uuid4(), uuid4(), uuid4())
        case_content = {
            "title": "Submit a valid refund",
            "objective": "Verify a refund request is accepted",
            "preconditions": [],
            "steps": [
                {
                    "step_no": 1,
                    "action": "Submit refund",
                    "expected_result": "Refund is accepted",
                }
            ],
            "postconditions": [],
            "priority": "P1",
            "test_data": {},
        }
        async with factory() as session:
            session.add(
                AITask(
                    id=case_task_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    task_type="test_case_generation",
                    status="queued",
                    idempotency_key=f"g7-db14-{suffix}",
                    business_type="test_case_generation",
                    business_id=case_batch_id,
                    model_config_id=model_id,
                    prompt_version_id=prompt_version_id,
                    execution_snapshot={"business_type": "test_case_generation"},
                    created_by=user_id,
                )
            )
            session.add(
                _TestCaseGenerationBatch(
                    id=case_batch_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    document_id=document_id,
                    document_version_id=document_version_id,
                    analysis_id=analysis_id,
                    source_test_point_batch_id=batch_id,
                    ai_task_id=case_task_id,
                    batch_no=1,
                    status="queued",
                    prompt_version_id=prompt_version_id,
                    model_config_id=model_id,
                    requested_by=user_id,
                )
            )
            await session.flush()
            session.add(
                _TestPointSnapshot(
                    id=snapshot_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    analysis_id=analysis_id,
                    module_id=analysis_module_id,
                    test_case_generation_batch_id=case_batch_id,
                    source_test_point_batch_id=batch_id,
                    source_test_point_id=point_id,
                    source_test_point_version_id=version_id,
                    point_key="TP-001",
                    content_snapshot=point_content,
                    content_sha256="e" * 64,
                )
            )
            await session.flush()
            session.add(
                _TestCaseGenerationItem(
                    id=item_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    test_case_generation_batch_id=case_batch_id,
                    test_point_snapshot_id=snapshot_id,
                    status="succeeded",
                    generated_count=1,
                )
            )
            await session.flush()
            session.add(
                _TestCase(
                    id=case_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    module_id=analysis_module_id,
                    test_case_generation_batch_id=case_batch_id,
                    generation_item_id=item_id,
                    test_point_snapshot_id=snapshot_id,
                    case_no=1,
                    case_key="TC-DB14-001",
                    current_version_id=case_version_id,
                    current_version_no=1,
                    current_content=case_content,
                )
            )
            session.add(
                _TestCaseVersion(
                    id=case_version_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    test_case_id=case_id,
                    version_no=1,
                    content=case_content,
                    content_sha256="f" * 64,
                    change_source="generated",
                    created_by=user_id,
                )
            )
            await session.commit()

        async def assert_postgres_rejects(statement: object) -> None:
            async with factory() as session:
                with pytest.raises(DBAPIError):
                    await session.execute(statement)
                    await session.commit()
                await session.rollback()

        # A second valid analysis in the same tenant/document/version is
        # intentionally paired with the first G6 batch. The composite FK must
        # reject this cross-analysis source tuple.
        invalid_case_task_id, invalid_case_batch_id = uuid4(), uuid4()
        async with factory() as session:
            session.add(
                AITask(
                    id=invalid_case_task_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    task_type="test_case_generation",
                    status="queued",
                    idempotency_key=f"g7-db14-invalid-chain-{suffix}",
                    business_type="test_case_generation",
                    business_id=invalid_case_batch_id,
                    model_config_id=model_id,
                    prompt_version_id=prompt_version_id,
                    execution_snapshot={"business_type": "test_case_generation"},
                    created_by=user_id,
                )
            )
            await session.flush()
            with pytest.raises(IntegrityError) as source_chain_error:
                await session.execute(
                    insert(_TestCaseGenerationBatch).values(
                        id=invalid_case_batch_id,
                        organization_id=organization_id,
                        project_id=project_id,
                        document_id=document_id,
                        document_version_id=document_version_id,
                        analysis_id=not_ready_analysis_id,
                        source_test_point_batch_id=batch_id,
                        ai_task_id=invalid_case_task_id,
                        batch_no=2,
                        status="queued",
                        prompt_version_id=prompt_version_id,
                        model_config_id=model_id,
                        requested_by=user_id,
                    )
                )
            assert "fk_test_case_generation_batches_source_chain" in str(
                source_chain_error.value.orig
            )
            await session.rollback()

        await assert_postgres_rejects(
            update(_TestPointSnapshot)
            .where(_TestPointSnapshot.id == snapshot_id)
            .values(point_key="MUTATED")
        )
        await assert_postgres_rejects(
            delete(_TestPointSnapshot).where(_TestPointSnapshot.id == snapshot_id)
        )
        await assert_postgres_rejects(
            update(_TestCaseVersion)
            .where(_TestCaseVersion.id == case_version_id)
            .values(change_summary="MUTATED")
        )
        await assert_postgres_rejects(
            delete(_TestCaseVersion).where(_TestCaseVersion.id == case_version_id)
        )

        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                login = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": f"g6-s7-{suffix}@example.com",
                        "password": "Correct-Horse-Battery-12!",
                    },
                )
                assert login.status_code == 200
                headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}

                async def assert_no_generation_side_effects(keys: list[str]) -> None:
                    async with factory() as session:
                        assert (
                            await session.scalar(
                                select(func.count())
                                .select_from(IdempotencyRecord)
                                .where(IdempotencyRecord.idempotency_key.in_(keys))
                            )
                            == 0
                        )
                        assert (
                            await session.scalar(
                                select(func.count())
                                .select_from(AITask)
                                .where(AITask.idempotency_key.in_(keys))
                            )
                            == 0
                        )
                        assert (
                            await session.scalar(
                                select(func.count())
                                .select_from(OutboxEvent)
                                .join(AITask, AITask.id == OutboxEvent.task_id)
                                .where(AITask.idempotency_key.in_(keys))
                            )
                            == 0
                        )
                        assert (
                            await session.scalar(
                                select(func.count())
                                .select_from(_TestPointGenerationBatch)
                                .join(
                                    AITask,
                                    AITask.id == _TestPointGenerationBatch.ai_task_id,
                                )
                                .where(AITask.idempotency_key.in_(keys))
                            )
                            == 0
                        )

                missing_analysis_key = f"g6-s7-4-missing-analysis-{suffix}"
                missing_analysis = await client.post(
                    f"/api/v1/projects/{project_id}/analyses/{uuid4()}/test-point-generation-batches",
                    headers={**headers, "Idempotency-Key": missing_analysis_key},
                    json={"expected_clarification_revision": 0},
                )
                assert missing_analysis.status_code == 404

                cross_project_key = f"g6-s7-4-cross-project-analysis-{suffix}"
                cross_project_analysis = await client.post(
                    f"/api/v1/projects/{same_org_other_project_id}/analyses/{analysis_id}/test-point-generation-batches",
                    headers={**headers, "Idempotency-Key": cross_project_key},
                    json={"expected_clarification_revision": 0},
                )
                assert cross_project_analysis.status_code == 404

                not_ready_key = f"g6-s7-4-analysis-not-ready-{suffix}"
                not_ready = await client.post(
                    f"/api/v1/projects/{project_id}/analyses/{not_ready_analysis_id}/test-point-generation-batches",
                    headers={**headers, "Idempotency-Key": not_ready_key},
                    json={"expected_clarification_revision": 0},
                )
                assert not_ready.status_code == 409
                assert not_ready.json()["error"]["code"] == "ANALYSIS_NOT_READY"

                stale_revision_key = f"g6-s7-4-stale-revision-{suffix}"
                stale_revision = await client.post(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/test-point-generation-batches",
                    headers={**headers, "Idempotency-Key": stale_revision_key},
                    json={"expected_clarification_revision": 99},
                )
                assert stale_revision.status_code == 409
                assert stale_revision.json()["error"]["code"] == ("CLARIFICATION_REVISION_CONFLICT")
                await assert_no_generation_side_effects(
                    [
                        missing_analysis_key,
                        cross_project_key,
                        not_ready_key,
                        stale_revision_key,
                    ]
                )

                readiness = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/generation-readiness",
                    headers=headers,
                )
                assert readiness.status_code == 200
                assert readiness.json()["data"]["can_generate_test_points"] is False
                assert readiness.json()["data"]["blockers"][0]["code"] == "UNRESOLVED_QUESTIONS"

                rejected = await client.post(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/test-point-generation-batches",
                    headers={**headers, "Idempotency-Key": f"g6-s7-{suffix}"},
                    json={"expected_clarification_revision": 0},
                )
                assert rejected.status_code == 409
                assert rejected.json()["error"]["code"] == "UNRESOLVED_QUESTIONS"

                # Append the clarification decision as immutable history, then advance its revision.
                resolution_event_id = uuid4()
                async with factory() as session:
                    analysis_row = await session.get(RequirementAnalysis, analysis_id)
                    assert analysis_row is not None
                    analysis_row.clarification_revision = 1
                    session.add(
                        QuestionResolutionEvent(
                            id=resolution_event_id,
                            organization_id=organization_id,
                            project_id=project_id,
                            analysis_id=analysis_id,
                            question_id=question_id,
                            module_id=analysis_module.id,
                            revision_no=1,
                            action="resolved",
                            resolution_text="Refund submission is idempotent per business request.",
                            comment="Resolved for G6 S7-2 success-path verification.",
                            actor_user_id=user_id,
                        )
                    )
                    await session.commit()

                ready_after_resolution = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/generation-readiness",
                    headers=headers,
                )
                assert ready_after_resolution.status_code == 200
                assert ready_after_resolution.json()["data"]["can_generate_test_points"] is True
                assert ready_after_resolution.json()["data"]["blockers"] == []
                assert ready_after_resolution.json()["data"]["clarification_revision"] == 1

                success_key = f"g6-s7-2-success-{suffix}"
                accepted = await client.post(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/test-point-generation-batches",
                    headers={**headers, "Idempotency-Key": success_key},
                    json={"expected_clarification_revision": 1},
                )
                assert accepted.status_code == 202
                accepted_data = accepted.json()["data"]
                assert accepted_data["status"] == "queued"
                assert accepted_data["resource_type"] == "test_point_generation_batch"
                generated_batch_id = accepted_data["resource_id"]
                generated_task_id = accepted_data["task_id"]
                generated_batch_uuid = UUID(generated_batch_id)
                generated_task_uuid = UUID(generated_task_id)
                assert accepted_data["status_url"] == f"/api/v1/ai-tasks/{generated_task_id}"
                assert accepted_data["events_url"] == f"/api/v1/ai-tasks/{generated_task_id}/events"

                generated_task_detail = await client.get(
                    f"/api/v1/projects/{project_id}/tasks/{generated_task_id}",
                    headers=headers,
                )
                assert generated_task_detail.status_code == 200
                assert generated_task_detail.json()["data"]["result_resource"] == {
                    "type": "test_point_generation_batch",
                    "id": generated_batch_id,
                    "href": (f"/test-points?projectId={project_id}&batchId={generated_batch_id}"),
                }

                async with factory() as session:
                    generated_batch = await session.get(
                        _TestPointGenerationBatch, generated_batch_uuid
                    )
                    generated_task = await session.get(AITask, generated_task_uuid)
                    outbox = await session.scalar(
                        select(OutboxEvent).where(OutboxEvent.task_id == generated_task_uuid)
                    )
                    task_events = list(
                        (
                            await session.scalars(
                                select(AITaskEvent)
                                .where(AITaskEvent.task_id == generated_task_uuid)
                                .order_by(AITaskEvent.sequence_no)
                            )
                        ).all()
                    )
                    idempotency = await session.scalar(
                        select(IdempotencyRecord).where(
                            IdempotencyRecord.organization_id == organization_id,
                            IdempotencyRecord.actor_user_id == user_id,
                            IdempotencyRecord.endpoint_key
                            == "test_points.generation_batches.create",
                            IdempotencyRecord.idempotency_key == success_key,
                        )
                    )
                    assert generated_batch is not None
                    assert generated_task is not None
                    assert outbox is not None
                    assert idempotency is not None
                    assert generated_batch.status == "queued"
                    assert generated_task.status == "queued"
                    assert generated_task.task_type == "test_point_generation"
                    assert generated_task.business_id == generated_batch.id
                    assert generated_batch.ai_task_id == generated_task.id
                    assert generated_batch.clarification_revision == 1
                    assert generated_batch.context_sha256
                    assert len(generated_batch.context_sha256) == 64
                    assert generated_batch.context_snapshot["clarification_revision"] == 1
                    assert generated_batch.context_snapshot["resolved_questions"][0][
                        "resolution_event_id"
                    ] == str(resolution_event_id)
                    assert generated_task.execution_snapshot["context_sha256"] == (
                        generated_batch.context_sha256
                    )
                    assert generated_task.execution_snapshot["batch_id"] == str(generated_batch.id)
                    assert generated_task.execution_snapshot["provider_config_id"] == str(
                        provider_id
                    )
                    assert generated_task.execution_snapshot["model_config_id"] == str(model_id)
                    assert generated_task.execution_snapshot["prompt_version_id"] == str(
                        prompt_version_id
                    )
                    assert generated_task.execution_snapshot["prompt_text"] == (
                        "Generate test points for {{ requirement_context }}"
                    )
                    assert outbox.organization_id == organization_id
                    assert outbox.event_type == "task.queued"
                    assert outbox.status == "pending"
                    assert outbox.payload == {"task_id": str(generated_task.id)}
                    assert [(event.sequence_no, event.event_type) for event in task_events] == [
                        (1, "task.queued")
                    ]
                    assert idempotency.response_status == 202
                    assert idempotency.resource_type == "test_point_generation_batch"
                    assert idempotency.resource_id == generated_batch.id
                    assert len(idempotency.request_hash) == 64
                    assert idempotency.response_body["batch_id"] == str(generated_batch.id)
                    assert idempotency.response_body["task_id"] == str(generated_task.id)

                # Two independent HTTP requests race on a fresh key and identical payload.
                concurrent_same_key = f"g6-s7-3-same-{suffix}"
                same_key_request = {
                    "expected_clarification_revision": 1,
                    "generation_profile": "default",
                }
                same_key_responses = await asyncio.gather(
                    *[
                        client.post(
                            f"/api/v1/projects/{project_id}/analyses/{analysis_id}/test-point-generation-batches",
                            headers={**headers, "Idempotency-Key": concurrent_same_key},
                            json=same_key_request,
                        )
                        for _ in range(2)
                    ]
                )
                assert [response.status_code for response in same_key_responses] == [202, 202]
                same_key_data = [response.json()["data"] for response in same_key_responses]
                assert same_key_data[0]["resource_id"] == same_key_data[1]["resource_id"]
                assert same_key_data[0]["task_id"] == same_key_data[1]["task_id"]

                # Different payloads racing on one key must produce one winner and one conflict.
                concurrent_mismatch_key = f"g6-s7-3-mismatch-{suffix}"
                mismatch_responses = await asyncio.gather(
                    client.post(
                        f"/api/v1/projects/{project_id}/analyses/{analysis_id}/test-point-generation-batches",
                        headers={**headers, "Idempotency-Key": concurrent_mismatch_key},
                        json={
                            "expected_clarification_revision": 1,
                            "options": {
                                "include_boundary_cases": True,
                                "include_negative_cases": True,
                            },
                        },
                    ),
                    client.post(
                        f"/api/v1/projects/{project_id}/analyses/{analysis_id}/test-point-generation-batches",
                        headers={**headers, "Idempotency-Key": concurrent_mismatch_key},
                        json={
                            "expected_clarification_revision": 1,
                            "options": {
                                "include_boundary_cases": False,
                                "include_negative_cases": True,
                            },
                        },
                    ),
                )
                mismatch_statuses = sorted(response.status_code for response in mismatch_responses)
                assert mismatch_statuses == [202, 409]
                mismatch_conflict = next(
                    response for response in mismatch_responses if response.status_code == 409
                )
                assert mismatch_conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"

                # Clarification and generation contend for the same Analysis row lock.
                competing_generation_key = f"g6-s7-3-clarification-race-{suffix}"
                generation_response, clarification_response = await asyncio.gather(
                    client.post(
                        f"/api/v1/projects/{project_id}/analyses/{analysis_id}/test-point-generation-batches",
                        headers={**headers, "Idempotency-Key": competing_generation_key},
                        json={"expected_clarification_revision": 1},
                    ),
                    client.post(
                        f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions/{question_id}/resolution-events",
                        headers=headers,
                        json={
                            "action": "revised",
                            "resolution_text": (
                                "Refund submission remains idempotent after revision."
                            ),
                            "comment": "Concurrent G6 S7-3 clarification race.",
                            "expected_clarification_revision": 1,
                        },
                    ),
                )
                assert clarification_response.status_code == 201
                assert clarification_response.json()["data"]["revision_no"] == 2
                assert generation_response.status_code in {202, 409}
                if generation_response.status_code == 409:
                    assert (
                        generation_response.json()["error"]["code"]
                        == "CLARIFICATION_REVISION_CONFLICT"
                    )
                else:
                    assert generation_response.json()["data"]["status"] == "queued"

                async with factory() as session:
                    records = list(
                        (
                            await session.scalars(
                                select(IdempotencyRecord).where(
                                    IdempotencyRecord.organization_id == organization_id,
                                    IdempotencyRecord.actor_user_id == user_id,
                                    IdempotencyRecord.endpoint_key
                                    == "test_points.generation_batches.create",
                                    IdempotencyRecord.idempotency_key.in_(
                                        [
                                            concurrent_same_key,
                                            concurrent_mismatch_key,
                                            competing_generation_key,
                                        ]
                                    ),
                                )
                            )
                        ).all()
                    )
                    assert len(records) == 2 + int(generation_response.status_code == 202)
                    assert len({record.idempotency_key for record in records}) == len(records)
                    resource_ids = {record.resource_id for record in records}
                    all_key_tasks = list(
                        (
                            await session.scalars(
                                select(AITask).where(
                                    AITask.organization_id == organization_id,
                                    AITask.created_by == user_id,
                                    AITask.idempotency_key.in_(
                                        [
                                            concurrent_same_key,
                                            concurrent_mismatch_key,
                                            competing_generation_key,
                                        ]
                                    ),
                                    AITask.business_type == "test_point_generation",
                                )
                            )
                        ).all()
                    )
                    assert len(all_key_tasks) == len(resource_ids)
                    concurrent_batches = list(
                        (
                            await session.scalars(
                                select(_TestPointGenerationBatch).where(
                                    _TestPointGenerationBatch.id.in_(resource_ids)
                                )
                            )
                        ).all()
                    )
                    assert len(concurrent_batches) == len(resource_ids)
                    concurrent_task_ids = {batch.ai_task_id for batch in concurrent_batches}
                    concurrent_tasks = list(
                        (
                            await session.scalars(
                                select(AITask).where(AITask.id.in_(concurrent_task_ids))
                            )
                        ).all()
                    )
                    concurrent_outbox = list(
                        (
                            await session.scalars(
                                select(OutboxEvent).where(
                                    OutboxEvent.task_id.in_(concurrent_task_ids)
                                )
                            )
                        ).all()
                    )
                    assert len(concurrent_tasks) == len(resource_ids)
                    assert len(concurrent_outbox) == len(resource_ids)
                    assert all(batch.status == "queued" for batch in concurrent_batches)
                    if generation_response.status_code == 202:
                        raced_batch_id = UUID(generation_response.json()["data"]["resource_id"])
                        raced_batch = await session.get(_TestPointGenerationBatch, raced_batch_id)
                        assert raced_batch is not None
                        assert raced_batch.clarification_revision == 1
                        assert raced_batch.context_snapshot["clarification_revision"] == 1
                    else:
                        assert competing_generation_key not in {
                            record.idempotency_key for record in records
                        }
                    latest_analysis = await session.get(RequirementAnalysis, analysis_id)
                    assert latest_analysis is not None
                    assert latest_analysis.clarification_revision == 2

                # A latest reopened event must block generation even with the current revision.
                reopened_key = f"g6-s7-4-reopened-question-{suffix}"
                async with factory() as session:
                    analysis_row = await session.get(RequirementAnalysis, analysis_id)
                    assert analysis_row is not None
                    analysis_row.clarification_revision = 3
                    session.add(
                        QuestionResolutionEvent(
                            id=uuid4(),
                            organization_id=organization_id,
                            project_id=project_id,
                            analysis_id=analysis_id,
                            question_id=question_id,
                            module_id=analysis_module.id,
                            revision_no=3,
                            action="reopened",
                            resolution_text=None,
                            comment="Reopened to verify the P0 generation gate.",
                            actor_user_id=user_id,
                        )
                    )
                    await session.commit()
                reopened_response = await client.post(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/test-point-generation-batches",
                    headers={**headers, "Idempotency-Key": reopened_key},
                    json={"expected_clarification_revision": 3},
                )
                assert reopened_response.status_code == 409
                assert reopened_response.json()["error"]["code"] == "UNRESOLVED_QUESTIONS"
                await assert_no_generation_side_effects([reopened_key])

                # A second organization with its own valid membership cannot access tenant A assets.
                other_login = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": f"g6-s7-4-other-{suffix}@example.com",
                        "password": "Correct-Horse-Battery-12!",
                    },
                )
                assert other_login.status_code == 200
                other_headers = {
                    "Authorization": f"Bearer {other_login.json()['data']['access_token']}"
                }
                foreign_batch = await client.get(
                    f"/api/v1/projects/{other_project_id}/test-point-generation-batches/{batch_id}",
                    headers=other_headers,
                )
                assert foreign_batch.status_code == 404
                foreign_points = await client.get(
                    f"/api/v1/projects/{other_project_id}/test-point-generation-batches/{batch_id}/test-points",
                    headers=other_headers,
                )
                assert foreign_points.status_code == 404
                foreign_point = await client.get(
                    f"/api/v1/projects/{other_project_id}/test-points/{point_id}",
                    headers=other_headers,
                )
                assert foreign_point.status_code == 404
                foreign_versions = await client.get(
                    f"/api/v1/projects/{other_project_id}/test-points/{point_id}/versions",
                    headers=other_headers,
                )
                assert foreign_versions.status_code == 404
                foreign_edit = await client.patch(
                    f"/api/v1/projects/{other_project_id}/test-points/{point_id}",
                    headers=other_headers,
                    json={
                        "expected_version_no": 2,
                        "content": {**point_content, "title": "Cross-tenant overwrite"},
                    },
                )
                assert foreign_edit.status_code == 404
                foreign_analysis_key = f"g6-s7-4-cross-tenant-analysis-{suffix}"
                foreign_analysis = await client.post(
                    f"/api/v1/projects/{other_project_id}/analyses/{analysis_id}/test-point-generation-batches",
                    headers={**other_headers, "Idempotency-Key": foreign_analysis_key},
                    json={"expected_clarification_revision": 3},
                )
                assert foreign_analysis.status_code == 404
                await assert_no_generation_side_effects([foreign_analysis_key])

                # The same organization still cannot use another project's scope for these assets.
                cross_project_batch = await client.get(
                    f"/api/v1/projects/{same_org_other_project_id}/test-point-generation-batches/{batch_id}",
                    headers=headers,
                )
                assert cross_project_batch.status_code == 404
                cross_project_points = await client.get(
                    f"/api/v1/projects/{same_org_other_project_id}/test-point-generation-batches/{batch_id}/test-points",
                    headers=headers,
                )
                assert cross_project_points.status_code == 404
                cross_project_point = await client.get(
                    f"/api/v1/projects/{same_org_other_project_id}/test-points/{point_id}",
                    headers=headers,
                )
                assert cross_project_point.status_code == 404
                cross_project_versions = await client.get(
                    f"/api/v1/projects/{same_org_other_project_id}/test-points/{point_id}/versions",
                    headers=headers,
                )
                assert cross_project_versions.status_code == 404
                cross_project_edit = await client.patch(
                    f"/api/v1/projects/{same_org_other_project_id}/test-points/{point_id}",
                    headers=headers,
                    json={
                        "expected_version_no": 2,
                        "content": {**point_content, "title": "Cross-project overwrite"},
                    },
                )
                assert cross_project_edit.status_code == 404

                # Exercise real Outbox, Dispatcher, Worker, Executor and ResultWriter.
                result_writer = _TestPointTaskResultWriterRouter()
                dispatcher = OutboxDispatcher(
                    factory,
                    PostgresNotifyPublisher(factory),
                    result_writer=result_writer,
                    # Keep this integration test's real dispatcher exercise inside
                    # its own tenant; unrelated tenants' historical Outbox backlog
                    # must not consume this test's dispatch budget.
                    organization_id=organization_id,
                )
                # Capture the real queue position before dispatch without mutating the database.
                async with factory() as session:
                    target_outbox = await session.scalar(
                        select(OutboxEvent).where(OutboxEvent.task_id == generated_task_uuid)
                    )
                    assert target_outbox is not None
                    diagnostic_now = datetime.now(UTC)
                    eligible_filter = (OutboxEvent.attempt_count < dispatcher.max_attempts) & (
                        (
                            (OutboxEvent.status == "pending")
                            & (OutboxEvent.next_attempt_at <= diagnostic_now)
                        )
                        | (
                            (OutboxEvent.status == "dispatching")
                            & (OutboxEvent.lease_until.is_not(None))
                            & (OutboxEvent.lease_until <= diagnostic_now)
                        )
                    )
                    tenant_filter = OutboxEvent.organization_id == organization_id
                    status_counts = (
                        await session.execute(
                            select(OutboxEvent.status, func.count())
                            .where(tenant_filter)
                            .group_by(OutboxEvent.status)
                        )
                    ).all()
                    eligible_count = await session.scalar(
                        select(func.count())
                        .select_from(OutboxEvent)
                        .where(tenant_filter, eligible_filter)
                    )
                    earlier_count = await session.scalar(
                        select(func.count())
                        .select_from(OutboxEvent)
                        .where(
                            tenant_filter,
                            eligible_filter,
                            (
                                (OutboxEvent.next_attempt_at < target_outbox.next_attempt_at)
                                | (
                                    (OutboxEvent.next_attempt_at == target_outbox.next_attempt_at)
                                    & (OutboxEvent.created_at < target_outbox.created_at)
                                )
                            ),
                        )
                    )
                    print("\n========== OUTBOX DIAGNOSTICS ==========")
                    print("target_task_id:", generated_task_uuid)
                    print("target_event_id:", target_outbox.id)
                    print("target_status:", target_outbox.status)
                    print("target_attempt_count:", target_outbox.attempt_count)
                    print("target_next_attempt_at:", target_outbox.next_attempt_at)
                    print("target_created_at:", target_outbox.created_at)
                    print("status_counts:", status_counts)
                    print("eligible_event_count:", eligible_count)
                    print("eligible_events_before_target:", earlier_count)
                    print("========================================\n")

                # Dispatch only this tenant's events. Size the bounded drain from
                # the number of eligible tenant events ordered before the target event,
                # rather than using a fixed number of rounds that can be exhausted by
                # unrelated historical backlog.
                batch_size = 50
                max_dispatch_rounds = max(
                    1,
                    ((int(earlier_count or 0) + 1 + batch_size - 1) // batch_size) + 2,
                )
                dispatched = 0
                current_outbox = None
                for _ in range(max_dispatch_rounds):
                    dispatched += await dispatcher.dispatch_once(batch_size=batch_size)
                    async with factory() as session:
                        current_outbox = await session.scalar(
                            select(OutboxEvent).where(OutboxEvent.task_id == generated_task_uuid)
                        )
                    assert current_outbox is not None
                    if current_outbox.status == "dispatched":
                        break
                assert current_outbox is not None and current_outbox.status == "dispatched", (
                    f"outbox_status={current_outbox.status if current_outbox else None}, "
                    f"attempt_count={current_outbox.attempt_count if current_outbox else None}, "
                    f"last_error={current_outbox.last_error if current_outbox else None}, "
                    f"dispatched_events={dispatched}"
                )
                worker = AITaskWorker(
                    factory,
                    worker_id=f"g6-s7-4-worker-{suffix[:12]}",
                    lease_seconds=90,
                    result_writer=result_writer,
                )
                claimed = await worker.claim_one(
                    task_id=generated_task_uuid,
                    task_type="test_point_generation",
                )
                assert claimed is not None
                runtime = AITaskRuntime(
                    worker,
                    _TestPointTaskExecutor(factory, secret_store),
                    factory,
                    poll_interval_seconds=0.05,
                    heartbeat_interval_seconds=30,
                    task_type="test_point_generation",
                )
                await runtime._process(*claimed)
                async with factory() as session:
                    consumed_task = await session.get(AITask, generated_task_uuid)
                    consumed_batch = await session.get(
                        _TestPointGenerationBatch, generated_batch_uuid
                    )
                    consumed_attempts = list(
                        (
                            await session.scalars(
                                select(AITaskAttempt).where(
                                    AITaskAttempt.task_id == generated_task_uuid
                                )
                            )
                        ).all()
                    )
                    consumed_events = list(
                        (
                            await session.scalars(
                                select(AITaskEvent)
                                .where(AITaskEvent.task_id == generated_task_uuid)
                                .order_by(AITaskEvent.sequence_no)
                            )
                        ).all()
                    )
                    consumed_outbox = await session.scalar(
                        select(OutboxEvent).where(OutboxEvent.task_id == generated_task_uuid)
                    )
                    generated_points = list(
                        (
                            await session.scalars(
                                select(_TestPoint).where(
                                    _TestPoint.generation_batch_id == generated_batch_uuid
                                )
                            )
                        ).all()
                    )
                    assert consumed_task is not None and consumed_task.status == "succeeded", (
                        f"task_status={consumed_task.status if consumed_task else None}, "
                        f"error_code={consumed_task.error_code if consumed_task else None}, "
                        f"error_message={consumed_task.error_message if consumed_task else None}, "
                        f"provider_requests={len(provider_requests)}"
                    )
                    assert consumed_batch is not None and consumed_batch.status == "succeeded"
                    assert len(consumed_attempts) == 1
                    assert consumed_attempts[0].status == "succeeded"
                    assert consumed_outbox is not None and consumed_outbox.status == "dispatched"
                    assert [event.event_type for event in consumed_events] == [
                        "task.queued",
                        "task.started",
                        "task.succeeded",
                    ]
                    assert len(generated_points) == 1
                    assert generated_points[0].point_key == "TP-0001"
                    assert generated_points[0].current_content["point_id"] == "TP-G6-S74-001"
                    assert generated_points[0].current_version_no == 1
                    assert generated_points[0].current_content["source_rule"] == (
                        "A refund request can be submitted."
                    )
                    generated_version = await session.scalar(
                        select(_TestPointVersion).where(
                            _TestPointVersion.test_point_id == generated_points[0].id,
                            _TestPointVersion.version_no == 1,
                        )
                    )
                    assert generated_version is not None
                    assert generated_version.change_source == "generated"
                    assert generated_points[0].current_version_id == generated_version.id
                    expected_version_hash = hashlib.sha256(
                        json.dumps(
                            generated_version.content,
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        ).encode("utf-8")
                    ).hexdigest()
                    assert generated_version.content_sha256 == expected_version_hash

                    # Real PostgreSQL two-session lock competition in both acquisition orders.
                    # G7 locks the source batch and TestPoint; a G6-style editor must wait.
                    async with factory() as g7_lock_session:
                        async with g7_lock_session.begin():
                            g7_repository = _TestCaseGenerationRepository(g7_lock_session)
                            locked_source_batch = await g7_repository.lock_source_batch(
                                organization_id=organization_id,
                                project_id=project_id,
                                source_test_point_batch_id=generated_batch_uuid,
                            )
                            assert locked_source_batch is not None
                            locked_source_points = await g7_repository.lock_source_test_points(
                                organization_id=organization_id,
                                project_id=project_id,
                                source_test_point_batch_id=generated_batch_uuid,
                            )
                            assert any(
                                row.point.id == generated_points[0].id
                                for row in locked_source_points
                            )

                            async def g6_editor_waiting_for_g7() -> None:
                                async with factory() as editor_session:
                                    async with editor_session.begin():
                                        await editor_session.scalar(
                                            select(_TestPoint)
                                            .where(
                                                _TestPoint.id == generated_points[0].id,
                                                _TestPoint.organization_id == organization_id,
                                                _TestPoint.project_id == project_id,
                                                _TestPoint.status == "active",
                                            )
                                            .with_for_update()
                                        )

                            editor_task = asyncio.create_task(g6_editor_waiting_for_g7())
                            await asyncio.sleep(0.1)
                            assert not editor_task.done(), "G6 editor did not wait for G7 row lock"
                    await asyncio.wait_for(editor_task, timeout=5)

                    # Reverse order: a G6-style editor locks the point first; G7 must wait.
                    editor_locked = asyncio.Event()
                    release_editor = asyncio.Event()

                    async def g6_editor_holding_point() -> None:
                        async with factory() as editor_session:
                            async with editor_session.begin():
                                await editor_session.scalar(
                                    select(_TestPoint)
                                    .where(
                                        _TestPoint.id == generated_points[0].id,
                                        _TestPoint.organization_id == organization_id,
                                        _TestPoint.project_id == project_id,
                                        _TestPoint.status == "active",
                                    )
                                    .with_for_update()
                                )
                                editor_locked.set()
                                await release_editor.wait()

                    async def g7_waiting_for_editor() -> None:
                        async with factory() as g7_session:
                            async with g7_session.begin():
                                repository = _TestCaseGenerationRepository(g7_session)
                                source_batch = await repository.lock_source_batch(
                                    organization_id=organization_id,
                                    project_id=project_id,
                                    source_test_point_batch_id=generated_batch_uuid,
                                )
                                assert source_batch is not None
                                await repository.lock_source_test_points(
                                    organization_id=organization_id,
                                    project_id=project_id,
                                    source_test_point_batch_id=generated_batch_uuid,
                                )

                    editor_holder = asyncio.create_task(g6_editor_holding_point())
                    await asyncio.wait_for(editor_locked.wait(), timeout=5)
                    g7_waiter = asyncio.create_task(g7_waiting_for_editor())
                    await asyncio.sleep(0.1)
                    assert not g7_waiter.done(), (
                        "G7 snapshot admission did not wait for G6 row lock"
                    )
                    release_editor.set()
                    await asyncio.wait_for(editor_holder, timeout=5)
                    await asyncio.wait_for(g7_waiter, timeout=5)

                    # End-to-end PostgreSQL snapshot consistency: the snapshot and
                    # the competing G6-style version write use independent sessions.
                    from types import SimpleNamespace

                    snapshot_batch_ids = [uuid4(), uuid4(), uuid4()]
                    snapshot_task_ids = [uuid4(), uuid4(), uuid4()]
                    async with factory() as seed_session:
                        for batch_no, snapshot_batch_id, snapshot_task_id in zip(
                            (2, 3, 4), snapshot_batch_ids, snapshot_task_ids, strict=True
                        ):
                            seed_session.add(
                                AITask(
                                    id=snapshot_task_id,
                                    organization_id=organization_id,
                                    project_id=project_id,
                                    task_type="test_case_generation",
                                    status="queued",
                                    idempotency_key=f"g7-snapshot-race-{batch_no}-{suffix}",
                                    business_type="test_case_generation",
                                    business_id=snapshot_batch_id,
                                    model_config_id=model_id,
                                    prompt_version_id=prompt_version_id,
                                    execution_snapshot={"business_type": "test_case_generation"},
                                    created_by=user_id,
                                )
                            )
                            await seed_session.flush()
                            seed_session.add(
                                _TestCaseGenerationBatch(
                                    id=snapshot_batch_id,
                                    organization_id=organization_id,
                                    project_id=project_id,
                                    document_id=document_id,
                                    document_version_id=document_version_id,
                                    analysis_id=analysis_id,
                                    source_test_point_batch_id=generated_batch_uuid,
                                    ai_task_id=snapshot_task_id,
                                    batch_no=batch_no,
                                    status="queued",
                                    prompt_version_id=prompt_version_id,
                                    model_config_id=model_id,
                                    requested_by=user_id,
                                )
                            )
                        await seed_session.commit()

                    # Concurrent G7 Batch number allocation: the source G6 batch
                    # row lock must serialize MAX(batch_no) + 1 through the insert.
                    allocation_first_locked = asyncio.Event()
                    release_first_allocation = asyncio.Event()
                    allocated_numbers: list[int] = []

                    async def allocate_and_insert_batch(*, hold_lock: bool = False) -> None:
                        async with factory() as allocation_session:
                            async with allocation_session.begin():
                                allocation_repository = _TestCaseGenerationRepository(
                                    allocation_session
                                )
                                allocated_no = await allocation_repository.allocate_batch_no(
                                    organization_id=organization_id,
                                    project_id=project_id,
                                    source_test_point_batch_id=generated_batch_uuid,
                                )
                                assert allocated_no is not None
                                allocated_numbers.append(allocated_no)
                                allocation_batch_id = uuid4()
                                allocation_task_id = uuid4()
                                allocation_session.add(
                                    AITask(
                                        id=allocation_task_id,
                                        organization_id=organization_id,
                                        project_id=project_id,
                                        task_type="test_case_generation",
                                        status="queued",
                                        idempotency_key=(
                                            f"g7-batch-number-{allocated_no}-{suffix}"
                                        ),
                                        business_type="test_case_generation",
                                        business_id=allocation_batch_id,
                                        model_config_id=model_id,
                                        prompt_version_id=prompt_version_id,
                                        execution_snapshot={
                                            "business_type": "test_case_generation"
                                        },
                                        created_by=user_id,
                                    )
                                )
                                await allocation_session.flush()
                                allocation_session.add(
                                    _TestCaseGenerationBatch(
                                        id=allocation_batch_id,
                                        organization_id=organization_id,
                                        project_id=project_id,
                                        document_id=document_id,
                                        document_version_id=document_version_id,
                                        analysis_id=analysis_id,
                                        source_test_point_batch_id=generated_batch_uuid,
                                        ai_task_id=allocation_task_id,
                                        batch_no=allocated_no,
                                        status="queued",
                                        prompt_version_id=prompt_version_id,
                                        model_config_id=model_id,
                                        requested_by=user_id,
                                    )
                                )
                                await allocation_session.flush()
                                if hold_lock:
                                    allocation_first_locked.set()
                                    await release_first_allocation.wait()

                    first_allocator = asyncio.create_task(allocate_and_insert_batch(hold_lock=True))
                    await asyncio.wait_for(allocation_first_locked.wait(), timeout=5)
                    second_allocator = asyncio.create_task(allocate_and_insert_batch())
                    await asyncio.sleep(0.1)
                    assert not second_allocator.done(), (
                        "Concurrent G7 Batch allocator did not wait for the source row lock"
                    )
                    release_first_allocation.set()
                    await asyncio.wait_for(first_allocator, timeout=5)
                    await asyncio.wait_for(second_allocator, timeout=5)
                    assert sorted(allocated_numbers) == [5, 6]

                    # The complete G7 creation write set must commit as one
                    # transaction and replay through the shared G5 idempotency table.
                    g7_idempotency_key = f"g7-atomic-create-{suffix}"
                    async with factory() as g7_create_session:
                        async with g7_create_session.begin():
                            g7_service = _TestCaseGenerationService(
                                _TestCaseGenerationRepository(g7_create_session),
                                secret_store=secret_store,
                            )
                            created_g7_batch, created_g7_task = await g7_service.create_batch(
                                organization_id=organization_id,
                                project_id=project_id,
                                source_test_point_batch_id=generated_batch_uuid,
                                actor_user_id=user_id,
                                idempotency_key=g7_idempotency_key,
                                generation_profile=g7_generation_profile,
                                options={},
                            )
                            g7_batch_id = created_g7_batch.id
                            g7_task_id = created_g7_task.id

                    async with factory() as verify_g7_session:
                        persisted_g7_batch = await verify_g7_session.get(
                            _TestCaseGenerationBatch, g7_batch_id
                        )
                        persisted_g7_task = await verify_g7_session.get(AITask, g7_task_id)
                        g7_snapshots = list(
                            (
                                await verify_g7_session.scalars(
                                    select(_TestPointSnapshot).where(
                                        _TestPointSnapshot.test_case_generation_batch_id
                                        == g7_batch_id
                                    )
                                )
                            ).all()
                        )
                        g7_items = list(
                            (
                                await verify_g7_session.scalars(
                                    select(_TestCaseGenerationItem).where(
                                        _TestCaseGenerationItem.test_case_generation_batch_id
                                        == g7_batch_id
                                    )
                                )
                            ).all()
                        )
                        g7_outbox = await verify_g7_session.scalar(
                            select(OutboxEvent).where(OutboxEvent.task_id == g7_task_id)
                        )
                        g7_task_event = await verify_g7_session.scalar(
                            select(AITaskEvent).where(
                                AITaskEvent.task_id == g7_task_id,
                                AITaskEvent.sequence_no == 1,
                            )
                        )
                        g7_idempotency = await verify_g7_session.scalar(
                            select(IdempotencyRecord).where(
                                IdempotencyRecord.endpoint_key
                                == _TestCaseGenerationService.ENDPOINT_KEY,
                                IdempotencyRecord.idempotency_key == g7_idempotency_key,
                            )
                        )
                        assert persisted_g7_batch is not None and persisted_g7_batch.batch_no == 7
                        assert persisted_g7_task is not None
                        assert len(g7_snapshots) == len(g7_items) == 1
                        assert g7_outbox is not None and g7_outbox.status == "pending"
                        assert (
                            g7_task_event is not None and g7_task_event.event_type == "task.queued"
                        )
                        assert g7_idempotency is not None
                        assert g7_idempotency.resource_id == g7_batch_id
                        assert persisted_g7_task.progress_total == 1
                        assert persisted_g7_task.execution_snapshot["source_snapshots"][0][
                            "source_test_point_version_id"
                        ] == str(generated_version.id)
                        assert persisted_g7_task.execution_snapshot["source_snapshots"][0][
                            "snapshot_id"
                        ] == str(g7_snapshots[0].id)
                        assert persisted_g7_batch.model_config_id == model_id
                        assert persisted_g7_task.model_config_id == model_id
                        assert persisted_g7_batch.prompt_version_id == g7_prompt_version_id
                        assert persisted_g7_task.prompt_version_id == g7_prompt_version_id
                        frozen_execution = persisted_g7_task.execution_snapshot
                        assert frozen_execution["model_config_id"] == str(model_id)
                        assert frozen_execution["provider_config_id"] == str(provider_id)
                        assert frozen_execution["prompt_template_id"] == str(g7_template_id)
                        assert frozen_execution["prompt_business_type"] == "test_case_generation"
                        assert frozen_execution["prompt_version_id"] == str(g7_prompt_version_id)
                        assert frozen_execution["batch_id"] == str(g7_batch_id)
                        assert frozen_execution["analysis_id"] == str(analysis_id)
                        assert frozen_execution["context_sha256"] == generated_batch.context_sha256
                        assert (
                            frozen_execution["context_snapshot"] == generated_batch.context_snapshot
                        )
                        assert "g6-s7-4-provider-key" not in json.dumps(frozen_execution)

                    # Same key + same request replays the exact G7 batch/task;
                    # same key + different request hash is rejected.
                    async with factory() as replay_session:
                        async with replay_session.begin():
                            replay_batch, replay_task = await _TestCaseGenerationService(
                                _TestCaseGenerationRepository(replay_session),
                                secret_store=secret_store,
                            ).create_batch(
                                organization_id=organization_id,
                                project_id=project_id,
                                source_test_point_batch_id=generated_batch_uuid,
                                actor_user_id=user_id,
                                idempotency_key=g7_idempotency_key,
                                generation_profile=g7_generation_profile,
                                options={},
                            )
                            assert replay_batch.id == g7_batch_id
                            assert replay_task.id == g7_task_id
                    async with factory() as conflict_session:
                        async with conflict_session.begin():
                            with pytest.raises(HTTPException) as idempotency_conflict:
                                await _TestCaseGenerationService(
                                    _TestCaseGenerationRepository(conflict_session),
                                    secret_store=secret_store,
                                ).create_batch(
                                    organization_id=organization_id,
                                    project_id=project_id,
                                    source_test_point_batch_id=generated_batch_uuid,
                                    actor_user_id=user_id,
                                    idempotency_key=g7_idempotency_key,
                                    generation_profile=g7_generation_profile,
                                    options={"different": True},
                                )
                            assert idempotency_conflict.value.status_code == 409
                            assert idempotency_conflict.value.detail["code"] == (
                                "IDEMPOTENCY_KEY_REUSED"
                            )

                    # Force failure after every G7 row has been flushed. The
                    # caller-owned transaction must roll back every table.
                    rollback_key = f"g7-atomic-rollback-{suffix}"
                    rollback_batch_id: UUID | None = None
                    rollback_task_id: UUID | None = None
                    with pytest.raises(RuntimeError, match="force G7 transaction rollback"):
                        async with factory() as rollback_session:
                            async with rollback_session.begin():
                                rollback_batch, rollback_task = await _TestCaseGenerationService(
                                    _TestCaseGenerationRepository(rollback_session),
                                    secret_store=secret_store,
                                ).create_batch(
                                    organization_id=organization_id,
                                    project_id=project_id,
                                    source_test_point_batch_id=generated_batch_uuid,
                                    actor_user_id=user_id,
                                    idempotency_key=rollback_key,
                                    generation_profile=g7_generation_profile,
                                    options={"rollback": True},
                                )
                                rollback_batch_id = rollback_batch.id
                                rollback_task_id = rollback_task.id
                                raise RuntimeError("force G7 transaction rollback")
                    assert rollback_batch_id is not None and rollback_task_id is not None
                    async with factory() as rollback_verify_session:
                        assert (
                            await rollback_verify_session.get(
                                _TestCaseGenerationBatch, rollback_batch_id
                            )
                            is None
                        )
                        assert await rollback_verify_session.get(AITask, rollback_task_id) is None
                        assert (
                            await rollback_verify_session.scalar(
                                select(IdempotencyRecord).where(
                                    IdempotencyRecord.endpoint_key
                                    == _TestCaseGenerationService.ENDPOINT_KEY,
                                    IdempotencyRecord.idempotency_key == rollback_key,
                                )
                            )
                            is None
                        )

                        assert (
                            await rollback_verify_session.scalar(
                                select(_TestPointSnapshot.id).where(
                                    _TestPointSnapshot.test_case_generation_batch_id
                                    == rollback_batch_id
                                )
                            )
                            is None
                        )
                        assert (
                            await rollback_verify_session.scalar(
                                select(_TestCaseGenerationItem.id).where(
                                    _TestCaseGenerationItem.test_case_generation_batch_id
                                    == rollback_batch_id
                                )
                            )
                            is None
                        )
                        assert (
                            await rollback_verify_session.scalar(
                                select(OutboxEvent.id).where(
                                    OutboxEvent.task_id == rollback_task_id
                                )
                            )
                            is None
                        )
                        assert (
                            await rollback_verify_session.scalar(
                                select(AITaskEvent.id).where(
                                    AITaskEvent.task_id == rollback_task_id
                                )
                            )
                            is None
                        )

                    # Two concurrent same-key requests against the same source
                    # serialize on the G6 source row; the second returns the
                    # first transaction's resource rather than creating another.
                    concurrent_key = f"g7-concurrent-idempotency-{suffix}"
                    first_created = asyncio.Event()
                    release_first_create = asyncio.Event()
                    concurrent_results: list[tuple[UUID, UUID]] = []

                    async def first_idempotent_create() -> None:
                        async with factory() as first_session:
                            async with first_session.begin():
                                batch, task = await _TestCaseGenerationService(
                                    _TestCaseGenerationRepository(first_session),
                                    secret_store=secret_store,
                                ).create_batch(
                                    organization_id=organization_id,
                                    project_id=project_id,
                                    source_test_point_batch_id=generated_batch_uuid,
                                    actor_user_id=user_id,
                                    idempotency_key=concurrent_key,
                                    generation_profile=g7_generation_profile,
                                    options={"concurrent": True},
                                )
                                concurrent_results.append((batch.id, task.id))
                                first_created.set()
                                await release_first_create.wait()

                    async def second_idempotent_create() -> None:
                        async with factory() as second_session:
                            async with second_session.begin():
                                batch, task = await _TestCaseGenerationService(
                                    _TestCaseGenerationRepository(second_session),
                                    secret_store=secret_store,
                                ).create_batch(
                                    organization_id=organization_id,
                                    project_id=project_id,
                                    source_test_point_batch_id=generated_batch_uuid,
                                    actor_user_id=user_id,
                                    idempotency_key=concurrent_key,
                                    generation_profile=g7_generation_profile,
                                    options={"concurrent": True},
                                )
                                concurrent_results.append((batch.id, task.id))

                    first_create_task = asyncio.create_task(first_idempotent_create())
                    await asyncio.wait_for(first_created.wait(), timeout=5)
                    second_create_task = asyncio.create_task(second_idempotent_create())
                    await asyncio.sleep(0.1)
                    assert not second_create_task.done(), (
                        "The duplicate G7 request did not wait for the source row lock"
                    )
                    release_first_create.set()
                    await asyncio.wait_for(first_create_task, timeout=10)
                    await asyncio.wait_for(second_create_task, timeout=10)
                    assert len(concurrent_results) == 2
                    assert concurrent_results[0] == concurrent_results[1]

                    # Zero eligible points must reject before claiming the key
                    # or writing any G7 / G5 resource rows.
                    zero_eligible_key = f"g7-zero-eligible-{suffix}"
                    async with factory() as zero_baseline_session:
                        latest_batch_no_before_zero_eligible = await zero_baseline_session.scalar(
                            select(func.max(_TestCaseGenerationBatch.batch_no)).where(
                                _TestCaseGenerationBatch.source_test_point_batch_id
                                == generated_batch_uuid,
                                _TestCaseGenerationBatch.organization_id == organization_id,
                            )
                        )
                    async with factory() as inactive_session:
                        await inactive_session.execute(
                            update(_TestPoint)
                            .where(_TestPoint.id == generated_points[0].id)
                            .values(status="deleted")
                        )
                        await inactive_session.commit()
                    async with factory() as zero_session:
                        async with zero_session.begin():
                            with pytest.raises(HTTPException) as no_eligible:
                                await _TestCaseGenerationService(
                                    _TestCaseGenerationRepository(zero_session),
                                    secret_store=secret_store,
                                ).create_batch(
                                    organization_id=organization_id,
                                    project_id=project_id,
                                    source_test_point_batch_id=generated_batch_uuid,
                                    actor_user_id=user_id,
                                    idempotency_key=zero_eligible_key,
                                    generation_profile=g7_generation_profile,
                                    options={},
                                )
                            assert no_eligible.value.status_code == 422
                            assert no_eligible.value.detail["code"] == ("NO_ELIGIBLE_TEST_POINTS")
                    async with factory() as zero_verify_session:
                        latest_batch_no_after_zero_eligible = await zero_verify_session.scalar(
                            select(func.max(_TestCaseGenerationBatch.batch_no)).where(
                                _TestCaseGenerationBatch.source_test_point_batch_id
                                == generated_batch_uuid,
                                _TestCaseGenerationBatch.organization_id == organization_id,
                            )
                        )
                        assert latest_batch_no_after_zero_eligible == (
                            latest_batch_no_before_zero_eligible
                        )
                        assert (
                            await zero_verify_session.scalar(
                                select(AITask.id).where(AITask.idempotency_key == zero_eligible_key)
                            )
                            is None
                        )
                        assert (
                            await zero_verify_session.scalar(
                                select(IdempotencyRecord.id).where(
                                    IdempotencyRecord.endpoint_key
                                    == _TestCaseGenerationService.ENDPOINT_KEY,
                                    IdempotencyRecord.idempotency_key == zero_eligible_key,
                                )
                            )
                            is None
                        )
                    async with factory() as restore_session:
                        await restore_session.execute(
                            update(_TestPoint)
                            .where(_TestPoint.id == generated_points[0].id)
                            .values(status="active")
                        )
                        await restore_session.commit()

                    # HTTP Create API: accepted response, normalized DTO replay,
                    # strict rejection of internal config fields, and scoped 404.
                    g7_api_key = f"g7-http-create-{suffix}"
                    g7_api_url = (
                        f"/api/v1/projects/{project_id}/test-point-generation-batches/"
                        f"{generated_batch_uuid}/test-case-generation-batches"
                    )
                    g7_api_response = await client.post(
                        g7_api_url,
                        headers={**headers, "Idempotency-Key": g7_api_key},
                        json={"generation_profile": g7_generation_profile},
                    )
                    assert g7_api_response.status_code == 202, (
                        f"Expected 202, got {g7_api_response.status_code}: {g7_api_response.text}"
                    )
                    g7_api_data = g7_api_response.json()["data"]
                    assert g7_api_data["resource_type"] == "test_case_generation_batch"
                    assert g7_api_data["status"] == "queued"
                    g7_api_replay = await client.post(
                        g7_api_url,
                        headers={**headers, "Idempotency-Key": g7_api_key},
                        json={"generation_profile": g7_generation_profile},
                    )
                    assert g7_api_replay.status_code == 202
                    assert (
                        g7_api_replay.json()["data"]["resource_id"] == (g7_api_data["resource_id"])
                    )
                    g7_api_hash_conflict = await client.post(
                        g7_api_url,
                        headers={**headers, "Idempotency-Key": g7_api_key},
                        json={"options": {"include_test_data": False}},
                    )
                    assert g7_api_hash_conflict.status_code == 409
                    assert g7_api_hash_conflict.json()["error"]["code"] == (
                        "IDEMPOTENCY_KEY_REUSED"
                    )
                    g7_api_source_conflict = await client.post(
                        (
                            f"/api/v1/projects/{project_id}/test-point-generation-batches/"
                            f"{uuid4()}/test-case-generation-batches"
                        ),
                        headers={**headers, "Idempotency-Key": g7_api_key},
                        json={},
                    )
                    assert g7_api_source_conflict.status_code == 409
                    assert g7_api_source_conflict.json()["error"]["code"] == (
                        "IDEMPOTENCY_KEY_REUSED"
                    )
                    g7_api_concurrent_key = f"g7-http-concurrent-{suffix}"

                    async def post_g7_create_concurrently():
                        return await client.post(
                            g7_api_url,
                            headers={**headers, "Idempotency-Key": g7_api_concurrent_key},
                            json={"generation_profile": g7_generation_profile},
                        )

                    g7_concurrent_responses = await asyncio.gather(
                        post_g7_create_concurrently(),
                        post_g7_create_concurrently(),
                    )
                    assert [response.status_code for response in g7_concurrent_responses] == [
                        202,
                        202,
                    ]
                    g7_concurrent_ids = {
                        response.json()["data"]["resource_id"]
                        for response in g7_concurrent_responses
                    }
                    assert len(g7_concurrent_ids) == 1
                    g7_api_invalid = await client.post(
                        g7_api_url,
                        headers={**headers, "Idempotency-Key": f"g7-invalid-{suffix}"},
                        json={"model_config_id": str(model_id)},
                    )
                    assert g7_api_invalid.status_code == 422
                    g7_api_wrong_project = await client.post(
                        (
                            f"/api/v1/projects/{same_org_other_project_id}/"
                            f"test-point-generation-batches/{generated_batch_uuid}/"
                            "test-case-generation-batches"
                        ),
                        headers={**headers, "Idempotency-Key": f"g7-wrong-scope-{suffix}"},
                        json={},
                    )
                    assert g7_api_wrong_project.status_code == 404

                    # G7-10D: fail through the real HTTP route after the Service has
                    # flushed its complete G7/G5 write set but before the route commits.
                    rollback_http_key = f"g7-http-midflight-rollback-{suffix}"
                    rollback_http_ids: dict[str, UUID] = {}
                    original_create_batch = _TestCaseGenerationService.create_batch

                    async def fail_after_g7_flush(
                        service: _TestCaseGenerationService,
                        *,
                        organization_id: UUID,
                        project_id: UUID,
                        source_test_point_batch_id: UUID,
                        actor_user_id: UUID,
                        idempotency_key: str,
                        generation_profile: str,
                        options: dict[str, object],
                    ) -> tuple[_TestCaseGenerationBatch, AITask]:
                        batch, task = await original_create_batch(
                            service,
                            organization_id=organization_id,
                            project_id=project_id,
                            source_test_point_batch_id=source_test_point_batch_id,
                            actor_user_id=actor_user_id,
                            idempotency_key=idempotency_key,
                            generation_profile=generation_profile,
                            options=options,
                        )
                        rollback_http_ids["batch_id"] = batch.id
                        rollback_http_ids["task_id"] = task.id
                        raise HTTPException(
                            status_code=500,
                            detail={
                                "code": "G7_INJECTED_HTTP_FAILURE",
                                "message": "Injected failure after G7 write-set flush",
                            },
                        )

                    with patch.object(
                        _TestCaseGenerationService,
                        "create_batch",
                        new=fail_after_g7_flush,
                    ):
                        rollback_http_response = await client.post(
                            g7_api_url,
                            headers={
                                **headers,
                                "Idempotency-Key": rollback_http_key,
                            },
                            json={"generation_profile": g7_generation_profile},
                        )
                    assert rollback_http_response.status_code == 500
                    rollback_http_batch_id = rollback_http_ids["batch_id"]
                    rollback_http_task_id = rollback_http_ids["task_id"]

                    # A fresh PostgreSQL Session must see none of the staged rows.
                    async with factory() as rollback_http_verify:
                        assert (
                            await rollback_http_verify.scalar(
                                select(func.count())
                                .select_from(_TestCaseGenerationBatch)
                                .where(_TestCaseGenerationBatch.id == rollback_http_batch_id)
                            )
                            == 0
                        )
                        assert (
                            await rollback_http_verify.scalar(
                                select(func.count())
                                .select_from(_TestPointSnapshot)
                                .where(
                                    _TestPointSnapshot.test_case_generation_batch_id
                                    == rollback_http_batch_id
                                )
                            )
                            == 0
                        )
                        assert (
                            await rollback_http_verify.scalar(
                                select(func.count())
                                .select_from(_TestCaseGenerationItem)
                                .where(
                                    _TestCaseGenerationItem.test_case_generation_batch_id
                                    == rollback_http_batch_id
                                )
                            )
                            == 0
                        )
                        assert (
                            await rollback_http_verify.scalar(
                                select(func.count())
                                .select_from(AITask)
                                .where(AITask.id == rollback_http_task_id)
                            )
                            == 0
                        )
                        for model in (AITaskAttempt, AITaskEvent, OutboxEvent):
                            assert (
                                await rollback_http_verify.scalar(
                                    select(func.count())
                                    .select_from(model)
                                    .where(model.task_id == rollback_http_task_id)
                                )
                                == 0
                            )
                        assert (
                            await rollback_http_verify.scalar(
                                select(func.count())
                                .select_from(IdempotencyRecord)
                                .where(IdempotencyRecord.idempotency_key == rollback_http_key)
                            )
                            == 0
                        )

                    # The failed request must not reserve its idempotency key.
                    rollback_http_retry = await client.post(
                        g7_api_url,
                        headers={
                            **headers,
                            "Idempotency-Key": rollback_http_key,
                        },
                        json={"generation_profile": g7_generation_profile},
                    )
                    assert rollback_http_retry.status_code == 202
                    assert rollback_http_retry.json()["data"]["resource_id"] != str(
                        rollback_http_batch_id
                    )

                    async def append_g6_edit(
                        edit_session: AsyncSession, point: _TestPoint, version_no: int
                    ) -> _TestPointVersion:
                        content = dict(point.current_content)
                        content["title"] = f"Refund edit version {version_no}"
                        digest = hashlib.sha256(
                            json.dumps(
                                content,
                                ensure_ascii=False,
                                sort_keys=True,
                                separators=(",", ":"),
                            ).encode("utf-8")
                        ).hexdigest()
                        version = _TestPointVersion(
                            id=uuid4(),
                            organization_id=organization_id,
                            project_id=project_id,
                            test_point_id=point.id,
                            version_no=version_no,
                            content=content,
                            content_sha256=digest,
                            change_source="user_edit",
                            created_by=user_id,
                        )
                        edit_session.add(version)
                        await edit_session.flush()
                        point.current_version_id = version.id
                        point.current_version_no = version_no
                        point.current_content = content
                        await edit_session.flush()
                        return version

                    # Race A: G7 owns the TestPoint lock first. The G6 edit must
                    # wait; the committed Snapshot therefore references V1.
                    async with factory() as g7_snapshot_session:
                        async with g7_snapshot_session.begin():
                            g7_batch = await g7_snapshot_session.get(
                                _TestCaseGenerationBatch, snapshot_batch_ids[0]
                            )
                            assert g7_batch is not None
                            repository = _TestCaseGenerationRepository(g7_snapshot_session)
                            locked_batch = await repository.lock_source_batch(
                                organization_id=organization_id,
                                project_id=project_id,
                                source_test_point_batch_id=generated_batch_uuid,
                            )
                            assert locked_batch is not None
                            locked = await repository.lock_source_test_points(
                                organization_id=organization_id,
                                project_id=project_id,
                                source_test_point_batch_id=generated_batch_uuid,
                            )
                            selected = next(
                                row for row in locked if row.point.id == generated_points[0].id
                            )
                            assert selected.current_version is not None
                            assert selected.current_version.version_no == 1
                            source_dto = SimpleNamespace(
                                test_point_id=selected.point.id,
                                version_id=selected.current_version.id,
                                analysis_id=analysis_id,
                                module_id=analysis_module_id,
                                point_key=selected.point.point_key,
                                content_snapshot=selected.current_version.content,
                                content_sha256=selected.current_version.content_sha256,
                            )
                            snapshots = await repository.create_source_snapshots(
                                test_case_generation_batch=g7_batch,
                                eligible_points=[source_dto],
                            )
                            assert snapshots[0].source_test_point_version_id == generated_version.id

                            async def g6_edit_waiting_for_snapshot() -> None:
                                async with factory() as editor_session:
                                    async with editor_session.begin():
                                        point = await editor_session.scalar(
                                            select(_TestPoint)
                                            .where(_TestPoint.id == generated_points[0].id)
                                            .with_for_update()
                                        )
                                        assert point is not None
                                        await append_g6_edit(editor_session, point, 2)

                            edit_waiter = asyncio.create_task(g6_edit_waiting_for_snapshot())
                            await asyncio.sleep(0.1)
                            assert not edit_waiter.done(), (
                                "G6 edit must wait until G7 Snapshot transaction commits"
                            )
                    await asyncio.wait_for(edit_waiter, timeout=5)
                    async with factory() as verify_session:
                        snapshot = await verify_session.scalar(
                            select(_TestPointSnapshot).where(
                                _TestPointSnapshot.test_case_generation_batch_id
                                == snapshot_batch_ids[0]
                            )
                        )
                        point_after_edit = await verify_session.get(
                            _TestPoint, generated_points[0].id
                        )
                        assert snapshot is not None
                        assert snapshot.source_test_point_version_id == generated_version.id
                        assert point_after_edit is not None
                        assert point_after_edit.current_version_no == 2

                    # Race B: G6 commits V3 while holding the row lock first.
                    # G7 waits, then selects V3 and snapshots that exact version.
                    editor_locked_for_v3 = asyncio.Event()
                    release_editor_v3 = asyncio.Event()

                    async def g6_edit_holding_before_snapshot() -> None:
                        async with factory() as editor_session:
                            async with editor_session.begin():
                                point = await editor_session.scalar(
                                    select(_TestPoint)
                                    .where(_TestPoint.id == generated_points[0].id)
                                    .with_for_update()
                                )
                                assert point is not None
                                await append_g6_edit(editor_session, point, 3)
                                editor_locked_for_v3.set()
                                await release_editor_v3.wait()

                    async def g7_snapshot_after_g6_commit() -> None:
                        async with factory() as g7_session:
                            async with g7_session.begin():
                                g7_batch = await g7_session.get(
                                    _TestCaseGenerationBatch, snapshot_batch_ids[1]
                                )
                                assert g7_batch is not None
                                repository = _TestCaseGenerationRepository(g7_session)
                                locked_batch = await repository.lock_source_batch(
                                    organization_id=organization_id,
                                    project_id=project_id,
                                    source_test_point_batch_id=generated_batch_uuid,
                                )
                                assert locked_batch is not None
                                locked = await repository.lock_source_test_points(
                                    organization_id=organization_id,
                                    project_id=project_id,
                                    source_test_point_batch_id=generated_batch_uuid,
                                )
                                selected = next(
                                    row for row in locked if row.point.id == generated_points[0].id
                                )
                                assert selected.current_version is not None
                                assert selected.current_version.version_no == 3
                                snapshot_rows = await repository.create_source_snapshots(
                                    test_case_generation_batch=g7_batch,
                                    eligible_points=[
                                        SimpleNamespace(
                                            test_point_id=selected.point.id,
                                            version_id=selected.current_version.id,
                                            point_key=selected.point.point_key,
                                            content_snapshot=selected.current_version.content,
                                            content_sha256=selected.current_version.content_sha256,
                                        )
                                    ],
                                )
                                assert snapshot_rows[0].source_test_point_version_id == (
                                    selected.current_version.id
                                )

                    editor_v3 = asyncio.create_task(g6_edit_holding_before_snapshot())
                    await asyncio.wait_for(editor_locked_for_v3.wait(), timeout=5)
                    g7_v3_waiter = asyncio.create_task(g7_snapshot_after_g6_commit())
                    await asyncio.sleep(0.1)
                    assert not g7_v3_waiter.done(), (
                        "G7 Snapshot must wait while G6 holds the TestPoint row lock"
                    )
                    release_editor_v3.set()
                    await asyncio.wait_for(editor_v3, timeout=5)
                    await asyncio.wait_for(g7_v3_waiter, timeout=5)
                    async with factory() as verify_session:
                        snapshot = await verify_session.scalar(
                            select(_TestPointSnapshot).where(
                                _TestPointSnapshot.test_case_generation_batch_id
                                == snapshot_batch_ids[1]
                            )
                        )
                        assert snapshot is not None
                        assert snapshot.source_test_point_version_id != generated_version.id
                        snapshotted_version = await verify_session.get(
                            _TestPointVersion, snapshot.source_test_point_version_id
                        )
                        assert snapshotted_version is not None
                        assert snapshotted_version.version_no == 3
                        assert snapshot.content_snapshot == snapshotted_version.content

                    # A failure after the Snapshot flush must roll back the row.
                    async with factory() as rollback_session:
                        with pytest.raises(RuntimeError, match="force snapshot rollback"):
                            async with rollback_session.begin():
                                rollback_batch = await rollback_session.get(
                                    _TestCaseGenerationBatch, snapshot_batch_ids[2]
                                )
                                assert rollback_batch is not None
                                repository = _TestCaseGenerationRepository(rollback_session)
                                locked = await repository.lock_source_test_points(
                                    organization_id=organization_id,
                                    project_id=project_id,
                                    source_test_point_batch_id=generated_batch_uuid,
                                )
                                selected = next(
                                    row for row in locked if row.point.id == generated_points[0].id
                                )
                                assert selected.current_version is not None
                                await repository.create_source_snapshots(
                                    test_case_generation_batch=rollback_batch,
                                    eligible_points=[
                                        SimpleNamespace(
                                            test_point_id=selected.point.id,
                                            version_id=selected.current_version.id,
                                            point_key=selected.point.point_key,
                                            content_snapshot=selected.current_version.content,
                                            content_sha256=selected.current_version.content_sha256,
                                        )
                                    ],
                                )
                                raise RuntimeError("force snapshot rollback")
                    async with factory() as verify_session:
                        rolled_back_snapshot = await verify_session.scalar(
                            select(_TestPointSnapshot).where(
                                _TestPointSnapshot.test_case_generation_batch_id
                                == snapshot_batch_ids[2]
                            )
                        )
                        assert rolled_back_snapshot is None

                    # G7-10B Service-level race A: G7's real create_batch service
                    # acquires the source/TestPoint locks first; G6's real update_point
                    # service must wait, so the immutable Snapshot remains on V3.
                    async with factory() as g7_service_session:
                        async with g7_service_session.begin():
                            g7_service = _TestCaseGenerationService(
                                _TestCaseGenerationRepository(g7_service_session),
                                secret_store=secret_store,
                            )
                            service_race_a_batch, _ = await g7_service.create_batch(
                                organization_id=organization_id,
                                project_id=project_id,
                                source_test_point_batch_id=generated_batch_uuid,
                                actor_user_id=user_id,
                                idempotency_key=f"g7-10b-service-g7-first-{suffix}",
                                generation_profile=g7_generation_profile,
                                options={"g7_10b_race": "g7-first"},
                            )
                            service_race_a_batch_id = service_race_a_batch.id

                            async def g6_update_waiting_for_g7_service() -> None:
                                async with factory() as editor_session:
                                    point = await _TestPointAssetService(editor_session).get_point(
                                        organization_id,
                                        project_id,
                                        generated_points[0].id,
                                    )
                                    content = dict(point.current_content)
                                    content["title"] = "Refund edit after G7 snapshot"
                                    await _TestPointAssetService(editor_session).update_point(
                                        organization_id=organization_id,
                                        project_id=project_id,
                                        test_point_id=generated_points[0].id,
                                        actor_user_id=user_id,
                                        expected_version_no=3,
                                        content=content,
                                        change_summary="G7-10B G6 edit waits for G7 snapshot",
                                    )

                            g6_after_g7_task = asyncio.create_task(
                                g6_update_waiting_for_g7_service()
                            )
                            await asyncio.sleep(0.1)
                            assert not g6_after_g7_task.done(), (
                                "G6 update_point Service must wait for G7 create_batch locks"
                            )
                    await asyncio.wait_for(g6_after_g7_task, timeout=5)

                    async with factory() as verify_service_race_a:
                        race_a_snapshot = await verify_service_race_a.scalar(
                            select(_TestPointSnapshot).where(
                                _TestPointSnapshot.test_case_generation_batch_id
                                == service_race_a_batch_id
                            )
                        )
                        race_a_point = await verify_service_race_a.get(
                            _TestPoint, generated_points[0].id
                        )
                        race_a_source_version = (
                            await verify_service_race_a.get(
                                _TestPointVersion, race_a_snapshot.source_test_point_version_id
                            )
                            if race_a_snapshot is not None
                            else None
                        )
                        assert race_a_snapshot is not None
                        assert race_a_point is not None
                        assert race_a_point.current_version_no == 4
                        assert race_a_source_version is not None
                        race_a_current_version = await verify_service_race_a.get(
                            _TestPointVersion, race_a_point.current_version_id
                        )
                        assert race_a_current_version is not None
                        assert race_a_current_version.version_no == 4
                        assert (
                            race_a_current_version.id
                            != race_a_snapshot.source_test_point_version_id
                        )
                        assert race_a_point.current_content == race_a_current_version.content
                        assert race_a_snapshot.content_snapshot != race_a_point.current_content
                        assert race_a_source_version.version_no == 3
                        assert race_a_snapshot.source_test_point_version_id == (
                            race_a_source_version.id
                        )
                        assert race_a_snapshot.content_snapshot == race_a_source_version.content
                        assert race_a_snapshot.content_sha256 == (
                            race_a_source_version.content_sha256
                        )
                        assert (
                            hashlib.sha256(
                                json.dumps(
                                    race_a_snapshot.content_snapshot,
                                    ensure_ascii=False,
                                    sort_keys=True,
                                    separators=(",", ":"),
                                ).encode("utf-8")
                            ).hexdigest()
                            == race_a_snapshot.content_sha256
                        )

                    # G7-10B Service-level race B: G6's real update_point service
                    # acquires the row lock first. Gate its commit only in this test
                    # so G7's real create_batch service is forced to wait on that lock.
                    async with factory() as point_before_race_b_session:
                        point_before_race_b = await _TestPointAssetService(
                            point_before_race_b_session
                        ).get_point(
                            organization_id,
                            project_id,
                            generated_points[0].id,
                        )
                        race_b_content = dict(point_before_race_b.current_content)
                        race_b_content["title"] = "Refund edit committed before G7 snapshot"
                    g6_commit_entered = asyncio.Event()
                    release_g6_commit = asyncio.Event()

                    async def g6_update_holding_lock_until_release() -> None:
                        async with factory() as editor_session:
                            original_commit = editor_session.commit

                            async def gated_commit() -> None:
                                g6_commit_entered.set()
                                await release_g6_commit.wait()
                                await original_commit()

                            editor_session.commit = gated_commit
                            await _TestPointAssetService(editor_session).update_point(
                                organization_id=organization_id,
                                project_id=project_id,
                                test_point_id=generated_points[0].id,
                                actor_user_id=user_id,
                                expected_version_no=4,
                                content=race_b_content,
                                change_summary="G7-10B G6 update commits before G7 snapshot",
                            )

                    async def g7_create_after_g6_service_commit() -> UUID:
                        async with factory() as g7_session:
                            async with g7_session.begin():
                                service = _TestCaseGenerationService(
                                    _TestCaseGenerationRepository(g7_session),
                                    secret_store=secret_store,
                                )
                                batch, _ = await service.create_batch(
                                    organization_id=organization_id,
                                    project_id=project_id,
                                    source_test_point_batch_id=generated_batch_uuid,
                                    actor_user_id=user_id,
                                    idempotency_key=f"g7-10b-service-g6-first-{suffix}",
                                    generation_profile=g7_generation_profile,
                                    options={"g7_10b_race": "g6-first"},
                                )
                                return batch.id

                    g6_service_update_task = asyncio.create_task(
                        g6_update_holding_lock_until_release()
                    )
                    await asyncio.wait_for(g6_commit_entered.wait(), timeout=5)
                    g7_after_g6_service_task = asyncio.create_task(
                        g7_create_after_g6_service_commit()
                    )
                    try:
                        await asyncio.sleep(0.1)
                        assert not g7_after_g6_service_task.done(), (
                            "G7 create_batch Service must wait while G6 update_point "
                            "holds the TestPoint row lock"
                        )
                    finally:
                        release_g6_commit.set()
                    await asyncio.wait_for(g6_service_update_task, timeout=5)
                    service_race_b_batch_id = await asyncio.wait_for(
                        g7_after_g6_service_task, timeout=5
                    )

                    async with factory() as verify_service_race_b:
                        race_b_snapshot = await verify_service_race_b.scalar(
                            select(_TestPointSnapshot).where(
                                _TestPointSnapshot.test_case_generation_batch_id
                                == service_race_b_batch_id
                            )
                        )
                        race_b_point = await verify_service_race_b.get(
                            _TestPoint, generated_points[0].id
                        )
                        race_b_source_version = (
                            await verify_service_race_b.get(
                                _TestPointVersion, race_b_snapshot.source_test_point_version_id
                            )
                            if race_b_snapshot is not None
                            else None
                        )
                        assert race_b_snapshot is not None
                        assert race_b_point is not None
                        assert race_b_point.current_version_no == 5
                        assert race_b_source_version is not None
                        assert race_b_source_version.version_no == 5
                        assert race_b_point.current_version_id == race_b_source_version.id
                        assert race_b_point.current_content == race_b_source_version.content
                        assert race_b_snapshot.source_test_point_version_id == (
                            race_b_source_version.id
                        )
                        assert race_b_snapshot.content_snapshot == race_b_source_version.content
                        assert race_b_snapshot.content_sha256 == (
                            race_b_source_version.content_sha256
                        )
                        assert (
                            hashlib.sha256(
                                json.dumps(
                                    race_b_snapshot.content_snapshot,
                                    ensure_ascii=False,
                                    sort_keys=True,
                                    separators=(",", ":"),
                                ).encode("utf-8")
                            ).hexdigest()
                            == race_b_snapshot.content_sha256
                        )

                    generated_version_id = generated_version.id
                    original_version_content = generated_version.content
                    original_version_hash = generated_version.content_sha256
                    assert consumed_batch.result_summary["generated_count"] == 1
                    assert consumed_batch.result_summary["usage"]["total_tokens"] == 180
                    with pytest.raises(DBAPIError):
                        await session.execute(
                            update(_TestPointVersion)
                            .where(_TestPointVersion.id == generated_version_id)
                            .values(content={"tampered": True})
                        )
                    await session.rollback()
                    with pytest.raises(DBAPIError):
                        await session.execute(
                            delete(_TestPointVersion).where(
                                _TestPointVersion.id == generated_version_id
                            )
                        )
                    await session.rollback()
                    immutable_version = await session.get(_TestPointVersion, generated_version_id)
                    assert immutable_version is not None
                    assert immutable_version.content == original_version_content
                    assert immutable_version.content_sha256 == original_version_hash
                assert len(provider_requests) == 1
                assert provider_requests[0]["headers"]["Authorization"] == (
                    "Bearer g6-s7-4-provider-key"
                )

                batches = await client.get(
                    f"/api/v1/projects/{project_id}/test-point-generation-batches",
                    headers=headers,
                )
                assert batches.status_code == 200
                assert any(row["id"] == str(batch_id) for row in batches.json()["data"])
                batch_detail = await client.get(
                    f"/api/v1/projects/{project_id}/test-point-generation-batches/{batch_id}",
                    headers=headers,
                )
                assert batch_detail.status_code == 200
                assert batch_detail.json()["data"]["context_sha256"] == source_context_sha256
                source_context = await client.get(
                    f"/api/v1/projects/{project_id}/test-point-generation-batches/{batch_id}/source-context",
                    headers=headers,
                )
                assert source_context.status_code == 200
                assert source_context.json()["data"]["context_sha256"] == source_context_sha256
                assert source_context.json()["data"]["business_rules"][0]["rule_id"] == "REQ-001"
                assert source_context.json()["data"]["business_rules"][0]["module_id"] == str(
                    analysis_module_id
                )
                assert source_context.json()["data"]["modules"] == [
                    {
                        "module_id": str(analysis_module_id),
                        "module_key": "REFUND",
                        "module_name": "Refund",
                        "is_other": False,
                    },
                    {
                        "module_id": str(other_module_id),
                        "module_key": "OTHER",
                        "module_name": "其他模块",
                        "is_other": True,
                    },
                ]

                points = await client.get(
                    f"/api/v1/projects/{project_id}/test-point-generation-batches/{batch_id}/test-points",
                    headers=headers,
                )
                assert points.status_code == 200
                assert points.json()["data"][0]["id"] == str(point_id)
                assert points.json()["data"][0]["analysis_id"] == str(analysis_id)
                assert points.json()["data"][0]["module_id"] == str(analysis_module_id)
                assert points.json()["data"][0]["module_key"] == "REFUND"
                assert points.json()["data"][0]["module_name"] == "Refund"
                assert points.json()["data"][0]["is_other"] is False
                point_detail = await client.get(
                    f"/api/v1/projects/{project_id}/test-points/{point_id}", headers=headers
                )
                assert point_detail.status_code == 200
                assert point_detail.json()["data"]["current_version_no"] == 1
                assert point_detail.json()["data"]["module_id"] == str(analysis_module_id)
                assert point_detail.json()["data"]["module_name"] == "Refund"
                versions = await client.get(
                    f"/api/v1/projects/{project_id}/test-points/{point_id}/versions",
                    headers=headers,
                )
                assert versions.status_code == 200
                assert [row["version_no"] for row in versions.json()["data"]] == [1]
                assert versions.json()["data"][0]["module_id"] == str(analysis_module_id)
                assert versions.json()["data"][0]["module_name"] == "Refund"
                assert versions.json()["data"][0]["is_other"] is False

                rejected_edit = await client.patch(
                    f"/api/v1/projects/{project_id}/test-points/{point_id}",
                    headers=headers,
                    json={
                        "expected_version_no": 1,
                        "content": {**point_content, "source_rule": "forged requirement text"},
                    },
                )
                assert rejected_edit.status_code == 422
                assert rejected_edit.json()["error"]["code"] == (
                    "TEST_POINT_CONTENT_VALIDATION_FAILED"
                )
                rejected_module_edit = await client.patch(
                    f"/api/v1/projects/{project_id}/test-points/{point_id}",
                    headers=headers,
                    json={
                        "expected_version_no": 1,
                        "content": {**point_content, "module": "其他模块"},
                    },
                )
                assert rejected_module_edit.status_code == 422
                assert rejected_module_edit.json()["error"]["code"] == (
                    "TEST_POINT_MODULE_IMMUTABLE"
                )
                unchanged_versions = await client.get(
                    f"/api/v1/projects/{project_id}/test-points/{point_id}/versions",
                    headers=headers,
                )
                assert [row["version_no"] for row in unchanged_versions.json()["data"]] == [1]

                invalid_structure_edit = await client.patch(
                    f"/api/v1/projects/{project_id}/test-points/{point_id}",
                    headers=headers,
                    json={
                        "expected_version_no": 1,
                        "content": {**point_content, "title": "   "},
                    },
                )
                assert invalid_structure_edit.status_code == 422
                assert invalid_structure_edit.json()["error"]["code"] == (
                    "TEST_POINT_CONTENT_VALIDATION_FAILED"
                )
                assert (
                    invalid_structure_edit.json()["error"]["details"]["validation"]["passed"]
                    is False
                )
                unchanged_after_structure_error = await client.get(
                    f"/api/v1/projects/{project_id}/test-points/{point_id}/versions",
                    headers=headers,
                )
                assert [
                    row["version_no"] for row in unchanged_after_structure_error.json()["data"]
                ] == [1]

                concurrent_edit_responses = await asyncio.gather(
                    client.patch(
                        f"/api/v1/projects/{project_id}/test-points/{point_id}",
                        headers=headers,
                        json={
                            "expected_version_no": 1,
                            "content": {**point_content, "title": "Submit refund request A"},
                        },
                    ),
                    client.patch(
                        f"/api/v1/projects/{project_id}/test-points/{point_id}",
                        headers=headers,
                        json={
                            "expected_version_no": 1,
                            "content": {**point_content, "title": "Submit refund request B"},
                        },
                    ),
                )
                edit_statuses = sorted(
                    response.status_code for response in concurrent_edit_responses
                )
                assert edit_statuses == [200, 409]
                edit_conflict = next(
                    response
                    for response in concurrent_edit_responses
                    if response.status_code == 409
                )
                assert edit_conflict.json()["error"]["code"] == "RESOURCE_VERSION_CONFLICT"
                assert edit_conflict.json()["error"]["details"]["current_version_no"] == 2
                edit_success = next(
                    response
                    for response in concurrent_edit_responses
                    if response.status_code == 200
                )
                assert edit_success.json()["data"]["current_version_no"] == 2
                assert edit_success.json()["data"]["module_id"] == str(analysis_module_id)
                assert edit_success.json()["data"]["module_name"] == "Refund"
                history = await client.get(
                    f"/api/v1/projects/{project_id}/test-points/{point_id}/versions",
                    headers=headers,
                )
                assert history.status_code == 200
                assert [row["version_no"] for row in history.json()["data"]] == [2, 1]
                assert history.json()["data"][0]["change_source"] == "user_edit"
                assert history.json()["data"][1]["version_no"] == 1

                # A TestPoint read-only member may inspect the asset and its history,
                # but cannot PATCH it. The denied write must not append a version.
                read_only_login = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": f"g7-read-{suffix}@example.com",
                        "password": "Correct-Horse-Battery-12!",
                    },
                )
                assert read_only_login.status_code == 200
                read_only_headers = {
                    "Authorization": f"Bearer {read_only_login.json()['data']['access_token']}"
                }
                read_only_detail = await client.get(
                    f"/api/v1/projects/{project_id}/test-points/{point_id}",
                    headers=read_only_headers,
                )
                assert read_only_detail.status_code == 200
                read_only_history = await client.get(
                    f"/api/v1/projects/{project_id}/test-points/{point_id}/versions",
                    headers=read_only_headers,
                )
                assert read_only_history.status_code == 200
                denied_read_only_edit = await client.patch(
                    f"/api/v1/projects/{project_id}/test-points/{point_id}",
                    headers=read_only_headers,
                    json={
                        "expected_version_no": 2,
                        "content": {
                            **edit_success.json()["data"]["content"],
                            "title": "Unauthorized read-only edit",
                        },
                    },
                )
                assert denied_read_only_edit.status_code == 404
                history_after_denied_edit = await client.get(
                    f"/api/v1/projects/{project_id}/test-points/{point_id}/versions",
                    headers=headers,
                )
                assert [row["version_no"] for row in history_after_denied_edit.json()["data"]] == [
                    2,
                    1,
                ]

                # The edited current version must remain eligible for the real G7
                # TestCase source-admission path, and its immutable snapshot must
                # bind to that exact edited version rather than the original V1.
                async with factory() as admission_session:
                    async with admission_session.begin():
                        g7_service = _TestCaseGenerationService(
                            _TestCaseGenerationRepository(admission_session),
                            secret_store=secret_store,
                        )
                        edited_admission = await g7_service.inspect_source(
                            organization_id=organization_id,
                            project_id=project_id,
                            source_test_point_batch_id=batch_id,
                        )
                        assert len(edited_admission.eligible) == 1
                        admitted_source = edited_admission.eligible[0]
                        assert admitted_source.version_no == 2
                        assert admitted_source.content_snapshot["title"] in {
                            "Submit refund request A",
                            "Submit refund request B",
                        }
                        assert (
                            admitted_source.content_sha256
                            == hashlib.sha256(
                                json.dumps(
                                    admitted_source.content_snapshot,
                                    ensure_ascii=False,
                                    sort_keys=True,
                                    separators=(",", ":"),
                                ).encode("utf-8")
                            ).hexdigest()
                        )

                        # Persist a dedicated G7 batch fixture without consuming the
                        # source batch's production batch-number allocation sequence used
                        # by the remainder of this integration test.
                        admitted_batch_id = uuid4()
                        admitted_task_id = uuid4()
                        admission_session.add(
                            AITask(
                                id=admitted_task_id,
                                organization_id=organization_id,
                                project_id=project_id,
                                task_type="test_case_generation",
                                status="queued",
                                idempotency_key=f"g8-05-edited-source-admission-{suffix}",
                                business_type="test_case_generation",
                                business_id=admitted_batch_id,
                                model_config_id=model_id,
                                prompt_version_id=g7_prompt_version_id,
                                execution_snapshot={
                                    "business_type": "test_case_generation",
                                    "source_test_point_batch_id": str(batch_id),
                                },
                                created_by=user_id,
                            )
                        )
                        admitted_batch = _TestCaseGenerationBatch(
                            id=admitted_batch_id,
                            organization_id=organization_id,
                            project_id=project_id,
                            document_id=document_id,
                            document_version_id=document_version_id,
                            analysis_id=analysis_id,
                            source_test_point_batch_id=batch_id,
                            ai_task_id=admitted_task_id,
                            batch_no=999,
                            status="queued",
                            prompt_version_id=g7_prompt_version_id,
                            model_config_id=model_id,
                            requested_by=user_id,
                        )
                        admission_session.add(admitted_batch)
                        await admission_session.flush()
                        admitted_snapshots = await g7_service.create_snapshots(
                            test_case_generation_batch=admitted_batch,
                            admission=edited_admission,
                        )
                        assert len(admitted_snapshots) == 1

                async with factory() as verify_admission_session:
                    edited_snapshot = await verify_admission_session.scalar(
                        select(_TestPointSnapshot).where(
                            _TestPointSnapshot.test_case_generation_batch_id == admitted_batch_id
                        )
                    )
                    assert edited_snapshot is not None
                    assert (
                        edited_snapshot.source_test_point_version_id == admitted_source.version_id
                    )
                    assert edited_snapshot.content_snapshot == admitted_source.content_snapshot
                    assert edited_snapshot.content_sha256 == admitted_source.content_sha256

        async with factory() as session:
            stored_point = await session.get(_TestPoint, point_id)
            assert stored_point is not None
            assert stored_point.current_version_no == 2
            assert stored_point.current_content["title"] in {
                "Submit refund request A",
                "Submit refund request B",
            }
            assert (
                await session.scalar(
                    select(_TestPointVersion.id).where(
                        _TestPointVersion.test_point_id == point_id,
                        _TestPointVersion.version_no == 1,
                    )
                )
                == version_id
            )

        # G7-06 real PostgreSQL Writer + dedicated Worker Runtime acceptance.
        g7_batch_id, g7_task_id = uuid4(), uuid4()
        g7_snapshot_id, g7_item_id = uuid4(), uuid4()
        async with factory() as session:
            source_g6_batch = await session.get(_TestPointGenerationBatch, batch_id)
            source_point = await session.get(_TestPoint, point_id)
            assert source_g6_batch is not None
            assert source_point is not None
            frozen_context_snapshot = source_g6_batch.context_snapshot
            frozen_context_sha256 = source_g6_batch.context_sha256
            frozen_point_key = source_point.point_key
        canonical_source = json.dumps(
            point_content, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        frozen_source_sha = hashlib.sha256(canonical_source.encode("utf-8")).hexdigest()
        g7_execution_snapshot = {
            "model_config_id": str(model_id),
            "model_code": "g6-s7-api-model",
            "model_parameters": {},
            "model_capabilities": {},
            "provider_config_id": str(provider_id),
            "provider_adapter_key": "openai_compatible",
            "provider_base_url": provider_base_url,
            "prompt_template_id": str(g7_template_id),
            "prompt_code": "default",
            "prompt_business_type": "test_case_generation",
            "prompt_version_id": str(g7_prompt_version_id),
            "prompt_version_no": 1,
            "prompt_text": "Generate test cases from frozen TestPoint snapshots",
            "prompt_variables_schema": {"type": "object"},
            "prompt_output_schema": {"type": "object"},
            "business_type": "test_case_generation",
            "project_id": str(project_id),
            "source_test_point_batch_id": str(batch_id),
            "source_analysis_id": str(analysis_id),
            "source_document_id": str(document_id),
            "source_document_version_id": str(document_version_id),
            "source_context_sha256": frozen_context_sha256,
            "context_snapshot": frozen_context_snapshot,
            "context_sha256": frozen_context_sha256,
            "batch_id": str(g7_batch_id),
            "analysis_id": str(analysis_id),
            "generation_profile": "default",
            "options": {},
            "source_snapshots": [
                {
                    "snapshot_id": str(g7_snapshot_id),
                    "source_test_point_id": str(point_id),
                    "source_test_point_version_id": str(version_id),
                    "point_key": frozen_point_key,
                    "content_sha256": frozen_source_sha,
                }
            ],
        }
        async with factory() as session:
            session.add(
                AITask(
                    id=g7_task_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    task_type="test_case_generation",
                    status="queued",
                    idempotency_key=f"g7-runtime-{suffix}",
                    business_type="test_case_generation",
                    business_id=g7_batch_id,
                    model_config_id=model_id,
                    prompt_version_id=g7_prompt_version_id,
                    execution_snapshot=g7_execution_snapshot,
                    created_by=user_id,
                    progress_total=1,
                )
            )
            await session.flush()
            session.add(
                _TestCaseGenerationBatch(
                    id=g7_batch_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    document_id=document_id,
                    document_version_id=document_version_id,
                    analysis_id=analysis_id,
                    source_test_point_batch_id=batch_id,
                    ai_task_id=g7_task_id,
                    batch_no=2,
                    status="queued",
                    prompt_version_id=g7_prompt_version_id,
                    model_config_id=model_id,
                    requested_by=user_id,
                )
            )
            await session.flush()
            session.add(
                _TestPointSnapshot(
                    id=g7_snapshot_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    analysis_id=analysis_id,
                    module_id=analysis_module_id,
                    test_case_generation_batch_id=g7_batch_id,
                    source_test_point_batch_id=batch_id,
                    source_test_point_id=point_id,
                    source_test_point_version_id=version_id,
                    point_key=frozen_point_key,
                    content_snapshot=point_content,
                    content_sha256=frozen_source_sha,
                )
            )
            await session.flush()
            session.add(
                _TestCaseGenerationItem(
                    id=g7_item_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    test_case_generation_batch_id=g7_batch_id,
                    test_point_snapshot_id=g7_snapshot_id,
                    status="queued",
                    generated_count=0,
                    validation_summary={},
                )
            )
            session.add_all(
                [
                    OutboxEvent(
                        organization_id=organization_id,
                        task_id=g7_task_id,
                        event_type="task.queued",
                        payload={"task_id": str(g7_task_id)},
                        status="pending",
                    ),
                    AITaskEvent(
                        task_id=g7_task_id,
                        sequence_no=1,
                        event_type="task.queued",
                        payload={"business_type": "test_case_generation"},
                    ),
                ]
            )
            await session.commit()

        g7_writer = _TestCaseTaskResultWriterRouter()
        async with factory() as session:
            with pytest.raises(RuntimeError, match="duplicate Snapshot"):
                async with session.begin():
                    task_row = await session.get(AITask, g7_task_id)
                    assert task_row is not None
                    malformed_result = {
                        "business_type": "test_case_generation",
                        "batch_id": str(g7_batch_id),
                        "context_sha256": "d" * 64,
                        "prompt_version_id": str(g7_prompt_version_id),
                        "model_config_id": str(model_id),
                        "snapshot_results": [
                            {
                                "snapshot_id": str(g7_snapshot_id),
                                "raw_output": {"n": 1},
                                "raw_content": "{}",
                            },
                            {
                                "snapshot_id": str(g7_snapshot_id),
                                "raw_output": {"n": 2},
                                "raw_content": "{}",
                            },
                        ],
                    }
                    await g7_writer.apply(
                        session, task_row, outcome="succeeded", result=malformed_result
                    )
        async with factory() as session:
            persisted_item = await session.get(_TestCaseGenerationItem, g7_item_id)
            assert persisted_item is not None
            assert persisted_item.validation_summary == {}
            assert persisted_item.status == "queued"

        g7_dispatcher = OutboxDispatcher(
            factory,
            PostgresNotifyPublisher(factory),
            result_writer=g7_writer,
            organization_id=organization_id,
        )
        # The G7 task shares this integration test's persistent PostgreSQL
        # database. Restrict dispatch to this tenant and drain a bounded number
        # of batches based on eligible events ordered before this task's Outbox row.
        async with factory() as session:
            g7_outbox_before_dispatch = await session.scalar(
                select(OutboxEvent).where(OutboxEvent.task_id == g7_task_id)
            )
            assert g7_outbox_before_dispatch is not None
            g7_now = datetime.now(UTC)
            g7_eligible_filter = (OutboxEvent.attempt_count < g7_dispatcher.max_attempts) & (
                ((OutboxEvent.status == "pending") & (OutboxEvent.next_attempt_at <= g7_now))
                | (
                    (OutboxEvent.status == "dispatching")
                    & (OutboxEvent.lease_until.is_not(None))
                    & (OutboxEvent.lease_until <= g7_now)
                )
            )
            g7_earlier_count = await session.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(
                    OutboxEvent.organization_id == organization_id,
                    g7_eligible_filter,
                    (
                        (OutboxEvent.next_attempt_at < g7_outbox_before_dispatch.next_attempt_at)
                        | (
                            (
                                OutboxEvent.next_attempt_at
                                == g7_outbox_before_dispatch.next_attempt_at
                            )
                            & (OutboxEvent.created_at < g7_outbox_before_dispatch.created_at)
                        )
                    ),
                )
            )
        g7_batch_size = 100
        g7_max_dispatch_rounds = max(
            1,
            ((int(g7_earlier_count or 0) + 1 + g7_batch_size - 1) // g7_batch_size) + 2,
        )
        for _ in range(g7_max_dispatch_rounds):
            await g7_dispatcher.dispatch_once(batch_size=g7_batch_size)
            async with factory() as session:
                g7_outbox_after_dispatch = await session.scalar(
                    select(OutboxEvent).where(OutboxEvent.task_id == g7_task_id)
                )
            assert g7_outbox_after_dispatch is not None
            if g7_outbox_after_dispatch.status == "dispatched":
                break
        g7_outbox_status = getattr(g7_outbox_after_dispatch, "status", None)
        g7_outbox_attempt_count = getattr(g7_outbox_after_dispatch, "attempt_count", None)
        g7_outbox_last_error = getattr(g7_outbox_after_dispatch, "last_error", None)
        assert (
            g7_outbox_after_dispatch is not None and g7_outbox_after_dispatch.status == "dispatched"
        ), (
            f"G7 outbox dispatch failed: "
            f"status={g7_outbox_status}, "
            f"attempt_count={g7_outbox_attempt_count}, "
            f"last_error={g7_outbox_last_error}, "
            f"earlier_eligible_events={g7_earlier_count}"
        )
        g7_worker = AITaskWorker(
            factory,
            worker_id=f"g7-runtime-{suffix[:12]}",
            lease_seconds=90,
            result_writer=g7_writer,
        )
        g7_claim = await g7_worker.claim_one(task_id=g7_task_id, task_type="test_case_generation")
        assert g7_claim is not None
        g7_runtime = AITaskRuntime(
            g7_worker,
            _TestCaseTaskExecutor(factory, secret_store),
            factory,
            poll_interval_seconds=0.05,
            heartbeat_interval_seconds=30,
            task_type="test_case_generation",
        )
        await g7_runtime._process(*g7_claim)

        async with factory() as session:
            g7_task = await session.get(AITask, g7_task_id)
            g7_batch = await session.get(_TestCaseGenerationBatch, g7_batch_id)
            g7_item = await session.get(_TestCaseGenerationItem, g7_item_id)
            g7_outbox = await session.scalar(
                select(OutboxEvent).where(OutboxEvent.task_id == g7_task_id)
            )
            g7_attempts = list(
                (
                    await session.scalars(
                        select(AITaskAttempt).where(AITaskAttempt.task_id == g7_task_id)
                    )
                ).all()
            )
            g7_events = list(
                (
                    await session.scalars(
                        select(AITaskEvent)
                        .where(AITaskEvent.task_id == g7_task_id)
                        .order_by(AITaskEvent.sequence_no)
                    )
                ).all()
            )
            assert g7_task is not None and g7_task.status == "succeeded", (
                f"G7 task failed: status={g7_task.status if g7_task else None}, "
                f"error_code={g7_task.error_code if g7_task else None}, "
                f"error_message={g7_task.error_message if g7_task else None}, "
                f"item_status={g7_item.status if g7_item else None}, "
                f"item_error={g7_item.error_code if g7_item else None}:"
                f"{g7_item.error_message if g7_item else None}, "
                f"validation_summary={g7_item.validation_summary if g7_item else None}"
            )
            assert g7_batch is not None and g7_batch.status == "succeeded"
            assert g7_item is not None and g7_item.status == "succeeded"
            assert g7_item.generated_count == 1
            assert g7_item.validation_summary["stage"] == "validated"
            assert g7_item.validation_summary["raw_output"] == provider_case_output
            assert g7_item.validation_summary["raw_content"] == json.dumps(
                provider_case_output, ensure_ascii=False
            )
            assert g7_item.validation_summary["validation"]["passed"] is True
            assert g7_item.validation_summary["validated_cases"][0]["case_key"] == "TC-0001"
            assert g7_item.test_point_snapshot_id == g7_snapshot_id
            assert g7_item.validation_summary["context_sha256"] == frozen_context_sha256
            assert g7_item.validation_summary["prompt_version_id"] == str(g7_prompt_version_id)
            assert g7_item.validation_summary["model_config_id"] == str(model_id)
            assert g7_batch.result_summary["succeeded_item_count"] == 1
            assert g7_batch.result_summary["failed_item_count"] == 0
            assert g7_outbox is not None and g7_outbox.status == "dispatched"
            assert len(g7_attempts) == 1 and g7_attempts[0].status == "succeeded"
            assert [event.event_type for event in g7_events] == [
                "task.queued",
                "task.started",
                "task.succeeded",
            ]
            g7_case = await session.scalar(
                select(_TestCase).where(_TestCase.test_case_generation_batch_id == g7_batch_id)
            )
            assert g7_case is not None
            assert g7_case.case_key == "TC-0001"
            assert g7_case.generation_item_id == g7_item_id
            assert g7_case.test_point_snapshot_id == g7_snapshot_id
            assert g7_case.current_version_no == 1
            assert (
                g7_case.current_content
                == g7_item.validation_summary["validated_cases"][0]["content"]
            )
            g7_version = await session.scalar(
                select(_TestCaseVersion).where(_TestCaseVersion.id == g7_case.current_version_id)
            )
            assert g7_version is not None
            assert g7_version.test_case_id == g7_case.id
            assert g7_version.version_no == 1
            assert g7_version.content == g7_case.current_content
            assert (
                g7_version.content_sha256
                == hashlib.sha256(
                    json.dumps(
                        g7_version.content,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode("utf-8")
                ).hexdigest()
            )
            assert g7_version.change_source == "generated"

        # G7-10C: kill a real G7 Worker process while its Provider request is in flight,
        # then let an independent G7 Worker recover the expired lease and finish the same task.
        if os.getenv("G7_WORKER_DOCKER_E2E") == "1":
            image = os.environ.get("AI_WORKER_DOCKER_TEST_IMAGE")
            if not image:
                pytest.fail("AI_WORKER_DOCKER_TEST_IMAGE must name the prebuilt backend image")
            crash_batch_id, crash_task_id = uuid4(), uuid4()
            crash_snapshot_id, crash_item_id = uuid4(), uuid4()
            crash_execution_snapshot = {
                **g7_execution_snapshot,
                "batch_id": str(crash_batch_id),
                "source_snapshots": [
                    {
                        **g7_execution_snapshot["source_snapshots"][0],
                        "snapshot_id": str(crash_snapshot_id),
                    }
                ],
            }
            async with factory() as session:
                session.add(
                    AITask(
                        id=crash_task_id,
                        organization_id=organization_id,
                        project_id=project_id,
                        task_type="test_case_generation",
                        status="queued",
                        idempotency_key=f"g7-crash-retry-{suffix}",
                        business_type="test_case_generation",
                        business_id=crash_batch_id,
                        model_config_id=model_id,
                        prompt_version_id=g7_prompt_version_id,
                        execution_snapshot=crash_execution_snapshot,
                        created_by=user_id,
                        progress_total=1,
                    )
                )
                await session.flush()
                session.add(
                    _TestCaseGenerationBatch(
                        id=crash_batch_id,
                        organization_id=organization_id,
                        project_id=project_id,
                        document_id=document_id,
                        document_version_id=document_version_id,
                        analysis_id=analysis_id,
                        source_test_point_batch_id=batch_id,
                        ai_task_id=crash_task_id,
                        batch_no=7,
                        status="queued",
                        prompt_version_id=g7_prompt_version_id,
                        model_config_id=model_id,
                        requested_by=user_id,
                    )
                )
                await session.flush()
                session.add(
                    _TestPointSnapshot(
                        id=crash_snapshot_id,
                        organization_id=organization_id,
                        project_id=project_id,
                        analysis_id=analysis_id,
                        module_id=analysis_module_id,
                        test_case_generation_batch_id=crash_batch_id,
                        source_test_point_batch_id=batch_id,
                        source_test_point_id=point_id,
                        source_test_point_version_id=version_id,
                        point_key=frozen_point_key,
                        content_snapshot=point_content,
                        content_sha256=frozen_source_sha,
                    )
                )
                await session.flush()
                session.add(
                    _TestCaseGenerationItem(
                        id=crash_item_id,
                        organization_id=organization_id,
                        project_id=project_id,
                        test_case_generation_batch_id=crash_batch_id,
                        test_point_snapshot_id=crash_snapshot_id,
                        status="queued",
                        generated_count=0,
                        validation_summary={},
                    )
                )
                session.add_all(
                    [
                        OutboxEvent(
                            organization_id=organization_id,
                            task_id=crash_task_id,
                            event_type="task.queued",
                            payload={"task_id": str(crash_task_id)},
                            status="pending",
                        ),
                        AITaskEvent(
                            task_id=crash_task_id,
                            sequence_no=1,
                            event_type="task.queued",
                            payload={"business_type": "test_case_generation"},
                        ),
                    ]
                )
                await session.commit()

            worker_id = f"g7-crash-{suffix[:12]}"
            crashed_container = f"gametest-g7-crash-{suffix[:12]}"
            recovered_container = f"gametest-g7-retry-{suffix[:12]}"
            database_url = settings.database_url.get_secret_value()
            auth_secret = settings.auth_jwt_secret.get_secret_value()
            encoded_key = settings.ai_secret_encryption_key.get_secret_value()
            containers = (crashed_container, recovered_container)

            def run_worker_container(
                container_name: str, *, poll_interval: str, task_id: UUID
            ) -> None:
                command = [
                    "docker",
                    "run",
                    "-d",
                    "--name",
                    container_name,
                    "--network",
                    "host",
                    "--env",
                    "APP_ENV=test",
                    "--env",
                    f"DATABASE_URL={database_url}",
                    "--env",
                    f"AUTH_JWT_SECRET={auth_secret}",
                    "--env",
                    f"AI_SECRET_ENCRYPTION_KEY={encoded_key}",
                    "--env",
                    "AI_SECRET_ENCRYPTION_KEY_VERSION=v1",
                    "--env",
                    f"AI_WORKER_ID={worker_id}",
                    "--env",
                    "AI_WORKER_TASK_TYPE=test_case_generation",
                    "--env",
                    f"AI_WORKER_TASK_ID={task_id}",
                    "--env",
                    "AI_WORKER_LEASE_SECONDS=30",
                    "--env",
                    "AI_WORKER_MAX_ATTEMPTS=5",
                    "--env",
                    "AI_WORKER_HEARTBEAT_INTERVAL_SECONDS=5",
                    "--env",
                    f"AI_WORKER_POLL_INTERVAL_SECONDS={poll_interval}",
                    "--env",
                    "AI_OUTBOX_POLL_INTERVAL_SECONDS=0.1",
                    "--env",
                    "AI_WORKER_PROCESS_HEARTBEAT_INTERVAL_SECONDS=2",
                    image,
                    "python",
                    "-m",
                    "app.ai_platform.worker_process",
                ]
                result = subprocess.run(
                    command, capture_output=True, text=True, timeout=30, check=False
                )
                if result.returncode != 0:
                    raise RuntimeError(
                        f"Could not start G7 Worker container: {result.stdout} {result.stderr}"
                    )

            try:
                g7_crash_gate_enabled.set()
                run_worker_container(crashed_container, poll_interval="60", task_id=crash_task_id)
                provider_reached = await asyncio.to_thread(g7_crash_provider_entered.wait, 30)
                if not provider_reached:
                    logs = subprocess.run(
                        ["docker", "logs", crashed_container],
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=False,
                    )
                    pytest.fail(
                        "G7 Worker did not reach the blocked Provider request: "
                        f"{logs.stdout} {logs.stderr}"
                    )

                async with factory() as session:
                    running_task = await session.get(AITask, crash_task_id)
                    running_batch = await session.get(_TestCaseGenerationBatch, crash_batch_id)
                    running_item = await session.get(_TestCaseGenerationItem, crash_item_id)
                    running_attempts = list(
                        (
                            await session.scalars(
                                select(AITaskAttempt).where(AITaskAttempt.task_id == crash_task_id)
                            )
                        ).all()
                    )
                    assert running_task is not None and running_task.status == "running"
                    assert running_batch is not None and running_batch.status == "running"
                    assert running_item is not None and running_item.status == "running"
                    assert len(running_attempts) == 1
                    assert running_attempts[0].attempt_no == 1
                    assert running_attempts[0].status == "running"
                    first_attempt_id = running_attempts[0].id

                killed = subprocess.run(
                    ["docker", "kill", "--signal=KILL", crashed_container],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                assert killed.returncode == 0, f"Could not kill G7 Worker: {killed.stderr}"
                waited = subprocess.run(
                    ["docker", "wait", crashed_container],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                assert waited.returncode == 0 and waited.stdout.strip() == "137"
                g7_crash_provider_release.set()

                # Wait for the real lease timestamp to expire; do not mutate it in the test.
                lease_expired = False
                lease_deadline = asyncio.get_running_loop().time() + 45
                while asyncio.get_running_loop().time() < lease_deadline:
                    async with factory() as session:
                        lease_expired = bool(
                            await session.scalar(
                                select(AITaskAttempt.lease_until <= func.now()).where(
                                    AITaskAttempt.id == first_attempt_id
                                )
                            )
                        )
                    if lease_expired:
                        break
                    await asyncio.sleep(0.2)
                assert lease_expired, "Killed G7 Worker Attempt lease did not expire naturally"

                run_worker_container(
                    recovered_container, poll_interval="0.1", task_id=crash_task_id
                )
                recovered = False
                recovery_deadline = asyncio.get_running_loop().time() + 100
                while asyncio.get_running_loop().time() < recovery_deadline:
                    async with factory() as session:
                        task_state = await session.get(AITask, crash_task_id)
                        attempts_state = list(
                            (
                                await session.scalars(
                                    select(AITaskAttempt)
                                    .where(AITaskAttempt.task_id == crash_task_id)
                                    .order_by(AITaskAttempt.attempt_no)
                                )
                            ).all()
                        )
                        item_state = await session.get(_TestCaseGenerationItem, crash_item_id)
                        batch_state = await session.get(_TestCaseGenerationBatch, crash_batch_id)
                        outbox_states = list(
                            (
                                await session.scalars(
                                    select(OutboxEvent).where(OutboxEvent.task_id == crash_task_id)
                                )
                            ).all()
                        )
                        recovered = (
                            task_state is not None
                            and task_state.status == "succeeded"
                            and len(attempts_state) == 2
                            and attempts_state[0].status == "failed"
                            and attempts_state[0].error_code == "WORKER_LEASE_EXPIRED"
                            and attempts_state[1].attempt_no == 2
                            and attempts_state[1].status == "succeeded"
                            and item_state is not None
                            and item_state.status == "succeeded"
                            and batch_state is not None
                            and batch_state.status == "succeeded"
                            and len(outbox_states) == 2
                            and all(row.status == "dispatched" for row in outbox_states)
                        )
                    if recovered:
                        break
                    await asyncio.sleep(0.25)
                if not recovered:
                    logs = subprocess.run(
                        ["docker", "logs", recovered_container],
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=False,
                    )
                    pytest.fail(
                        "G7 Worker did not finish the recovered Attempt: "
                        f"{logs.stdout} {logs.stderr}"
                    )

                async with factory() as session:
                    final_task = await session.get(AITask, crash_task_id)
                    final_item = await session.get(_TestCaseGenerationItem, crash_item_id)
                    final_batch = await session.get(_TestCaseGenerationBatch, crash_batch_id)
                    final_attempts = list(
                        (
                            await session.scalars(
                                select(AITaskAttempt)
                                .where(AITaskAttempt.task_id == crash_task_id)
                                .order_by(AITaskAttempt.attempt_no)
                            )
                        ).all()
                    )
                    final_events = list(
                        (
                            await session.scalars(
                                select(AITaskEvent)
                                .where(AITaskEvent.task_id == crash_task_id)
                                .order_by(AITaskEvent.sequence_no)
                            )
                        ).all()
                    )
                    task_outboxes = list(
                        (
                            await session.scalars(
                                select(OutboxEvent)
                                .where(OutboxEvent.task_id == crash_task_id)
                                .order_by(OutboxEvent.created_at, OutboxEvent.event_type)
                            )
                        ).all()
                    )
                    cases = list(
                        (
                            await session.scalars(
                                select(_TestCase).where(
                                    _TestCase.test_case_generation_batch_id == crash_batch_id
                                )
                            )
                        ).all()
                    )
                    versions = list(
                        (
                            await session.scalars(
                                select(_TestCaseVersion)
                                .join(_TestCase, _TestCase.id == _TestCaseVersion.test_case_id)
                                .where(_TestCase.test_case_generation_batch_id == crash_batch_id)
                            )
                        ).all()
                    )
                    assert final_task is not None and final_task.status == "succeeded"
                    assert final_item is not None and final_item.generated_count == 1
                    assert final_batch is not None
                    assert final_batch.result_summary["succeeded_item_count"] == 1
                    assert final_batch.result_summary["failed_item_count"] == 0
                    assert [attempt.attempt_no for attempt in final_attempts] == [1, 2]
                    assert [attempt.status for attempt in final_attempts] == ["failed", "succeeded"]
                    assert [event.event_type for event in final_events] == [
                        "task.queued",
                        "task.started",
                        "task.lease_expired",
                        "task.started",
                        "task.succeeded",
                    ]
                    assert len(task_outboxes) == 2
                    assert {event.event_type for event in task_outboxes} == {
                        "task.queued",
                        "task.retry.1",
                    }
                    assert all(event.status == "dispatched" for event in task_outboxes)
                    assert len(cases) == 1 and cases[0].case_key == "TC-0001"
                    assert len(versions) == 1 and versions[0].version_no == 1
                    assert cases[0].current_version_id == versions[0].id
                    assert cases[0].current_content == versions[0].content
                    g7_request_count = sum(
                        "Generate test cases from frozen TestPoint snapshots"
                        in json.dumps(request["body"], ensure_ascii=False)
                        for request in provider_requests
                    )
                    assert g7_request_count == 3

                stopped = subprocess.run(
                    ["docker", "stop", "--time=10", recovered_container],
                    capture_output=True,
                    text=True,
                    timeout=20,
                    check=False,
                )
                assert stopped.returncode == 0, (
                    f"Could not stop recovered G7 Worker: {stopped.stderr}"
                )
                stopped_wait = subprocess.run(
                    ["docker", "wait", recovered_container],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                assert stopped_wait.returncode == 0 and stopped_wait.stdout.strip() == "0"
            finally:
                g7_crash_provider_release.set()
                for container_name in containers:
                    subprocess.run(
                        ["docker", "rm", "-f", container_name],
                        capture_output=True,
                        text=True,
                        timeout=15,
                        check=False,
                    )

        # G7-10A real PostgreSQL + G7 Worker credential-revocation acceptance.
        revoked_batch_id, revoked_task_id = uuid4(), uuid4()
        revoked_snapshot_id, revoked_item_id = uuid4(), uuid4()
        revoked_execution_snapshot = {
            **g7_execution_snapshot,
            "batch_id": str(revoked_batch_id),
            "source_snapshots": [
                {
                    **g7_execution_snapshot["source_snapshots"][0],
                    "snapshot_id": str(revoked_snapshot_id),
                }
            ],
        }
        async with factory() as session:
            # Rollback fault-injection fixtures below reserve batch numbers 3-5.
            revoked_batch_no = 6
            session.add(
                AITask(
                    id=revoked_task_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    task_type="test_case_generation",
                    status="queued",
                    idempotency_key=f"g7-revoked-{suffix}",
                    business_type="test_case_generation",
                    business_id=revoked_batch_id,
                    model_config_id=model_id,
                    prompt_version_id=g7_prompt_version_id,
                    execution_snapshot=revoked_execution_snapshot,
                    created_by=user_id,
                    progress_total=1,
                )
            )
            await session.flush()
            session.add(
                _TestCaseGenerationBatch(
                    id=revoked_batch_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    document_id=document_id,
                    document_version_id=document_version_id,
                    analysis_id=analysis_id,
                    source_test_point_batch_id=batch_id,
                    ai_task_id=revoked_task_id,
                    batch_no=revoked_batch_no,
                    status="queued",
                    prompt_version_id=g7_prompt_version_id,
                    model_config_id=model_id,
                    requested_by=user_id,
                )
            )
            await session.flush()
            session.add(
                _TestPointSnapshot(
                    id=revoked_snapshot_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    analysis_id=analysis_id,
                    module_id=analysis_module_id,
                    test_case_generation_batch_id=revoked_batch_id,
                    source_test_point_batch_id=batch_id,
                    source_test_point_id=point_id,
                    source_test_point_version_id=version_id,
                    point_key=frozen_point_key,
                    content_snapshot=point_content,
                    content_sha256=frozen_source_sha,
                )
            )
            await session.flush()
            session.add(
                _TestCaseGenerationItem(
                    id=revoked_item_id,
                    organization_id=organization_id,
                    project_id=project_id,
                    test_case_generation_batch_id=revoked_batch_id,
                    test_point_snapshot_id=revoked_snapshot_id,
                    status="queued",
                    generated_count=0,
                    validation_summary={},
                )
            )
            session.add_all(
                [
                    OutboxEvent(
                        organization_id=organization_id,
                        task_id=revoked_task_id,
                        event_type="task.queued",
                        payload={"task_id": str(revoked_task_id)},
                        status="pending",
                    ),
                    AITaskEvent(
                        task_id=revoked_task_id,
                        sequence_no=1,
                        event_type="task.queued",
                        payload={"business_type": "test_case_generation"},
                    ),
                ]
            )
            await session.commit()

        async with factory() as session:
            revoked_provider = await AIConfigurationService(
                session, secret_store
            ).revoke_provider_credentials(
                organization_id=organization_id,
                provider_config_id=provider_id,
                actor_user_id=user_id,
                reason="G7-10A integration acceptance",
            )
            assert revoked_provider.credential_revoked_at is not None

        class CountingSecretStore:
            def __init__(self, delegate: AESGCMSecretStore) -> None:
                self.delegate = delegate
                self.decrypt_calls = 0

            def decrypt(self, envelope: str, *, associated_data: bytes) -> str:
                self.decrypt_calls += 1
                return self.delegate.decrypt(envelope, associated_data=associated_data)

        counting_secret_store = CountingSecretStore(secret_store)
        provider_request_count_before_revoked_attempt = len(provider_requests)
        revoked_dispatcher = OutboxDispatcher(
            factory,
            PostgresNotifyPublisher(factory),
            result_writer=g7_writer,
            organization_id=organization_id,
        )
        # This credential-revocation scenario has its own Outbox event. Keep
        # dispatch tenant-scoped and account for eligible events ordered ahead
        # of the target event in the persistent integration-test database.
        async with factory() as session:
            revoked_outbox_before_dispatch = await session.scalar(
                select(OutboxEvent).where(OutboxEvent.task_id == revoked_task_id)
            )
            assert revoked_outbox_before_dispatch is not None
            revoked_now = datetime.now(UTC)
            revoked_eligible_filter = (
                OutboxEvent.attempt_count < revoked_dispatcher.max_attempts
            ) & (
                ((OutboxEvent.status == "pending") & (OutboxEvent.next_attempt_at <= revoked_now))
                | (
                    (OutboxEvent.status == "dispatching")
                    & (OutboxEvent.lease_until.is_not(None))
                    & (OutboxEvent.lease_until <= revoked_now)
                )
            )
            revoked_earlier_count = await session.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(
                    OutboxEvent.organization_id == organization_id,
                    revoked_eligible_filter,
                    (
                        (
                            OutboxEvent.next_attempt_at
                            < revoked_outbox_before_dispatch.next_attempt_at
                        )
                        | (
                            (
                                OutboxEvent.next_attempt_at
                                == revoked_outbox_before_dispatch.next_attempt_at
                            )
                            & (OutboxEvent.created_at < revoked_outbox_before_dispatch.created_at)
                        )
                    ),
                )
            )
        revoked_batch_size = 100
        revoked_max_dispatch_rounds = max(
            1,
            ((int(revoked_earlier_count or 0) + 1 + revoked_batch_size - 1) // revoked_batch_size)
            + 2,
        )
        revoked_outbox_after_dispatch = None
        for _ in range(revoked_max_dispatch_rounds):
            await revoked_dispatcher.dispatch_once(batch_size=revoked_batch_size)
            async with factory() as session:
                revoked_outbox_after_dispatch = await session.scalar(
                    select(OutboxEvent).where(OutboxEvent.task_id == revoked_task_id)
                )
            assert revoked_outbox_after_dispatch is not None
            if revoked_outbox_after_dispatch.status == "dispatched":
                break
        revoked_outbox_status = getattr(revoked_outbox_after_dispatch, "status", None)
        revoked_outbox_attempt_count = getattr(revoked_outbox_after_dispatch, "attempt_count", None)
        revoked_outbox_last_error = getattr(revoked_outbox_after_dispatch, "last_error", None)
        assert (
            revoked_outbox_after_dispatch is not None
            and revoked_outbox_after_dispatch.status == "dispatched"
        ), (
            f"G7 revoked-credentials outbox dispatch failed: "
            f"status={revoked_outbox_status}, "
            f"attempt_count={revoked_outbox_attempt_count}, "
            f"last_error={revoked_outbox_last_error}, "
            f"earlier_eligible_events={revoked_earlier_count}"
        )
        revoked_worker = AITaskWorker(
            factory,
            worker_id=f"g7-revoked-{suffix[:12]}",
            lease_seconds=90,
            result_writer=g7_writer,
        )
        revoked_claim = await revoked_worker.claim_one(
            task_id=revoked_task_id, task_type="test_case_generation"
        )
        assert revoked_claim is not None
        revoked_runtime = AITaskRuntime(
            revoked_worker,
            _TestCaseTaskExecutor(factory, counting_secret_store),
            factory,
            poll_interval_seconds=0.05,
            heartbeat_interval_seconds=30,
            task_type="test_case_generation",
        )
        await revoked_runtime._process(*revoked_claim)

        assert counting_secret_store.decrypt_calls == 0
        assert len(provider_requests) == provider_request_count_before_revoked_attempt
        async with factory() as session:
            revoked_task = await session.get(AITask, revoked_task_id)
            revoked_batch = await session.get(_TestCaseGenerationBatch, revoked_batch_id)
            revoked_item = await session.get(_TestCaseGenerationItem, revoked_item_id)
            revoked_outbox = await session.scalar(
                select(OutboxEvent).where(OutboxEvent.task_id == revoked_task_id)
            )
            revoked_attempts = list(
                (
                    await session.scalars(
                        select(AITaskAttempt).where(AITaskAttempt.task_id == revoked_task_id)
                    )
                ).all()
            )
            revoked_events = list(
                (
                    await session.scalars(
                        select(AITaskEvent)
                        .where(AITaskEvent.task_id == revoked_task_id)
                        .order_by(AITaskEvent.sequence_no)
                    )
                ).all()
            )
            assert revoked_task is not None and revoked_task.status == "succeeded"
            assert revoked_batch is not None and revoked_batch.status == "failed"
            assert revoked_batch.result_summary["failed_item_count"] == 1
            assert revoked_item is not None and revoked_item.status == "failed"
            assert revoked_item.error_code == "PROVIDER_CREDENTIALS_REVOKED"
            assert revoked_item.validation_summary["raw_output"] == {
                "_item_execution_error": "PROVIDER_CREDENTIALS_REVOKED"
            }
            assert revoked_item.validation_summary["validation"]["errors"][0]["code"] == (
                "PROVIDER_CREDENTIALS_REVOKED"
            )
            assert "g6-s7-4-provider-key" not in revoked_item.error_message
            assert "g6-s7-4-provider-key" not in str(revoked_item.validation_summary)
            assert revoked_outbox is not None and revoked_outbox.status == "dispatched"
            assert len(revoked_attempts) == 1 and revoked_attempts[0].status == "succeeded"
            assert [event.event_type for event in revoked_events] == [
                "task.queued",
                "task.started",
                "task.succeeded",
            ]

        # G7-09 real PostgreSQL asset queries and competing immutable-version PATCHes.
        async with factory() as session:
            assets = _TestCaseAssetService(session)
            assert g7_batch_id in {
                row.id for row in await assets.list_batches(organization_id, project_id)
            }
            assert (
                await assets.get_batch(organization_id, project_id, g7_batch_id)
            ).id == g7_batch_id
            assert [
                row.id for row in await assets.list_items(organization_id, project_id, g7_batch_id)
            ] == [g7_item_id]
            assert (
                await assets.get_item(organization_id, project_id, g7_batch_id, g7_item_id)
            ).test_point_snapshot_id == g7_snapshot_id
            assert [
                row.id for row in await assets.list_cases(organization_id, project_id, g7_batch_id)
            ] == [g7_case.id]
            assert (await assets.get_case(organization_id, project_id, g7_case.id)).id == g7_case.id
            assert [
                row.version_no
                for row in await assets.list_versions(organization_id, project_id, g7_case.id)
            ] == [1]

        async def patch_generated_case() -> _TestCase:
            async with factory() as session:
                return await _TestCaseAssetService(session).update_case(
                    organization_id=organization_id,
                    project_id=project_id,
                    case_id=g7_case.id,
                    actor_user_id=user_id,
                    expected_version_no=1,
                    content=provider_case_output["candidates"][0],
                    change_summary="G7-09 concurrent edit acceptance",
                )

        patch_results = await asyncio.gather(
            patch_generated_case(), patch_generated_case(), return_exceptions=True
        )
        patch_successes = [result for result in patch_results if isinstance(result, _TestCase)]
        patch_conflicts = [result for result in patch_results if isinstance(result, HTTPException)]
        assert len(patch_successes) == 1
        assert len(patch_conflicts) == 1
        assert patch_conflicts[0].status_code == 409
        assert patch_conflicts[0].detail["code"] == "RESOURCE_VERSION_CONFLICT"

        async with factory() as session:
            edited_case = await session.get(_TestCase, g7_case.id)
            assert edited_case is not None
            assert edited_case.current_version_no == 2
            assert edited_case.module_id == analysis_module_id
            assert edited_case.current_version_id != g7_version.id
            assert edited_case.current_content == provider_case_output["candidates"][0]
            history = list(
                (
                    await session.scalars(
                        select(_TestCaseVersion)
                        .where(_TestCaseVersion.test_case_id == g7_case.id)
                        .order_by(_TestCaseVersion.version_no.desc())
                    )
                ).all()
            )
            assert [version.version_no for version in history] == [2, 1]
            assert history[1].id == g7_version.id
            assert history[1].content == g7_version.content
            assert history[0].change_source == "user_edit"
            assert history[0].created_by == user_id
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(_TestCase)
                    .where(_TestCase.test_case_generation_batch_id == g7_batch_id)
                )
                == 1
            )
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(_TestCaseVersion)
                    .join(_TestCase, _TestCase.id == _TestCaseVersion.test_case_id)
                    .where(_TestCase.test_case_generation_batch_id == g7_batch_id)
                )
                == 2
            )
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as g7_client:
                # G7-09 HTTP contract: all read routes, pagination, RBAC and scoped 404s.
                g7_batch_url = f"/api/v1/projects/{project_id}/test-case-generation-batches"
                g7_batch_detail_url = f"{g7_batch_url}/{g7_batch_id}"
                g7_items_url = f"{g7_batch_detail_url}/items"
                g7_item_detail_url = f"{g7_items_url}/{g7_item_id}"
                g7_cases_url = f"{g7_batch_detail_url}/test-cases"
                g7_case_url = f"/api/v1/projects/{project_id}/test-cases/{g7_case.id}"
                g7_versions_url = f"{g7_case_url}/versions"

                async def login_headers(email: str) -> dict[str, str]:
                    response = await g7_client.post(
                        "/api/v1/auth/login",
                        json={"email": email, "password": "Correct-Horse-Battery-12!"},
                    )
                    assert response.status_code == 200
                    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}

                assert (await g7_client.get(g7_batch_url, headers=headers)).status_code == 200
                batch_response = await g7_client.get(g7_batch_detail_url, headers=headers)
                assert batch_response.status_code == 200
                assert batch_response.json()["data"]["id"] == str(g7_batch_id)
                assert (await g7_client.get(g7_items_url, headers=headers)).status_code == 200
                item_response = await g7_client.get(g7_item_detail_url, headers=headers)
                assert item_response.status_code == 200
                assert item_response.json()["data"]["source_snapshot"]["id"] == str(g7_snapshot_id)
                assert item_response.json()["data"]["source_snapshot"]["module_id"] == str(
                    analysis_module_id
                )
                assert (await g7_client.get(g7_cases_url, headers=headers)).status_code == 200
                case_response = await g7_client.get(g7_case_url, headers=headers)
                assert case_response.status_code == 200
                assert case_response.json()["data"]["current_version_no"] == 2
                assert case_response.json()["data"]["module_id"] == str(analysis_module_id)
                assert case_response.json()["data"]["module_key"] == "REFUND"
                version_response = await g7_client.get(g7_versions_url, headers=headers)
                assert version_response.status_code == 200
                assert [row["version_no"] for row in version_response.json()["data"]] == [2, 1]
                assert all(
                    row["module_id"] == str(analysis_module_id)
                    for row in version_response.json()["data"]
                )

                # HTTP pagination is bounded and stable; page two returns the older V1.
                page_one = await g7_client.get(
                    f"{g7_versions_url}?page=1&page_size=1", headers=headers
                )
                page_two = await g7_client.get(
                    f"{g7_versions_url}?page=2&page_size=1", headers=headers
                )
                assert page_one.status_code == page_two.status_code == 200
                assert page_one.json()["data"][0]["version_no"] == 2
                assert page_two.json()["data"][0]["version_no"] == 1
                empty_item_page = await g7_client.get(
                    f"{g7_items_url}?page=2&page_size=1", headers=headers
                )
                assert empty_item_page.status_code == 200
                assert empty_item_page.json()["data"] == []
                assert (
                    await g7_client.get(f"{g7_cases_url}?page=0", headers=headers)
                ).status_code == 422
                assert (
                    await g7_client.get(f"{g7_batch_url}?page_size=101", headers=headers)
                ).status_code == 422

                read_only_headers = await login_headers(f"g7-read-{suffix}@example.com")
                update_only_headers = await login_headers(f"g7-update-{suffix}@example.com")
                assert (
                    await g7_client.get(g7_batch_detail_url, headers=read_only_headers)
                ).status_code == 200
                assert (
                    await g7_client.get(g7_item_detail_url, headers=read_only_headers)
                ).status_code == 200
                assert (
                    await g7_client.get(g7_case_url, headers=read_only_headers)
                ).status_code == 200
                denied_patch = await g7_client.patch(
                    g7_case_url,
                    headers=read_only_headers,
                    json={
                        "expected_version_no": 2,
                        "content": provider_case_output["candidates"][0],
                        "change_summary": "Must be denied without update permission",
                    },
                )
                assert denied_patch.status_code == 404
                assert (
                    await g7_client.get(g7_case_url, headers=update_only_headers)
                ).status_code == 404
                allowed_patch = await g7_client.patch(
                    g7_case_url,
                    headers=update_only_headers,
                    json={
                        "expected_version_no": 2,
                        "content": provider_case_output["candidates"][0],
                        "change_summary": "G7-09 update-only RBAC acceptance",
                    },
                )
                assert allowed_patch.status_code == 200
                assert allowed_patch.json()["data"]["current_version_no"] == 3
                assert allowed_patch.json()["data"]["module_id"] == str(analysis_module_id)

                forged_module_patch = await g7_client.patch(
                    g7_case_url,
                    headers=update_only_headers,
                    json={
                        "expected_version_no": 3,
                        "content": provider_case_output["candidates"][0],
                        "module_id": str(other_module_id),
                    },
                )
                assert forged_module_patch.status_code == 422

                # Tenant and same-tenant cross-project IDs are deliberately indistinguishable.
                other_tenant_headers = await login_headers(f"g6-s7-4-other-{suffix}@example.com")
                foreign_project_prefix = f"/api/v1/projects/{other_project_id}"
                same_org_prefix = f"/api/v1/projects/{same_org_other_project_id}"
                for prefix, foreign_headers in (
                    (foreign_project_prefix, other_tenant_headers),
                    (same_org_prefix, headers),
                ):
                    foreign_batch_url = f"{prefix}/test-case-generation-batches/{g7_batch_id}"
                    foreign_item_url = f"{foreign_batch_url}/items/{g7_item_id}"
                    foreign_case_url = f"{prefix}/test-cases/{g7_case.id}"
                    foreign_versions_url = f"{foreign_case_url}/versions"
                    assert (
                        await g7_client.get(foreign_batch_url, headers=foreign_headers)
                    ).status_code == 404
                    assert (
                        await g7_client.get(foreign_item_url, headers=foreign_headers)
                    ).status_code == 404
                    assert (
                        await g7_client.get(foreign_case_url, headers=foreign_headers)
                    ).status_code == 404
                    assert (
                        await g7_client.get(foreign_versions_url, headers=foreign_headers)
                    ).status_code == 404
                    foreign_patch = await g7_client.patch(
                        foreign_case_url,
                        headers=foreign_headers,
                        json={
                            "expected_version_no": 3,
                            "content": provider_case_output["candidates"][0],
                        },
                    )
                    assert foreign_patch.status_code == 404

                async with factory() as http_verify_session:
                    assert (
                        await http_verify_session.scalar(
                            select(func.count())
                            .select_from(_TestCaseVersion)
                            .where(_TestCaseVersion.test_case_id == g7_case.id)
                        )
                        == 3
                    )
                    assert (
                        await http_verify_session.scalar(
                            select(_TestCase.current_version_no).where(_TestCase.id == g7_case.id)
                        )
                        == 3
                    )
                    assert (
                        await http_verify_session.scalar(
                            select(_TestCase.module_id).where(_TestCase.id == g7_case.id)
                        )
                        == analysis_module_id
                    )

        replay_result = {
            "business_type": "test_case_generation",
            "batch_id": str(g7_batch_id),
            "prompt_version_id": str(g7_prompt_version_id),
            "model_config_id": str(model_id),
            "context_sha256": frozen_context_sha256,
            "snapshot_results": [
                {
                    "snapshot_id": str(g7_snapshot_id),
                    "raw_output": provider_case_output,
                    "raw_content": json.dumps(provider_case_output, ensure_ascii=False),
                    "usage": {
                        "prompt_tokens": 100,
                        "completion_tokens": 80,
                        "total_tokens": 180,
                    },
                    "provider_request_id": "g6-s7-4-provider-response",
                    "finish_reason": "stop",
                }
            ],
        }
        async with factory() as session:
            stored_task = await session.get(AITask, g7_task_id)
            stored_item = await session.get(_TestCaseGenerationItem, g7_item_id)
            assert stored_task is not None and stored_item is not None
            original_validation_summary = dict(stored_item.validation_summary)
            # Rebuild the exact executor payload, including the newly persisted
            # bounded-correction diagnostics, so this exercises an identical
            # terminal replay rather than a different result being rejected.
            replay_result["snapshot_results"] = [
                {
                    **replay_result["snapshot_results"][0],
                    "generation_attempts": original_validation_summary.get(
                        "generation_attempts", []
                    ),
                    "generation_attempt_count": original_validation_summary.get(
                        "generation_attempt_count", 1
                    ),
                    "executor_validation": original_validation_summary.get("executor_validation"),
                }
            ]
            await _TestCaseTaskResultWriterRouter().apply(
                session,
                stored_task,
                outcome="succeeded",
                result=replay_result,
            )
            await session.commit()
            assert stored_item.status == "succeeded"
            assert stored_item.validation_summary == original_validation_summary

        # Exercise real PostgreSQL transaction rollback at three distinct
        # persistence boundaries. Each scenario starts from a committed,
        # running G5 task/attempt plus G7 batch/snapshot/item/outbox/event set.
        for failure_index, failure_stage in enumerate(
            ("after_case_flush", "before_version_flush", "after_g5_terminal_flush"),
            start=3,
        ):
            failure_task_id = uuid4()
            failure_batch_id = uuid4()
            failure_snapshot_id = uuid4()
            failure_item_id = uuid4()
            failure_attempt_id = uuid4()
            failure_now = datetime.now(UTC)
            failure_execution_snapshot = {
                "source_test_point_batch_id": str(batch_id),
                "context_snapshot": frozen_context_snapshot,
                "context_sha256": frozen_context_sha256,
                "source_snapshots": [
                    {
                        "snapshot_id": str(failure_snapshot_id),
                        "source_test_point_id": str(point_id),
                        "source_test_point_version_id": str(version_id),
                        "point_key": frozen_point_key,
                        "content_sha256": frozen_source_sha,
                    }
                ],
            }
            async with factory() as session:
                async with session.begin():
                    session.add(
                        AITask(
                            id=failure_task_id,
                            organization_id=organization_id,
                            project_id=project_id,
                            task_type="test_case_generation",
                            status="running",
                            idempotency_key=f"g7-rollback-{suffix}-{failure_index}",
                            business_type="test_case_generation",
                            business_id=failure_batch_id,
                            model_config_id=model_id,
                            prompt_version_id=g7_prompt_version_id,
                            execution_snapshot=failure_execution_snapshot,
                            created_by=user_id,
                            started_at=failure_now,
                            progress_total=1,
                        )
                    )
                    await session.flush()
                    session.add(
                        _TestCaseGenerationBatch(
                            id=failure_batch_id,
                            organization_id=organization_id,
                            project_id=project_id,
                            document_id=document_id,
                            document_version_id=document_version_id,
                            analysis_id=analysis_id,
                            source_test_point_batch_id=batch_id,
                            ai_task_id=failure_task_id,
                            batch_no=failure_index,
                            status="running",
                            prompt_version_id=g7_prompt_version_id,
                            model_config_id=model_id,
                            requested_by=user_id,
                        )
                    )
                    await session.flush()
                    session.add(
                        _TestPointSnapshot(
                            id=failure_snapshot_id,
                            organization_id=organization_id,
                            project_id=project_id,
                            analysis_id=analysis_id,
                            module_id=analysis_module_id,
                            test_case_generation_batch_id=failure_batch_id,
                            source_test_point_batch_id=batch_id,
                            source_test_point_id=point_id,
                            source_test_point_version_id=version_id,
                            point_key=frozen_point_key,
                            content_snapshot=point_content,
                            content_sha256=frozen_source_sha,
                        )
                    )
                    await session.flush()
                    session.add(
                        _TestCaseGenerationItem(
                            id=failure_item_id,
                            organization_id=organization_id,
                            project_id=project_id,
                            test_case_generation_batch_id=failure_batch_id,
                            test_point_snapshot_id=failure_snapshot_id,
                            status="running",
                            generated_count=0,
                            validation_summary={},
                        )
                    )
                    session.add(
                        AITaskAttempt(
                            id=failure_attempt_id,
                            task_id=failure_task_id,
                            attempt_no=1,
                            status="running",
                            worker_id=f"g7-rollback-{failure_index}",
                            started_at=failure_now,
                        )
                    )
                    session.add(
                        OutboxEvent(
                            organization_id=organization_id,
                            task_id=failure_task_id,
                            event_type="task.queued",
                            payload={"task_id": str(failure_task_id)},
                            status="dispatching",
                            attempt_count=1,
                        )
                    )
                    session.add(
                        AITaskEvent(
                            task_id=failure_task_id,
                            sequence_no=1,
                            event_type="task.started",
                            payload={"attempt_no": 1},
                        )
                    )

            failure_handler = None
            async with factory() as session:
                try:
                    with pytest.raises(RuntimeError, match=failure_stage):
                        async with session.begin():
                            failure_task = await session.get(AITask, failure_task_id)
                            failure_attempt = await session.get(AITaskAttempt, failure_attempt_id)
                            failure_outbox = await session.scalar(
                                select(OutboxEvent).where(OutboxEvent.task_id == failure_task_id)
                            )
                            assert failure_task is not None
                            assert failure_attempt is not None
                            assert failure_outbox is not None

                            if failure_stage == "after_case_flush":

                                def fail_after_case_flush(sync_session, _flush_context):
                                    if any(isinstance(row, _TestCase) for row in sync_session.new):
                                        raise RuntimeError("after_case_flush")

                                failure_handler = fail_after_case_flush
                                event.listen(
                                    session.sync_session,
                                    "after_flush",
                                    failure_handler,
                                )
                            elif failure_stage == "before_version_flush":

                                def fail_before_version_flush(
                                    sync_session, _flush_context, _instances
                                ):
                                    if any(
                                        isinstance(row, _TestCaseVersion)
                                        for row in sync_session.new
                                    ):
                                        raise RuntimeError("before_version_flush")

                                failure_handler = fail_before_version_flush
                                event.listen(
                                    session.sync_session,
                                    "before_flush",
                                    failure_handler,
                                )

                            failure_result = {
                                "business_type": "test_case_generation",
                                "batch_id": str(failure_batch_id),
                                "prompt_version_id": str(g7_prompt_version_id),
                                "model_config_id": str(model_id),
                                "context_sha256": frozen_context_sha256,
                                "snapshot_results": [
                                    {
                                        "snapshot_id": str(failure_snapshot_id),
                                        "raw_output": provider_case_output,
                                        "raw_content": json.dumps(
                                            provider_case_output, ensure_ascii=False
                                        ),
                                        "usage": {
                                            "prompt_tokens": 100,
                                            "completion_tokens": 80,
                                            "total_tokens": 180,
                                        },
                                        "provider_request_id": "g7-rollback-injection",
                                        "finish_reason": "stop",
                                    }
                                ],
                            }
                            await _TestCaseTaskResultWriterRouter().apply(
                                session,
                                failure_task,
                                outcome="succeeded",
                                result=failure_result,
                            )

                            if failure_stage == "after_g5_terminal_flush":
                                failure_task.status = "succeeded"
                                failure_task.progress_current = 1
                                failure_task.finished_at = failure_now
                                failure_attempt.status = "succeeded"
                                failure_attempt.finished_at = failure_now
                                failure_outbox.status = "dispatched"
                                failure_outbox.dispatched_at = failure_now
                                session.add(
                                    AITaskEvent(
                                        task_id=failure_task_id,
                                        sequence_no=2,
                                        event_type="task.succeeded",
                                        payload={"attempt_no": 1},
                                    )
                                )
                                await session.flush()
                                raise RuntimeError("after_g5_terminal_flush")
                finally:
                    if failure_handler is not None:
                        event_name = (
                            "after_flush"
                            if failure_stage == "after_case_flush"
                            else "before_flush"
                            if failure_stage == "before_version_flush"
                            else None
                        )
                        if event_name is not None:
                            event.remove(
                                session.sync_session,
                                event_name,
                                failure_handler,
                            )

            # A new Session proves the transaction rollback reached PostgreSQL,
            # not merely the in-memory ORM objects.
            async with factory() as session:
                rolled_back_task = await session.get(AITask, failure_task_id)
                rolled_back_batch = await session.get(_TestCaseGenerationBatch, failure_batch_id)
                rolled_back_item = await session.get(_TestCaseGenerationItem, failure_item_id)
                rolled_back_attempt = await session.get(AITaskAttempt, failure_attempt_id)
                rolled_back_outbox = await session.scalar(
                    select(OutboxEvent).where(OutboxEvent.task_id == failure_task_id)
                )
                assert rolled_back_task is not None
                assert rolled_back_task.status == "running"
                assert rolled_back_task.progress_current == 0
                assert rolled_back_batch is not None
                assert rolled_back_batch.status == "running"
                assert rolled_back_batch.result_summary == {}
                assert rolled_back_item is not None
                assert rolled_back_item.status == "running"
                assert rolled_back_item.generated_count == 0
                assert rolled_back_item.validation_summary == {}
                assert rolled_back_attempt is not None
                assert rolled_back_attempt.status == "running"
                assert rolled_back_outbox is not None
                assert rolled_back_outbox.status == "dispatching"
                assert rolled_back_outbox.attempt_count == 1
                assert (
                    await session.scalar(
                        select(func.count())
                        .select_from(AITaskEvent)
                        .where(AITaskEvent.task_id == failure_task_id)
                    )
                    == 1
                )
                assert (
                    await session.scalar(
                        select(func.count())
                        .select_from(_TestCase)
                        .where(_TestCase.test_case_generation_batch_id == failure_batch_id)
                    )
                    == 0
                )
                assert (
                    await session.scalar(
                        select(func.count())
                        .select_from(_TestCaseVersion)
                        .join(
                            _TestCase,
                            _TestCase.id == _TestCaseVersion.test_case_id,
                        )
                        .where(_TestCase.test_case_generation_batch_id == failure_batch_id)
                    )
                    == 0
                )

        assert any(
            str(request["body"].get("model", "")) == "g6-s7-api-model"
            for request in provider_requests
        )

    finally:
        # TestPointVersion is database-enforced append-only; the CI database is ephemeral.
        await engine.dispose()
        provider_server.shutdown()
        provider_server.server_close()
        provider_thread.join(timeout=2)
