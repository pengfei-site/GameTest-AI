import asyncio
import hashlib
import json
import shutil
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError

from app.ai_platform.execution import (
    RequirementAnalysisResultWriter,
)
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
from app.ai_platform.task_service import AITaskService
from app.ai_platform.worker import AITaskWorker
from app.core.config import Settings
from app.files.models import StoredFile
from app.identity.models import Membership, Organization, Role, User, UserSession
from app.identity.service import hash_password
from app.infrastructure.db.session import create_engine, create_session_factory
from app.main import create_app
from app.projects.models import Project
from app.requirements.models import (
    QuestionResolutionEvent,
    RequirementAnalysis,
    RequirementDocument,
    RequirementDocumentVersion,
    RequirementQuestion,
)
from app.requirements.service import RequirementService
from db_config import get_test_database_url


def _settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
    )


@pytest.mark.asyncio
async def test_schema_only_analysis_creation_is_rejected_before_database_access() -> None:
    """Schema-only 1.0 calls are retired; new analysis requires the formal RA1 identity."""
    service = RequirementService(None)
    ids = [uuid4() for _ in range(5)]

    with pytest.raises(HTTPException) as direct_error:
        await service.create_analysis(
            *ids,
            analysis_result={},
            questions=[],
            analysis_schema_version="1.0",
            analysis_contract_version=None,
        )
    assert direct_error.value.status_code == 422
    assert direct_error.value.detail["code"] == "REQUIREMENT_ANALYSIS_CONTRACT_SCHEMA_UNSUPPORTED"

    with pytest.raises(HTTPException) as task_error:
        await service.create_analysis_task(
            *ids,
            model_config_id=uuid4(),
            prompt_version_id=uuid4(),
            idempotency_key="retired-schema-only-request",
            analysis_schema_version="1.0",
            analysis_contract_version=None,
        )
    assert task_error.value.status_code == 422
    assert task_error.value.detail["code"] == "REQUIREMENT_ANALYSIS_CONTRACT_SCHEMA_UNSUPPORTED"


@pytest.mark.asyncio
async def test_requirement_api_document_analysis_and_clarification_flow(
    tmp_path, monkeypatch
) -> None:
    """验证需求文档 API、异步分析任务及澄清确认流程的端到端行为。"""
    settings = _settings().model_copy(update={"file_storage_local_root": tmp_path})
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    user = User(
        email_normalized=f"pr04-api-{uuid4().hex}@example.com",
        password_hash=hash_password("Correct-Horse-Battery-12!"),
        display_name="PR04 API User",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    org = Organization(name="PR04 API Org", slug=f"pr04-api-{uuid4().hex[:12]}")
    project_id = None
    document_id = None
    sse_task_id = None
    try:
        async with factory() as session:
            session.add_all([user, org])
            await session.flush()
            project = Project(
                organization_id=org.id,
                name="API Requirements",
                key=f"API{uuid4().hex[:6].upper()}",
                created_by=user.id,
            )
            session.add(project)
            other_project = Project(
                organization_id=org.id,
                name="Cross-project upload target",
                key=f"OTHER{uuid4().hex[:6].upper()}",
                created_by=user.id,
            )
            session.add(other_project)
            owner_role = (
                await session.execute(
                    select(Role).where(Role.code == "owner", Role.organization_id.is_(None))
                )
            ).scalar_one()
            session.add(
                Membership(
                    organization_id=org.id,
                    user_id=user.id,
                    role_id=owner_role.id,
                    status="active",
                    joined_at=datetime.now(UTC),
                )
            )
            await session.commit()
            project_id = project.id
            other_project_id = other_project.id

        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                login = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "email": user.email_normalized,
                        "password": "Correct-Horse-Battery-12!",
                    },
                )
                assert login.status_code == 200
                headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
                document_response = await client.post(
                    f"/api/v1/projects/{project_id}/requirement-documents",
                    headers=headers,
                    json={"title": "Refund API requirements"},
                )
                assert document_response.status_code == 201
                document_id = document_response.json()["data"]["id"]

                document_detail = await client.get(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}",
                    headers=headers,
                )
                assert document_detail.status_code == 200
                assert document_detail.json()["data"]["title"] == "Refund API requirements"

                version_response = await client.post(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions",
                    headers=headers,
                    json={
                        "extracted_text": "Refund requests must be idempotent.",
                        "original_filename": "refund.txt",
                        "content_type": "text/plain",
                    },
                )
                assert version_response.status_code == 201
                version_id = version_response.json()["data"]["id"]

                version_detail = await client.get(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions/{version_id}",
                    headers=headers,
                )
                assert version_detail.status_code == 200
                assert version_detail.json()["data"]["version_no"] == 1
                assert version_detail.json()["data"]["extracted_text"] == (
                    "Refund requests must be idempotent."
                )

                uploaded_version = await client.post(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions",
                    headers=headers,
                    files={
                        "file": (
                            "refund-policy.md",
                            b"# Refund policy\nRefund requests must be idempotent.",
                            "text/markdown",
                        )
                    },
                )
                assert uploaded_version.status_code == 201
                uploaded_data = uploaded_version.json()["data"]
                assert uploaded_data["version_no"] == 2
                assert uploaded_data["stored_file_id"]
                assert uploaded_data["parser_name"] == "utf8-text"
                assert uploaded_data["content_type"] == "text/markdown"
                assert uploaded_data["extracted_text"] == (
                    "# Refund policy\nRefund requests must be idempotent."
                )

                unsupported_upload = await client.post(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions",
                    headers=headers,
                    files={
                        "file": (
                            "payload.exe",
                            b"not a requirement document",
                            "application/octet-stream",
                        )
                    },
                )
                assert unsupported_upload.status_code == 415

                oversized_upload = await client.post(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions",
                    headers=headers,
                    files={
                        "file": (
                            "oversized.txt",
                            b"x" * (25 * 1024 * 1024 + 1),
                            "text/plain",
                        )
                    },
                )
                assert oversized_upload.status_code == 413

                missing_document_upload = await client.post(
                    f"/api/v1/projects/{project_id}/requirement-documents/{uuid4()}/versions",
                    headers=headers,
                    files={"file": ("orphan.txt", b"orphan content", "text/plain")},
                )
                assert missing_document_upload.status_code == 404

                cross_project_upload = await client.post(
                    f"/api/v1/projects/{other_project_id}/requirement-documents/{document_id}/versions",
                    headers=headers,
                    files={"file": ("cross-project.txt", b"must not attach", "text/plain")},
                )
                assert cross_project_upload.status_code == 404

                original_create_version = RequirementService.create_version

                async def fail_version_creation(self, *args, **kwargs):
                    raise HTTPException(status_code=409, detail="Simulated version write failure")

                monkeypatch.setattr(RequirementService, "create_version", fail_version_creation)
                failed_version_response = await client.post(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions",
                    headers=headers,
                    files={"file": ("forced-failure.txt", b"cleanup this object", "text/plain")},
                )
                monkeypatch.setattr(RequirementService, "create_version", original_create_version)
                assert failed_version_response.status_code == 409
                async with factory() as verify_session:
                    failed_file = (
                        await verify_session.execute(
                            select(StoredFile).where(
                                StoredFile.project_id == project_id,
                                StoredFile.original_filename == "forced-failure.txt",
                            )
                        )
                    ).scalar_one()
                    assert failed_file.status == "deleted"
                    assert not (tmp_path / failed_file.bucket / failed_file.object_key).exists()
                    invalid_target_files = (
                        (
                            await verify_session.execute(
                                select(StoredFile).where(
                                    StoredFile.original_filename.in_(
                                        ["orphan.txt", "cross-project.txt"]
                                    )
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    assert invalid_target_files == []

                async def persist_then_fail(self, *args, **kwargs):
                    await original_create_version(self, *args, **kwargs)
                    raise HTTPException(
                        status_code=502,
                        detail="Simulated post-commit response failure",
                    )

                monkeypatch.setattr(RequirementService, "create_version", persist_then_fail)
                committed_version_response = await client.post(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions",
                    headers=headers,
                    files={
                        "file": (
                            "committed-then-failed.txt",
                            b"keep this referenced object",
                            "text/plain",
                        )
                    },
                )
                monkeypatch.setattr(RequirementService, "create_version", original_create_version)
                assert committed_version_response.status_code == 502
                async with factory() as verify_session:
                    committed_file = (
                        await verify_session.execute(
                            select(StoredFile).where(
                                StoredFile.project_id == project_id,
                                StoredFile.original_filename == "committed-then-failed.txt",
                            )
                        )
                    ).scalar_one()
                    assert committed_file.status == "available"
                    assert (tmp_path / committed_file.bucket / committed_file.object_key).exists()

                missing_version = await client.get(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions/{uuid4()}",
                    headers=headers,
                )
                assert missing_version.status_code == 404

                legacy_analysis_response = await client.post(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions/{version_id}/analyses",
                    headers=headers,
                    json={
                        "analysis_result": {"summary": "Legacy analysis must be rejected"},
                        "questions": [],
                    },
                )
                assert legacy_analysis_response.status_code == 422

                v2_api_analysis = await client.post(
                    (
                        f"/api/v1/projects/{project_id}/requirement-documents/"
                        f"{document_id}/versions/{uploaded_data['id']}/analyses"
                    ),
                    headers=headers,
                    json={
                        "analysis_schema_version": "2.0",
                        "analysis_result": {"module": "Refund", "summary": "V2 must be rejected"},
                        "questions": [],
                    },
                )
                assert v2_api_analysis.status_code == 422

                # Formal Requirement Analysis 1.0 direct-save API: preserve the
                # complete Question contract, hash the complete payload, and keep
                # the existing append-only clarification-event relationship.
                ra1_payload = {
                    "schema_version": "1.0",
                    "analysis_result": {
                        "module": "Refund",
                        "summary": "Refund request clarification.",
                        "business_rules": [],
                        "preconditions": [],
                        "states": [],
                        "state_transitions": [],
                        "numeric_constraints": [],
                        "exception_cases": [],
                        "non_functional_requirements": [],
                        "design_risks": [],
                        "analysis_warnings": [],
                    },
                    "questions": [
                        {
                            "question_id": "Q001",
                            "question_text": "Which timezone defines the daily refund limit reset?",
                            "question_type": "requirement_clarification",
                            "related_refs": [],
                            "impact": (
                                "The reset boundary affects whether a refund request is accepted."
                            ),
                            "suggested_resolution": (
                                "Specify the business timezone used for the daily reset."
                            ),
                            "evidence": [
                                {
                                    "evidence_id": "EV001",
                                    "source_type": "requirement_text",
                                    "source_ref": {
                                        "source_id": "SRC001",
                                        "source_name": "Refund requirements",
                                        "source_version": "unspecified",
                                        "location": "Section 2.1",
                                    },
                                    "excerpt": "A user may submit one refund request per day.",
                                    "reasoning": (
                                        "This statement establishes the daily limit but does "
                                        "not identify the timezone boundary."
                                    ),
                                    "missing_information": [],
                                    "impact": (
                                        "The missing timezone prevents an exact daily reset "
                                        "boundary from being determined."
                                    ),
                                }
                            ],
                        }
                    ],
                }
                ra1_analysis_url = (
                    f"/api/v1/projects/{project_id}/requirement-documents/"
                    f"{document_id}/versions/{uploaded_data['id']}/analyses"
                )
                ra1_request_body = {
                    "analysis_contract_version": "requirement-analysis-1.0",
                    "analysis_schema_version": "1.0",
                    "contract_payload": ra1_payload,
                }

                # The direct-save API must enforce the same disabled formal
                # contract gate as asynchronous task creation. No new analysis
                # row may be added while the gate is disabled.
                blocked_ra1_response = await client.post(
                    ra1_analysis_url,
                    headers=headers,
                    json=ra1_request_body,
                )
                assert blocked_ra1_response.status_code == 422
                assert "REQUIREMENT_ANALYSIS_CONTRACT_NOT_ENABLED" in blocked_ra1_response.text

                async with factory() as verify_session:
                    analyses_after_block = (
                        (
                            await verify_session.execute(
                                select(RequirementAnalysis.id).where(
                                    RequirementAnalysis.document_version_id == uploaded_data["id"]
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    current_after_block = await verify_session.scalar(
                        select(RequirementAnalysis).where(
                            RequirementAnalysis.document_version_id == uploaded_data["id"],
                            RequirementAnalysis.is_current.is_(True),
                        )
                    )
                    assert analyses_after_block == []
                    assert current_after_block is None

                # Explicitly enable the module-level gate only inside this
                # integration test to retain coverage of the V1 persistence
                # and clarification-event path after activation.
                monkeypatch.setattr(
                    "app.requirements.service.REQUIREMENT_ANALYSIS_CONTRACT_ENABLED",
                    True,
                )
                ra1_response = await client.post(
                    ra1_analysis_url,
                    headers=headers,
                    json=ra1_request_body,
                )
                assert ra1_response.status_code == 201, ra1_response.text
                ra1_analysis_id = ra1_response.json()["data"]["id"]
                ra1_questions_response = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{ra1_analysis_id}/questions",
                    headers=headers,
                )
                assert ra1_questions_response.status_code == 200
                ra1_question = ra1_questions_response.json()["data"][0]
                assert ra1_question["question_id"] == "Q001"
                assert ra1_question["question_type"] == "requirement_clarification"
                assert ra1_question["impact"] is None
                assert ra1_question["contract_payload"] == ra1_payload["questions"][0]
                ra1_question_id = ra1_question["id"]

                async with factory() as verify_session:
                    persisted_analysis = await verify_session.get(
                        RequirementAnalysis, ra1_analysis_id
                    )
                    persisted_question = await verify_session.get(
                        RequirementQuestion, ra1_question_id
                    )
                    assert persisted_analysis is not None
                    assert persisted_question is not None
                    assert persisted_question.contract_payload == ra1_payload["questions"][0]
                    canonical_payload = {
                        "schema_version": "1.0",
                        "analysis_result": persisted_analysis.analysis_result,
                        "questions": [persisted_question.contract_payload],
                    }
                    expected_sha256 = hashlib.sha256(
                        json.dumps(
                            canonical_payload,
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        ).encode("utf-8")
                    ).hexdigest()
                    assert persisted_analysis.analysis_sha256 == expected_sha256

                event_response = await client.post(
                    f"/api/v1/projects/{project_id}/analyses/{ra1_analysis_id}/questions/{ra1_question_id}/resolution-events",
                    headers=headers,
                    json={
                        "action": "resolved",
                        "resolution_text": "A business request key enforces idempotency.",
                        "expected_clarification_revision": 0,
                    },
                )
                assert event_response.status_code == 201
                assert event_response.json()["data"]["revision_no"] == 1

                refreshed_questions = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{ra1_analysis_id}/questions",
                    headers=headers,
                )
                assert refreshed_questions.status_code == 200
                assert len(refreshed_questions.json()["data"]) == 1
                assert refreshed_questions.json()["data"][0]["clarification_revision"] == 1

                stale = await client.post(
                    f"/api/v1/projects/{project_id}/analyses/{ra1_analysis_id}/questions/{ra1_question_id}/resolution-events",
                    headers=headers,
                    json={
                        "action": "revised",
                        "resolution_text": "Stale revision must fail.",
                        "expected_clarification_revision": 0,
                    },
                )
                assert stale.status_code == 409
                assert stale.json()["error"]["code"] == "CLARIFICATION_REVISION_CONFLICT"

                history = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{ra1_analysis_id}/questions/{ra1_question_id}/events",
                    headers=headers,
                )
                assert history.status_code == 200
                assert len(history.json()["data"]) == 1

                reopened = await client.post(
                    f"/api/v1/projects/{project_id}/analyses/{ra1_analysis_id}/questions/{ra1_question_id}/resolution-events",
                    headers=headers,
                    json={
                        "action": "reopened",
                        "comment": "Needs another business confirmation.",
                        "expected_clarification_revision": 1,
                    },
                )
                assert reopened.status_code == 201
                refreshed = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{ra1_analysis_id}/questions",
                    headers=headers,
                )
                assert refreshed.json()["data"][0]["current_status"] == "pending"

                async with factory() as session:
                    catalog = await session.scalar(
                        select(AIProviderCatalog).where(
                            AIProviderCatalog.code == "openai_compatible"
                        )
                    )
                    assert catalog is not None
                    provider = AIProviderConfig(
                        organization_id=org.id,
                        provider_catalog_id=catalog.id,
                        display_name="SSE Test Provider",
                        base_url="https://provider.example/v1",
                        credential_secret_ref="test-secret-envelope",
                        created_by=user.id,
                    )
                    session.add(provider)
                    await session.flush()
                    model = AIModelConfig(
                        organization_id=org.id,
                        provider_config_id=provider.id,
                        model_code="sse-test-model",
                        display_name="SSE Test Model",
                    )
                    template = PromptTemplate(
                        organization_id=org.id,
                        code=f"sse-prompt-{uuid4().hex[:8]}",
                        name="SSE Test Prompt",
                        business_type="requirement_analysis",
                    )
                    session.add_all([model, template])
                    await session.flush()
                    prompt = PromptVersion(
                        organization_id=org.id,
                        prompt_template_id=template.id,
                        version_no=1,
                        template_text="Analyze {{ requirement }}",
                        variables_schema={},
                        output_schema={},
                        created_by=user.id,
                    )
                    session.add(prompt)
                    await session.flush()
                    sse_task = await AITaskService(session).create_task(
                        organization_id=org.id,
                        project_id=project_id,
                        actor_user_id=user.id,
                        task_type="requirement_analysis",
                        idempotency_key=f"sse-task-{uuid4().hex}",
                        endpoint_key="tests.sse",
                        request_hash="0" * 64,
                        business_type="requirement_analysis",
                        business_id=uuid4(),
                        model_config_id=model.id,
                        prompt_version_id=prompt.id,
                        execution_snapshot={},
                    )
                    sse_task_id = sse_task.id
                    await AITaskService(session).request_cancel(sse_task_id)

                stream_response = await client.get(
                    f"/api/v1/projects/{project_id}/tasks/{sse_task_id}/events/stream",
                    headers=headers,
                )
                assert stream_response.status_code == 200
                assert stream_response.headers["content-type"].startswith("text/event-stream")
                assert "id: 1\nevent: task.queued\n" in stream_response.text
                assert "id: 2\nevent: task.cancelled\n" in stream_response.text

                # Archived projects must be inaccessible to requirements routes.
                async with factory() as session:
                    archived_project = await session.get(Project, project_id)
                    assert archived_project is not None
                    archived_project.status = "archived"
                    await session.commit()
                archived_document = await client.get(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}",
                    headers=headers,
                )
                assert archived_document.status_code == 404
                archived_version = await client.get(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions/{version_id}",
                    headers=headers,
                )
                assert archived_version.status_code == 404
                rejected_new_version = await client.post(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions",
                    headers=headers,
                    json={"extracted_text": "Must not append to archived project."},
                )
                assert rejected_new_version.status_code == 404
    finally:
        async with factory() as session:
            if document_id is not None:
                for table in (
                    "question_resolution_events",
                    "requirement_questions",
                    "requirement_document_versions",
                    "requirement_analyses",
                ):
                    await session.execute(text(f"ALTER TABLE {table} DISABLE TRIGGER USER"))
                analysis_ids = select(RequirementAnalysis.id).where(
                    RequirementAnalysis.requirement_document_id == document_id
                )
                await session.execute(
                    delete(QuestionResolutionEvent).where(
                        QuestionResolutionEvent.analysis_id.in_(analysis_ids)
                    )
                )
                await session.execute(
                    delete(RequirementQuestion).where(
                        RequirementQuestion.analysis_id.in_(analysis_ids)
                    )
                )
                await session.execute(
                    delete(RequirementAnalysis).where(
                        RequirementAnalysis.requirement_document_id == document_id
                    )
                )
                await session.execute(
                    delete(RequirementDocumentVersion).where(
                        RequirementDocumentVersion.requirement_document_id == document_id
                    )
                )
                await session.execute(
                    delete(RequirementDocument).where(RequirementDocument.id == document_id)
                )
                for table in (
                    "requirement_analyses",
                    "requirement_document_versions",
                    "requirement_questions",
                    "question_resolution_events",
                ):
                    await session.execute(text(f"ALTER TABLE {table} ENABLE TRIGGER USER"))
            if sse_task_id is not None:
                await session.execute(text("ALTER TABLE ai_task_events DISABLE TRIGGER USER"))
                await session.execute(text("ALTER TABLE prompt_versions DISABLE TRIGGER USER"))
                task_ids = select(AITask.id).where(AITask.organization_id == org.id)
                await session.execute(delete(AITaskEvent).where(AITaskEvent.task_id.in_(task_ids)))
                await session.execute(delete(OutboxEvent).where(OutboxEvent.task_id.in_(task_ids)))
                await session.execute(
                    delete(IdempotencyRecord).where(IdempotencyRecord.resource_id.in_(task_ids))
                )
                await session.execute(
                    delete(AITaskAttempt).where(AITaskAttempt.task_id.in_(task_ids))
                )
                await session.execute(delete(AITask).where(AITask.id.in_(task_ids)))
                await session.execute(
                    delete(PromptVersion).where(PromptVersion.organization_id == org.id)
                )
                await session.execute(
                    delete(PromptTemplate).where(PromptTemplate.organization_id == org.id)
                )
                await session.execute(
                    delete(AIModelConfig).where(AIModelConfig.organization_id == org.id)
                )
                await session.execute(
                    delete(AIProviderConfig).where(AIProviderConfig.organization_id == org.id)
                )
                await session.execute(text("ALTER TABLE ai_task_events ENABLE TRIGGER USER"))
                await session.execute(text("ALTER TABLE prompt_versions ENABLE TRIGGER USER"))
            if project_id is not None:
                await session.execute(
                    delete(StoredFile).where(
                        StoredFile.project_id.in_([project_id, other_project_id])
                    )
                )
                await session.execute(
                    delete(Project).where(Project.id.in_([project_id, other_project_id]))
                )
            await session.execute(delete(UserSession).where(UserSession.user_id == user.id))
            await session.execute(delete(Membership).where(Membership.user_id == user.id))
            await session.execute(delete(Organization).where(Organization.id == org.id))
            await session.execute(delete(User).where(User.id == user.id))
            await session.commit()
        await engine.dispose()
        shutil.rmtree(tmp_path, ignore_errors=True)
