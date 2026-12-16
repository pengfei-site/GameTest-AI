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
    AIModelExecutionService,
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
from app.ai_platform.provider_adapters import ProviderCompletion, ProviderExecutionError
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
from app.requirements.prompt_v2 import (
    PROMPT_VARIABLES_SCHEMA_V2,
    SYSTEM_PROMPT_V2,
    USER_PROMPT_TEMPLATE_V2,
    prompt_output_schema_v2,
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
                {"question_key": "Q-01", "question_text": "Can a refund be submitted twice?"},
                {
                    "question_key": "Q-02",
                    "question_text": "How should duplicate requests be reported?",
                },
            ]
            analysis_a = await service.create_analysis(
                organization_id,
                project_id,
                document_id,
                version_id,
                user_id,
                analysis_result=result,
                questions=questions,
                analysis_schema_version="1.0",
            )
            analysis_questions = await service.list_questions(
                organization_id, project_id, analysis_a.id
            )
            question_a_id = analysis_questions[0]["id"]
            question_b_id = analysis_questions[1]["id"]
            event = await service.append_resolution_event(
                organization_id,
                project_id,
                analysis_a.id,
                question_a_id,
                user_id,
                action="resolved",
                resolution_text="Idempotency key prevents duplicate refunds.",
                comment=None,
                expected_clarification_revision=0,
            )
            assert event.revision_no == 1

            event_b = await service.append_resolution_event(
                organization_id,
                project_id,
                analysis_a.id,
                question_b_id,
                user_id,
                action="resolved",
                resolution_text="Duplicate requests return the original result.",
                comment=None,
                expected_clarification_revision=0,
            )
            assert event_b.revision_no == 1
            question_revisions = await service.list_questions(
                organization_id, project_id, analysis_a.id
            )
            assert [item["clarification_revision"] for item in question_revisions] == [1, 1]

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
            final_question_revisions = await service.list_questions(
                organization_id, project_id, analysis_a.id
            )
            assert [item["clarification_revision"] for item in final_question_revisions] == [3, 1]
            analysis_revision_epoch = await session.scalar(
                select(RequirementAnalysis.clarification_revision).where(
                    RequirementAnalysis.id == analysis_a.id
                )
            )
            assert analysis_revision_epoch == 4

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
                analysis_schema_version="1.0",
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
            prompt_template_id = template.id

            queued_analysis, queued_task = await RequirementService(session).create_analysis_task(
                organization_id,
                project_id,
                document_id,
                version_id,
                user_id,
                model_config_id=model.id,
                prompt_version_id=prompt.id,
                idempotency_key="analysis-request-001",
                analysis_schema_version="1.0",
            )
            assert queued_analysis.status == "queued"
            assert queued_analysis.analysis_contract_version is None
            assert queued_analysis.analysis_result is None
            assert queued_analysis.ai_task_id == queued_task.id
            assert queued_task.status == "queued"
            assert queued_task.business_id == queued_analysis.id
            assert queued_task.execution_snapshot["document_version_id"] == str(version_id)
            assert queued_task.execution_snapshot["analysis_contract_version"] is None
            assert queued_task.execution_snapshot["analysis_schema_version"] == "1.0"
            assert queued_task.execution_snapshot["prompt_version_id"] == str(prompt.id)
            assert "credential_secret_ref" not in queued_task.execution_snapshot
            queued_analysis_id = queued_analysis.id
            queued_task_id = queued_task.id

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
                analysis_schema_version="1.0",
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
                        analysis_schema_version="1.0",
                    )
                    return str(analysis_item.id), str(task_item.id)

            concurrent_results = await asyncio.gather(
                create_concurrent_analysis(), create_concurrent_analysis()
            )
            assert concurrent_results[0] == concurrent_results[1]

            async def create_distinct_concurrent_analysis(key: str) -> tuple[int, str]:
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
                        idempotency_key=key,
                        analysis_schema_version="1.0",
                    )
                    return analysis_item.revision_no, str(analysis_item.id)

            distinct_results = await asyncio.gather(
                create_distinct_concurrent_analysis("analysis-request-concurrent-002"),
                create_distinct_concurrent_analysis("analysis-request-concurrent-003"),
            )
            assert sorted(item[0] for item in distinct_results) == [2, 3]
            assert len({item[1] for item in distinct_results}) == 2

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
                    analysis_schema_version="2.0",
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
        assert (
            await analysis_worker.finish_attempt(
                attempt_id,
                outcome="succeeded",
                result={
                    "analysis_result": {"summary": "Refunds must be idempotent"},
                    "questions": [
                        {
                            "question_key": "Q-AI-01",
                            "question_text": "What happens when a refund times out?",
                            "source_text": "Refund timeout handling",
                            "question_type": "missing_information",
                            "related_rule_ids": ["R001"],
                            "impact": "high",
                            "suggested_resolution": "Define retry and final-state behavior.",
                        }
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
            assert completed.analysis_result == {"summary": "Refunds must be idempotent"}
            assert completed.analysis_sha256 is not None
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
            assert len(questions) == 1
            assert questions[0]["question_key"] == "Q-AI-01"
            assert questions[0]["question_type"] == "missing_information"
            assert questions[0]["related_rule_ids"] == ["R001"]
            assert questions[0]["impact"] == "high"
            assert questions[0]["suggested_resolution"] == "Define retry and final-state behavior."
            assert questions[0]["current_status"] == "pending"

        # G3: V2 must use the exact immutable prompt contract, then survive the
        # real task/worker/ResultWriter/PostgreSQL/service read path.
        async with factory() as session:
            with pytest.raises(HTTPException) as prompt_mismatch:
                await RequirementService(session).create_analysis_task(
                    organization_id,
                    project_id,
                    document_id,
                    version_id,
                    user_id,
                    model_config_id=model_config_id,
                    prompt_version_id=prompt_version_id,
                    idempotency_key="analysis-v2-wrong-prompt",
                    analysis_schema_version="2.0",
                )
            assert prompt_mismatch.value.status_code == 422
            await session.rollback()

            v2_prompt = PromptVersion(
                organization_id=organization_id,
                prompt_template_id=prompt_template_id,
                version_no=2,
                template_text=USER_PROMPT_TEMPLATE_V2,
                variables_schema=PROMPT_VARIABLES_SCHEMA_V2,
                output_schema=prompt_output_schema_v2(),
                created_by=user_id,
            )
            session.add(v2_prompt)
            await session.flush()
            v2_analysis, v2_task = await RequirementService(session).create_analysis_task(
                organization_id,
                project_id,
                document_id,
                version_id,
                user_id,
                model_config_id=model_config_id,
                prompt_version_id=v2_prompt.id,
                idempotency_key="analysis-v2-valid-prompt",
                analysis_schema_version="2.0",
            )
            assert v2_analysis.analysis_contract_version is None
            assert v2_analysis.analysis_schema_version == "2.0"
            assert v2_task.execution_snapshot["analysis_contract_version"] is None
            assert v2_task.execution_snapshot["analysis_schema_version"] == "2.0"
            assert v2_task.execution_snapshot["prompt_text"] == USER_PROMPT_TEMPLATE_V2
            assert v2_task.execution_snapshot["system_prompt_version"] == "2"
            assert v2_task.execution_snapshot["system_prompt_text"] == SYSTEM_PROMPT_V2
            v2_analysis_id = v2_analysis.id
            v2_task_id = v2_task.id
            v2_snapshot = dict(v2_task.execution_snapshot)

        v2_model_payload = {
            "analysis_result": {
                "module": "Refund",
                "summary": "Refund may be retried.",
                "business_rules": [
                    {
                        "status": "confirmed",
                        "rule_id": "R001",
                        "rule_text": "Refund may be retried.",
                        "source_text": "Refund may be retried.",
                    }
                ],
                "preconditions": [],
                "states": [],
                "numeric_constraints": [],
                "exception_cases": [],
                "non_functional_requirements": [],
                "design_intents": [],
                "design_risks": [],
                "analysis_warnings": [],
            },
            "questions": [
                {
                    "question_id": "Q001",
                    "question_text": "What is the retry limit?",
                    "question_type": "missing_information",
                    "related_rule_ids": ["R001"],
                    "source_text": "",
                    "impact": "medium",
                    "suggested_resolution": "Define the retry limit.",
                }
            ],
        }

        async def fake_complete_snapshot(
            _service: AIModelExecutionService,
            *,
            organization_id: object,
            execution_snapshot: dict[str, object],
            messages: list[dict[str, object]],
        ) -> ProviderCompletion:
            assert execution_snapshot["analysis_schema_version"] == "2.0"
            assert messages[0]["content"] == SYSTEM_PROMPT_V2
            assert "Refund may be retried." in str(messages[1]["content"])
            return ProviderCompletion(
                content=json.dumps(v2_model_payload, ensure_ascii=False),
                usage={"total_tokens": 24},
                request_id="g3-v2-integration",
                finish_reason="stop",
            )

        broken_v2_snapshot = dict(v2_snapshot)
        broken_v2_snapshot.pop("system_prompt_text")
        with pytest.raises(ProviderExecutionError, match="system prompt snapshot"):
            await RequirementAnalysisTaskExecutor(
                factory,
                object(),  # type: ignore[arg-type]
            ).execute(
                organization_id=organization_id,
                execution_snapshot=broken_v2_snapshot,
            )

        monkeypatch.setattr(AIModelExecutionService, "complete_snapshot", fake_complete_snapshot)
        v2_result = await RequirementAnalysisTaskExecutor(
            factory,
            object(),  # type: ignore[arg-type]
        ).execute(
            organization_id=organization_id,
            execution_snapshot=v2_snapshot,
        )
        assert v2_result["analysis_schema_version"] == "2.0"

        v2_claimed = await analysis_worker.claim_one(task_id=v2_task_id)
        assert v2_claimed is not None
        v2_claimed_task_id, v2_attempt_id = v2_claimed
        assert v2_claimed_task_id == v2_task_id
        assert (
            await analysis_worker.finish_attempt(
                v2_attempt_id,
                outcome="succeeded",
                result=v2_result,
            )
            == "succeeded"
        )

        async with factory() as session:
            completed_v2 = await session.get(RequirementAnalysis, v2_analysis_id)
            assert completed_v2 is not None
            assert completed_v2.status == "succeeded"
            assert completed_v2.analysis_schema_version == "2.0"
            assert completed_v2.analysis_result == v2_model_payload["analysis_result"]
            persisted_v2_questions = await RequirementService(session).list_questions(
                organization_id, project_id, v2_analysis_id
            )
            assert len(persisted_v2_questions) == 1
            assert persisted_v2_questions[0]["question_key"] == "Q001"
            assert persisted_v2_questions[0]["question_type"] == "missing_information"
            assert persisted_v2_questions[0]["related_rule_ids"] == ["R001"]
            assert persisted_v2_questions[0]["source_text"] == ""
            assert persisted_v2_questions[0]["impact"] == "medium"
            assert persisted_v2_questions[0]["suggested_resolution"] == "Define the retry limit."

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
                analysis_schema_version="1.0",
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
                            },
                            {
                                "question_key": "Q-API-02",
                                "question_text": "How should a duplicate refund be reported?",
                            },
                        ],
                    },
                )
                assert analysis_response.status_code == 201
                analysis_id = analysis_response.json()["data"]["id"]
                detail = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}",
                    headers=headers,
                )
                assert detail.status_code == 200
                assert detail.json()["data"]["revision_no"] == 1

                questions = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions",
                    headers=headers,
                )
                assert questions.status_code == 200
                question = questions.json()["data"][0]
                assert question["current_status"] == "pending"

                v2_api_analysis = await client.post(
                    (
                        f"/api/v1/projects/{project_id}/requirement-documents/"
                        f"{document_id}/versions/{uploaded_data['id']}/analyses"
                    ),
                    headers=headers,
                    json={
                        "analysis_schema_version": "2.0",
                        "analysis_result": {
                            "module": "Refund",
                            "summary": "Refund requests must be idempotent.",
                            "business_rules": [
                                {
                                    "status": "confirmed",
                                    "rule_id": "R001",
                                    "rule_text": "Refund requests must be idempotent.",
                                    "source_text": "Refund requests must be idempotent.",
                                }
                            ],
                            "preconditions": [],
                            "states": [],
                            "numeric_constraints": [],
                            "exception_cases": [],
                            "non_functional_requirements": [],
                            "design_intents": [],
                            "design_risks": [],
                            "analysis_warnings": [],
                        },
                        "questions": [
                            {
                                "question_id": "Q001",
                                "question_text": "How should duplicate refund requests be handled?",
                                "question_type": "missing_information",
                                "related_rule_ids": ["R001"],
                                "source_text": "Refund requests must be idempotent.",
                                "impact": "medium",
                                "suggested_resolution": "Specify the duplicate request response.",
                            }
                        ],
                    },
                )
                assert v2_api_analysis.status_code == 201
                v2_api_analysis_id = v2_api_analysis.json()["data"]["id"]
                v2_detail = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{v2_api_analysis_id}",
                    headers=headers,
                )
                assert v2_detail.status_code == 200
                assert v2_detail.json()["data"]["analysis_schema_version"] == "2.0"
                assert "clarification_revision" not in v2_detail.json()["data"]
                v2_questions = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{v2_api_analysis_id}/questions",
                    headers=headers,
                )
                assert v2_questions.status_code == 200
                v2_question = v2_questions.json()["data"][0]
                assert v2_question["question_id"] == "Q001"
                assert v2_question["question_type"] == "missing_information"
                assert v2_question["related_rule_ids"] == ["R001"]
                assert v2_question["source_text"] == "Refund requests must be idempotent."
                assert v2_question["impact"] == "medium"
                assert (
                    v2_question["suggested_resolution"] == "Specify the duplicate request response."
                )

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
                # contract gate as asynchronous task creation. The existing
                # V2 analysis must remain current and no V1 row may be added.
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
                    assert [str(item) for item in analyses_after_block] == [v2_api_analysis_id]
                    assert current_after_block is not None
                    assert str(current_after_block.id) == v2_api_analysis_id
                    assert current_after_block.analysis_schema_version == "2.0"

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

                ra1_event_response = await client.post(
                    (
                        f"/api/v1/projects/{project_id}/analyses/{ra1_analysis_id}/questions/"
                        f"{ra1_question_id}/resolution-events"
                    ),
                    headers=headers,
                    json={
                        "action": "resolved",
                        "resolution_text": "Use the configured business timezone.",
                        "expected_clarification_revision": 0,
                    },
                )
                assert ra1_event_response.status_code == 201, ra1_event_response.text
                ra1_history = await client.get(
                    (
                        f"/api/v1/projects/{project_id}/analyses/{ra1_analysis_id}/questions/"
                        f"{ra1_question_id}/events"
                    ),
                    headers=headers,
                )
                assert ra1_history.status_code == 200
                assert len(ra1_history.json()["data"]) == 1
                assert ra1_history.json()["data"][0]["question_id"] == ra1_question_id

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

                refreshed_questions = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions",
                    headers=headers,
                )
                first_question = refreshed_questions.json()["data"][0]
                second_question = refreshed_questions.json()["data"][1]
                assert first_question["clarification_revision"] == 1
                assert second_question["clarification_revision"] == 0
                second_question_event = await client.post(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions/"
                    f"{second_question['id']}/resolution-events",
                    headers=headers,
                    json={
                        "action": "resolved",
                        "resolution_text": "Duplicate requests return the original result.",
                        "expected_clarification_revision": 0,
                    },
                )
                assert second_question_event.status_code == 201
                assert second_question_event.json()["data"]["revision_no"] == 1
                latest_questions = await client.get(
                    f"/api/v1/projects/{project_id}/analyses/{analysis_id}/questions",
                    headers=headers,
                )
                assert [
                    item["clarification_revision"] for item in latest_questions.json()["data"]
                ] == [1, 1]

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
