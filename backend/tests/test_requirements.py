import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from fastapi import HTTPException
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError

from app.core.config import Settings
from app.identity.models import Membership, Organization, Role, User, UserSession
from app.identity.service import hash_password
from app.infrastructure.db.session import create_engine, create_session_factory
from app.projects.models import Project
from app.requirements.models import (
    QuestionResolutionEvent,
    RequirementAnalysis,
    RequirementDocument,
    RequirementDocumentVersion,
    RequirementQuestion,
)
from app.requirements.service import RequirementService
from app.main import create_app


def _settings() -> Settings:
    return Settings(
        app_env="test",
        database_url="postgresql+asyncpg://gametest:gametest@localhost:5432/gametest_ai",
        auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
    )


@pytest.mark.asyncio
async def test_requirement_versions_analysis_isolation_and_append_only_clarification() -> None:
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
            result = {"summary": "Refund flow"}
            questions = [
                {"question_key": "Q-01", "question_text": "Can a refund be submitted twice?"}
            ]
            analysis_a = await service.create_analysis(
                organization_id,
                project_id,
                document.id,
                version.id,
                user_id,
                analysis_result=result,
                questions=questions,
                analysis_schema_version="1.0",
            )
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
                document.id,
                version.id,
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
                await session.execute(text("ALTER TABLE requirement_analyses ENABLE TRIGGER USER"))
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
async def test_requirement_api_document_analysis_and_clarification_flow() -> None:
    settings = _settings()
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
            owner_role = (
                await session.execute(
                    select(Role).where(
                        Role.code == "owner", Role.organization_id.is_(None)
                    )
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
            organization_id = org.id
            project_id = project.id
            user_id = user.id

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
                headers = {
                    "Authorization": f"Bearer {login.json()['data']['access_token']}"
                }
                document_response = await client.post(
                    f"/api/v1/projects/{project_id}/requirement-documents",
                    headers=headers,
                    json={"title": "Refund API requirements"},
                )
                assert document_response.status_code == 201
                document_id = document_response.json()["data"]["id"]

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
            if project_id is not None:
                await session.execute(delete(Project).where(Project.id == project_id))
            await session.execute(delete(UserSession).where(UserSession.user_id == user.id))
            await session.execute(delete(Membership).where(Membership.user_id == user.id))
            await session.execute(delete(Organization).where(Organization.id == org.id))
            await session.execute(delete(User).where(User.id == user.id))
            await session.commit()
        await engine.dispose()

