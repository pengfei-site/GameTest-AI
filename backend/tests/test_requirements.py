import asyncio
import json
import shutil
from copy import deepcopy
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError

from app.ai_platform.execution import (
    RequirementAnalysisResultWriter,
    RequirementAnalysisTaskExecutor,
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
from app.ai_platform.provider_adapters import (
    AIModelExecutionService,
    ProviderAdapterRegistry,
    ProviderCompletion,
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
    RequirementAnalysisModule,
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
async def test_requirement_versions_analysis_isolation_and_append_only_clarification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证需求文档版本隔离、分析结果绑定指定版本，以及澄清事件只追加不覆盖。"""
    settings = _settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    user = User(
        email_normalized=f"pr04-{uuid4().hex}@example.com",
        password_hash=hash_password("Correct-Horse-Battery-12!"),
        display_name="PR04 Integration User",
        status="active",
        email_verified_at=datetime.now(UTC),
    )
    org = Organization(name="PR04 Org", slug=f"pr04-{uuid4().hex[:12]}")
    project = None
    document_id = None
    try:
        async with factory() as session:
            session.add_all([user, org])
            await session.flush()
            project = Project(
                organization_id=org.id,
                name="Requirements",
                key=f"R{uuid4().hex[:6].upper()}",
                created_by=user.id,
            )
            session.add(project)
            role = (
                await session.execute(
                    select(Role).where(Role.code == "owner", Role.organization_id.is_(None))
                )
            ).scalar_one()
            session.add(
                Membership(
                    organization_id=org.id,
                    user_id=user.id,
                    role_id=role.id,
                    status="active",
                    joined_at=datetime.now(UTC),
                )
            )
            await session.commit()
            organization_id, project_id, user_id = org.id, project.id, user.id
        async with factory() as session:
            service = RequirementService(session)
            document = await service.create_document(
                organization_id, project_id, user_id, title="Refund flow", description=None
            )
            document_id = document.id
            version = await service.create_version(
                organization_id,
                project_id,
                document.id,
                user_id,
                extracted_text="Refund may be retried.",
                stored_file_id=None,
                original_filename="refund.txt",
                content_type="text/plain",
                parser_name="plain",
                parser_version="1",
                parse_metadata={},
            )
            assert version.version_no == 1
            version_id = version.id

            async def append_concurrent_version(suffix: str) -> int:
                async with factory() as concurrent_session:
                    appended = await RequirementService(concurrent_session).create_version(
                        organization_id,
                        project_id,
                        document.id,
                        user_id,
                        extracted_text=f"Concurrent requirement revision {suffix}.",
                        stored_file_id=None,
                        original_filename=f"concurrent-{suffix}.txt",
                        content_type="text/plain",
                        parser_name="plain",
                        parser_version="1",
                        parse_metadata={},
                    )
                    return appended.version_no

            concurrent_version_numbers = await asyncio.gather(
                append_concurrent_version("A"),
                append_concurrent_version("B"),
            )
            assert sorted(concurrent_version_numbers) == [2, 3]

            # Owner-level test connection must still be stopped by the database trigger,
            # independently of the Runtime role's table ACL denying UPDATE / DELETE.
            with pytest.raises(DBAPIError):
                await session.execute(
                    text(
                        "UPDATE requirement_document_versions "
                        "SET extracted_text = 'tampered' WHERE id = :id"
                    ).bindparams(id=version_id)
                )
            await session.rollback()
            with pytest.raises(DBAPIError):
                await session.execute(
                    text("DELETE FROM requirement_document_versions WHERE id = :id").bindparams(
                        id=version_id
                    )
                )
            await session.rollback()
            await session.refresh(version)
            assert version.extracted_text == "Refund may be retried."
            assert version.content_sha256 is not None

            result = {"summary": "Refund flow"}
            questions = [
                {"question_key": "Q-01", "question_text": "Can a refund be submitted twice?"}
            ]
            analysis_a = await service.create_analysis(
                organization_id,
                project_id,
                document_id,
                version_id,
                user_id,
                analysis_result=result,
                questions=questions,
                analysis_schema_version="2.0",
            )
            assert analysis_a.analysis_result["modules"][0]["module_key"] == "OTHER"
            event = await service.append_resolution_event(
                organization_id,
                project_id,
                analysis_a.id,
                (await service.list_questions(organization_id, project_id, analysis_a.id))[0]["id"],
                user_id,
                action="resolved",
                resolution_text="Idempotency key prevents duplicate refunds.",
                comment=None,
                expected_clarification_revision=0,
            )
            assert event.revision_no == 1
            question_row = await session.scalar(
                select(RequirementQuestion).where(RequirementQuestion.id == event.question_id)
            )
            assert question_row is not None
            assert event.module_id == question_row.module_id
            other_module = await session.scalar(
                select(RequirementAnalysisModule).where(
                    RequirementAnalysisModule.analysis_id == analysis_a.id,
                    RequirementAnalysisModule.is_other.is_(True),
                )
            )
            assert other_module is not None
            other_module_id = other_module.id
            assert question_row.module_id == other_module_id
            with pytest.raises(DBAPIError):
                async with session.begin_nested():
                    await session.execute(
                        text(
                            "UPDATE requirement_analysis_modules SET module_name='tampered' "
                            "WHERE id=:id"
                        ).bindparams(id=other_module_id)
                    )
            assert event.module_id == other_module_id

            async def concurrent_revision() -> QuestionResolutionEvent:
                async with factory() as concurrent_session:
                    return await RequirementService(concurrent_session).append_resolution_event(
                        organization_id,
                        project_id,
                        analysis_a.id,
                        event.question_id,
                        user_id,
                        action="revised",
                        resolution_text="Refund request is idempotent.",
                        comment=None,
                        expected_clarification_revision=1,
                    )

            concurrent_results = await asyncio.gather(
                concurrent_revision(), concurrent_revision(), return_exceptions=True
            )
            assert (
                sum(isinstance(item, QuestionResolutionEvent) for item in concurrent_results) == 1
            )
            conflicts = [
                item
                for item in concurrent_results
                if isinstance(item, HTTPException)
                and isinstance(item.detail, dict)
                and item.detail.get("code") == "CLARIFICATION_REVISION_CONFLICT"
            ]
            assert len(conflicts) == 1
            reopen = await service.append_resolution_event(
                organization_id,
                project_id,
                analysis_a.id,
                event.question_id,
                user_id,
                action="reopened",
                resolution_text=None,
                comment="Need to reconfirm.",
                expected_clarification_revision=2,
            )
            assert reopen.revision_no == 3

            with pytest.raises(HTTPException) as conflict:
                await service.append_resolution_event(
                    organization_id,
                    project_id,
                    analysis_a.id,
                    event.question_id,
                    user_id,
                    action="revised",
                    resolution_text="Stale update",
                    comment=None,
                    expected_clarification_revision=0,
                )
            assert conflict.value.status_code == 409
            assert conflict.value.detail["code"] == "CLARIFICATION_REVISION_CONFLICT"
            analysis_b = await service.create_analysis(
                organization_id,
                project_id,
                document_id,
                version_id,
                user_id,
                analysis_result=result,
                questions=questions,
                analysis_schema_version="2.0",
            )
            assert analysis_b.revision_no == 2
            assert analysis_b.id != analysis_a.id
            b_questions = await service.list_questions(organization_id, project_id, analysis_b.id)
            assert b_questions[0]["current_status"] == "pending"
            assert b_questions[0]["id"] != event.question_id
            assert analysis_a.is_current is False
            assert analysis_b.is_current is True
            events = await service.list_events(
                organization_id, project_id, analysis_a.id, event.question_id
            )
            assert len(events) == 3
            with pytest.raises(DBAPIError):
                await session.execute(
                    text(
                        "UPDATE question_resolution_events SET comment='tampered' WHERE id=:id"
                    ).bindparams(id=event.id)
                )
                await session.commit()
            await session.rollback()

        async with factory() as session:
            catalog = (
                await session.execute(
                    select(AIProviderCatalog).where(AIProviderCatalog.code == "openai_compatible")
                )
            ).scalar_one()
            provider = AIProviderConfig(
                organization_id=organization_id,
                provider_catalog_id=catalog.id,
                display_name="Queued Analysis Provider",
                base_url="https://provider.example/v1",
                credential_secret_ref="encrypted-test-envelope",
                created_by=user_id,
            )
            session.add(provider)
            await session.flush()
            model = AIModelConfig(
                organization_id=organization_id,
                provider_config_id=provider.id,
                model_code="analysis-model",
                display_name="Analysis Model",
            )
            template = PromptTemplate(
                organization_id=organization_id,
                code=f"analysis-prompt-{uuid4().hex[:8]}",
                name="Requirement Analysis Prompt",
                business_type="requirement_analysis",
            )
            session.add_all([model, template])
            await session.flush()
            model_config_id = model.id
            prompt = PromptVersion(
                organization_id=organization_id,
                prompt_template_id=template.id,
                version_no=1,
                template_text="Analyze the requirement: {{ requirement }}",
                variables_schema={"type": "object"},
                output_schema={"type": "object"},
                created_by=user_id,
            )
            session.add(prompt)
            await session.flush()
            prompt_version_id = prompt.id

            queued_analysis, queued_task = await RequirementService(session).create_analysis_task(
                organization_id,
                project_id,
                document_id,
                version_id,
                user_id,
                model_config_id=model.id,
                prompt_version_id=prompt.id,
                idempotency_key="analysis-request-001",
                analysis_schema_version="2.0",
            )
            assert queued_analysis.status == "queued"
            queued_modules = list(
                (
                    await session.scalars(
                        select(RequirementAnalysisModule).where(
                            RequirementAnalysisModule.analysis_id == queued_analysis.id
                        )
                    )
                ).all()
            )
            assert len(queued_modules) == 1
            assert queued_modules[0].module_key == "OTHER"
            assert queued_modules[0].is_other is True
            assert queued_analysis.analysis_result is None
            assert queued_analysis.ai_task_id == queued_task.id
            assert queued_task.status == "queued"
            assert queued_task.business_id == queued_analysis.id
            assert queued_task.execution_snapshot["document_version_id"] == str(version_id)
            assert queued_task.execution_snapshot["prompt_version_id"] == str(prompt.id)
            assert "credential_secret_ref" not in queued_task.execution_snapshot
            queued_analysis_id = queued_analysis.id
            queued_task_id = queued_task.id
            snapshot_at_creation = deepcopy(queued_task.execution_snapshot)

            # Change current configuration after task creation and append Prompt v2.
            # The already-created task must retain the complete v1/M1 execution snapshot.
            provider.base_url = "https://provider-v2.example/v1"
            model.display_name = "Analysis Model M2"
            model.parameters = {"temperature": 0.75}
            model.capabilities = {"json_mode": True}
            session.add(
                PromptVersion(
                    organization_id=organization_id,
                    prompt_template_id=template.id,
                    version_no=2,
                    template_text="Revised prompt v2: {{ requirement }}",
                    variables_schema={"type": "object", "title": "v2"},
                    output_schema={"type": "object", "title": "v2"},
                    change_summary="Snapshot independence test",
                    created_by=user_id,
                )
            )
            await session.commit()

            async with factory() as snapshot_session:
                stored_snapshot_task = await snapshot_session.get(AITask, queued_task_id)
                assert stored_snapshot_task is not None
                assert stored_snapshot_task.execution_snapshot == snapshot_at_creation
                frozen_snapshot = deepcopy(stored_snapshot_task.execution_snapshot)

            captured_requests = []

            class CapturingAdapter:
                async def complete(self, request):
                    captured_requests.append(request)
                    return ProviderCompletion(
                        content=json.dumps(
                            {
                                "analysis_result": {
                                    "modules": [{"module_key": "OTHER", "module_name": "其他模块"}],
                                    "summary": "Snapshot execution",
                                    "business_rules": [],
                                    "preconditions": [],
                                    "states": [],
                                    "numeric_constraints": [],
                                    "exception_cases": [],
                                },
                                "questions": [],
                            },
                            ensure_ascii=False,
                        ),
                        usage={},
                        request_id="fake-snapshot-request",
                        finish_reason="stop",
                    )

            monkeypatch.setattr(
                AIModelExecutionService,
                "_decrypt_api_key",
                lambda self, organization_id, provider: "fake-test-key",
            )
            executor = RequirementAnalysisTaskExecutor(
                factory,
                object(),
                registry=ProviderAdapterRegistry(
                    adapters={"openai_compatible": CapturingAdapter()}
                ),
            )
            await executor.execute(
                organization_id=organization_id,
                execution_snapshot=frozen_snapshot,
            )
            assert len(captured_requests) == 1
            captured_request = captured_requests[0]
            assert captured_request.base_url == snapshot_at_creation["provider_base_url"]
            assert captured_request.model_code == snapshot_at_creation["model_code"]
            assert captured_request.parameters == snapshot_at_creation["model_parameters"]
            assert captured_request.messages[1]["content"] == (
                "Analyze the requirement: Refund may be retried."
            )

            repeated_analysis, repeated_task = await RequirementService(
                session
            ).create_analysis_task(
                organization_id,
                project_id,
                document_id,
                version_id,
                user_id,
                model_config_id=model.id,
                prompt_version_id=prompt.id,
                idempotency_key="analysis-request-001",
                analysis_schema_version="2.0",
            )
            assert repeated_analysis.id == queued_analysis.id
            assert repeated_task.id == queued_task.id

            concurrent_version = await RequirementService(session).create_version(
                organization_id,
                project_id,
                document_id,
                user_id,
                extracted_text="Concurrent analysis idempotency case.",
                stored_file_id=None,
                original_filename="concurrent.txt",
                content_type="text/plain",
                parser_name="plain",
                parser_version="1",
                parse_metadata={},
            )
            concurrent_version_id = concurrent_version.id

            async def create_concurrent_analysis() -> tuple[str, str]:
                async with factory() as concurrent_session:
                    analysis_item, task_item = await RequirementService(
                        concurrent_session
                    ).create_analysis_task(
                        organization_id,
                        project_id,
                        document_id,
                        concurrent_version_id,
                        user_id,
                        model_config_id=model_config_id,
                        prompt_version_id=prompt_version_id,
                        idempotency_key="analysis-request-concurrent-001",
                        analysis_schema_version="2.0",
                    )
                    return str(analysis_item.id), str(task_item.id)

            concurrent_results = await asyncio.gather(
                create_concurrent_analysis(), create_concurrent_analysis()
            )
            assert concurrent_results[0] == concurrent_results[1]

            with pytest.raises(HTTPException) as reused_key:
                await RequirementService(session).create_analysis_task(
                    organization_id,
                    project_id,
                    document_id,
                    version_id,
                    user_id,
                    model_config_id=model.id,
                    prompt_version_id=prompt.id,
                    idempotency_key="analysis-request-001",
                    analysis_schema_version="2.1",
                )
            assert reused_key.value.status_code == 409
            await session.rollback()

        async with factory() as session:
            stored_analysis = await session.get(RequirementAnalysis, queued_analysis_id)
            stored_task = await session.get(AITask, queued_task_id)
            assert stored_analysis is not None and stored_task is not None
            assert stored_analysis.status == "queued"
            assert stored_analysis.is_current is True
            assert stored_analysis.ai_task_id == stored_task.id
            assert stored_task.status == "queued"
            assert (
                await session.scalar(
                    select(OutboxEvent.id).where(OutboxEvent.task_id == stored_task.id)
                )
                is not None
            )
            assert (
                await session.scalar(
                    select(IdempotencyRecord.id).where(
                        IdempotencyRecord.resource_id == stored_task.id
                    )
                )
                is not None
            )

        analysis_worker = AITaskWorker(
            factory,
            worker_id="requirement-analysis-test-worker",
            result_writer=RequirementAnalysisResultWriter(),
        )
        claimed = await analysis_worker.claim_one(task_id=queued_task_id)
        assert claimed is not None
        claimed_task_id, attempt_id = claimed
        assert claimed_task_id == queued_task_id
        async with factory() as session:
            claimed_task = await session.get(AITask, queued_task_id)
            assert claimed_task is not None
            assert claimed_task.execution_snapshot == snapshot_at_creation
        assert (
            await analysis_worker.finish_attempt(
                attempt_id,
                outcome="succeeded",
                result={
                    "analysis_result": {
                        "modules": [{"module_key": "REFUND", "module_name": "退款"}],
                        "summary": "Refunds must be idempotent",
                        "business_rules": [
                            {
                                "rule_id": "R-REFUND-01",
                                "module_key": "REFUND",
                                "rule_text": "A refund must be idempotent.",
                                "source_text": "Refunds must be idempotent.",
                                "status": "confirmed",
                            }
                        ],
                        "preconditions": [],
                        "states": ["pending", "completed"],
                        "numeric_constraints": [],
                        "exception_cases": ["A refund request times out."],
                    },
                    "questions": [
                        {
                            "question_key": "Q-AI-01",
                            "module_key": "OTHER",
                            "question_text": "What happens when a refund times out?",
                            "source_text": "Refund timeout handling",
                        },
                        {
                            "question_key": "Q-AI-02",
                            "module_key": "REFUND",
                            "question_text": "Which order states allow a refund?",
                            "source_text": "Refund eligibility",
                        },
                    ],
                    "usage": {"total_tokens": 42},
                },
            )
            == "succeeded"
        )
        async with factory() as session:
            completed = await session.get(RequirementAnalysis, queued_analysis_id)
            assert completed is not None
            assert completed.status == "succeeded"
            assert {module["module_key"] for module in completed.analysis_result["modules"]} == {
                "REFUND",
                "OTHER",
            }
            assert completed.analysis_result["business_rules"][0]["rule_id"] == "R-REFUND-01"
            assert completed.analysis_sha256 is not None
            completed_modules = list(
                (
                    await session.scalars(
                        select(RequirementAnalysisModule).where(
                            RequirementAnalysisModule.analysis_id == queued_analysis_id
                        )
                    )
                ).all()
            )
            assert {module.module_key for module in completed_modules} == {
                "OTHER",
                "REFUND",
            }
            completed_question = await session.scalar(
                select(RequirementQuestion).where(
                    RequirementQuestion.analysis_id == queued_analysis_id,
                    RequirementQuestion.question_key == "Q-AI-01",
                )
            )
            assert completed_question is not None
            other_module_id = next(
                module.id for module in completed_modules if module.module_key == "OTHER"
            )
            refund_module_id = next(
                module.id for module in completed_modules if module.module_key == "REFUND"
            )
            completed_questions = list(
                (
                    await session.scalars(
                        select(RequirementQuestion)
                        .where(RequirementQuestion.analysis_id == queued_analysis_id)
                        .order_by(RequirementQuestion.question_no)
                    )
                ).all()
            )
            assert len(completed_questions) == 2
            assert completed_questions[0].module_id == other_module_id
            assert completed_questions[1].module_id == refund_module_id
            assert completed_question.module_id == other_module_id
            assert completed.analysis_result["business_rules"][0]["module_id"] == str(
                refund_module_id
            )
            assert {
                module["module_key"]: module["module_id"]
                for module in completed.analysis_result["modules"]
            }["OTHER"] == str(other_module_id)
            with pytest.raises(DBAPIError):
                await session.execute(
                    text(
                        "UPDATE requirement_analyses "
                        "SET analysis_result = '{\"tampered\": true}'::jsonb "
                        "WHERE id = :id"
                    ).bindparams(id=queued_analysis_id)
                )
                await session.commit()
            await session.rollback()
            questions = await RequirementService(session).list_questions(
                organization_id, project_id, queued_analysis_id
            )
            assert len(questions) == 2
            assert [question["question_key"] for question in questions] == [
                "Q-AI-01",
                "Q-AI-02",
            ]
            assert all(question["current_status"] == "pending" for question in questions)

        async with factory() as session:
            cancelled_analysis, cancelled_task = await RequirementService(
                session
            ).create_analysis_task(
                organization_id,
                project_id,
                document_id,
                version_id,
                user_id,
                model_config_id=model_config_id,
                prompt_version_id=prompt_version_id,
                idempotency_key="analysis-request-cancel-001",
                analysis_schema_version="2.0",
            )
            cancelled_task = await AITaskService(session).request_cancel(cancelled_task.id)
            assert cancelled_task.status == "cancelled"
            assert cancelled_analysis.status == "cancelled"
    finally:
        async with factory() as session:
            if document_id is not None:
                await session.execute(
                    text("ALTER TABLE question_resolution_events DISABLE TRIGGER USER")
                )
                await session.execute(
                    text("ALTER TABLE requirement_questions DISABLE TRIGGER USER")
                )
                await session.execute(
                    text("ALTER TABLE requirement_analysis_modules DISABLE TRIGGER USER")
                )
                await session.execute(
                    text("ALTER TABLE requirement_document_versions DISABLE TRIGGER USER")
                )
                await session.execute(text("ALTER TABLE requirement_analyses DISABLE TRIGGER USER"))
                await session.execute(text("ALTER TABLE ai_task_events DISABLE TRIGGER USER"))
                await session.execute(text("ALTER TABLE prompt_versions DISABLE TRIGGER USER"))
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
                    delete(RequirementAnalysisModule).where(
                        RequirementAnalysisModule.analysis_id.in_(analysis_ids)
                    )
                )
                task_ids = select(AITask.id).where(AITask.organization_id == organization_id)
                await session.execute(
                    delete(RequirementAnalysis).where(
                        RequirementAnalysis.requirement_document_id == document_id
                    )
                )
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
                    delete(PromptVersion).where(PromptVersion.organization_id == organization_id)
                )
                await session.execute(
                    delete(PromptTemplate).where(PromptTemplate.organization_id == organization_id)
                )
                await session.execute(
                    delete(AIModelConfig).where(AIModelConfig.organization_id == organization_id)
                )
                await session.execute(
                    delete(AIProviderConfig).where(
                        AIProviderConfig.organization_id == organization_id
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
                await session.execute(text("ALTER TABLE requirement_analyses ENABLE TRIGGER USER"))
                await session.execute(text("ALTER TABLE ai_task_events ENABLE TRIGGER USER"))
                await session.execute(text("ALTER TABLE prompt_versions ENABLE TRIGGER USER"))
                await session.execute(
                    text("ALTER TABLE requirement_document_versions ENABLE TRIGGER USER")
                )
                await session.execute(text("ALTER TABLE requirement_questions ENABLE TRIGGER USER"))
                await session.execute(
                    text("ALTER TABLE requirement_analysis_modules ENABLE TRIGGER USER")
                )
                await session.execute(
                    text("ALTER TABLE question_resolution_events ENABLE TRIGGER USER")
                )
            if project is not None:
                await session.execute(delete(Project).where(Project.id == project.id))
            await session.execute(delete(Membership).where(Membership.user_id == user.id))
            await session.execute(delete(Organization).where(Organization.slug.like("pr04-%")))
            await session.execute(delete(User).where(User.id == user.id))
            await session.commit()
        await engine.dispose()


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
    linked_analysis_task_id = None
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

                analysis_response = await client.post(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/versions/{version_id}/analyses",
                    headers=headers,
                    json={
                        "analysis_result": {"summary": "Refund workflow"},
                        "questions": [
                            {
                                "question_key": "Q-API-01",
                                "question_text": "Can a refund be submitted twice?",
                            }
                        ],
                    },
                )
                assert analysis_response.status_code == 201
                analysis_id = analysis_response.json()["data"]["id"]
                assert analysis_response.json()["data"]["modules"][0]["module_key"] == "OTHER"
                analysis_list = await client.get(
                    f"/api/v1/projects/{project_id}/requirement-documents/{document_id}/analyses",
                    headers=headers,
                )
                assert analysis_list.status_code == 200
                assert analysis_list.json()["data"][0]["modules"][0]["module_key"] == "OTHER"
                detail = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}",
                    headers=headers,
                )
                assert detail.status_code == 200
                assert detail.json()["data"]["revision_no"] == 1
                analysis_modules = detail.json()["data"]["modules"]
                assert len(analysis_modules) == 1
                assert analysis_modules[0]["module_key"] == "OTHER"
                assert analysis_modules[0]["module_name"] == "其他模块"
                assert (
                    detail.json()["data"]["analysis_result"]["modules"][0]["module_id"]
                    == analysis_modules[0]["module_id"]
                )
                other_module_id = analysis_modules[0]["module_id"]

                questions = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions",
                    headers=headers,
                )
                assert questions.status_code == 200
                question = questions.json()["data"][0]
                assert question["current_status"] == "pending"
                assert question["module_id"] == other_module_id
                assert question["module_name"] == "其他模块"

                client_module_override = await client.post(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions/{question['id']}/resolution-events",
                    headers=headers,
                    json={
                        "action": "resolved",
                        "resolution_text": "A client must not choose module ownership.",
                        "module_id": str(other_module_id),
                        "expected_clarification_revision": 0,
                    },
                )
                assert client_module_override.status_code == 422

                event_response = await client.post(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions/{question['id']}/resolution-events",
                    headers=headers,
                    json={
                        "action": "resolved",
                        "resolution_text": "A business request key enforces idempotency.",
                        "expected_clarification_revision": 0,
                    },
                )
                assert event_response.status_code == 201
                assert event_response.json()["data"]["revision_no"] == 1
                assert event_response.json()["data"]["module_id"] == other_module_id
                assert event_response.json()["data"]["module_name"] == "其他模块"

                stale = await client.post(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions/{question['id']}/resolution-events",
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
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions/{question['id']}/events",
                    headers=headers,
                )
                assert history.status_code == 200
                assert len(history.json()["data"]) == 1
                assert history.json()["data"][0]["module_id"] == other_module_id
                assert history.json()["data"][0]["module_name"] == "其他模块"

                reopened = await client.post(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions/{question['id']}/resolution-events",
                    headers=headers,
                    json={
                        "action": "reopened",
                        "comment": "Needs another business confirmation.",
                        "expected_clarification_revision": 1,
                    },
                )
                assert reopened.status_code == 201
                refreshed = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions",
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
                    linked_analysis_task = await AITaskService(session).create_task(
                        organization_id=org.id,
                        project_id=project_id,
                        actor_user_id=user.id,
                        task_type="requirement_analysis",
                        idempotency_key=f"linked-analysis-task-{uuid4().hex}",
                        endpoint_key="tests.linked_requirement_analysis",
                        request_hash="1" * 64,
                        business_type="requirement_analysis",
                        business_id=UUID(analysis_id),
                        model_config_id=model.id,
                        prompt_version_id=prompt.id,
                        execution_snapshot={"analysis_id": analysis_id},
                    )
                    linked_analysis = await session.get(RequirementAnalysis, UUID(analysis_id))
                    assert linked_analysis is not None
                    linked_analysis.ai_task_id = linked_analysis_task.id
                    await session.commit()
                    linked_analysis_task_id = linked_analysis_task.id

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

                linked_task_response = await client.get(
                    f"/api/v1/projects/{project_id}/tasks/{linked_analysis_task_id}",
                    headers=headers,
                )
                assert linked_task_response.status_code == 200
                linked_resource = linked_task_response.json()["data"]["result_resource"]
                assert linked_resource == {
                    "type": "requirement_analysis",
                    "id": analysis_id,
                    "href": (
                        f"/requirements?projectId={project_id}"
                        f"&documentId={document_id}"
                        f"&versionId={version_id}"
                        f"&analysisId={analysis_id}"
                    ),
                }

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
                    "requirement_analysis_modules",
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
                    delete(RequirementAnalysisModule).where(
                        RequirementAnalysisModule.analysis_id.in_(analysis_ids)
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
                    "requirement_analysis_modules",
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
