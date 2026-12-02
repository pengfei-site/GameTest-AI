import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.files.models import StoredFile
from app.projects.models import Project
from app.requirements.models import (
    QuestionResolutionEvent,
    RequirementAnalysis,
    RequirementDocument,
    RequirementDocumentVersion,
    RequirementQuestion,
)


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _canonical_sha256(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class RequirementService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _project(self, organization_id: UUID, project_id: UUID) -> Project:
        result = await self.session.execute(
            select(Project).where(
                Project.id == project_id,
                Project.organization_id == organization_id,
                Project.deleted_at.is_(None),
                Project.status == "active",
            )
        )
        project = result.scalar_one_or_none()
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        return project

    async def create_document(
        self,
        organization_id: UUID,
        project_id: UUID,
        actor_user_id: UUID,
        *,
        title: str,
        description: str | None,
    ) -> RequirementDocument:
        await self._project(organization_id, project_id)
        document = RequirementDocument(
            organization_id=organization_id,
            project_id=project_id,
            created_by=actor_user_id,
            title=title.strip(),
            description=description.strip() if description else None,
        )
        self.session.add(document)
        await self.session.commit()
        await self.session.refresh(document)
        return document

    async def list_documents(
        self, organization_id: UUID, project_id: UUID
    ) -> list[RequirementDocument]:
        await self._project(organization_id, project_id)
        result = await self.session.execute(
            select(RequirementDocument)
            .where(
                RequirementDocument.organization_id == organization_id,
                RequirementDocument.project_id == project_id,
                RequirementDocument.deleted_at.is_(None),
            )
            .order_by(RequirementDocument.created_at.desc(), RequirementDocument.id)
        )
        return list(result.scalars())

    async def get_document(
        self, organization_id: UUID, project_id: UUID, document_id: UUID
    ) -> RequirementDocument:
        result = await self.session.execute(
            select(RequirementDocument).where(
                RequirementDocument.id == document_id,
                RequirementDocument.organization_id == organization_id,
                RequirementDocument.project_id == project_id,
                RequirementDocument.deleted_at.is_(None),
            )
        )
        document = result.scalar_one_or_none()
        if document is None:
            raise HTTPException(status_code=404, detail="Requirement document not found")
        return document

    async def create_version(
        self,
        organization_id: UUID,
        project_id: UUID,
        document_id: UUID,
        actor_user_id: UUID,
        *,
        extracted_text: str,
        stored_file_id: UUID | None,
        original_filename: str | None,
        content_type: str | None,
        parser_name: str | None,
        parser_version: str | None,
        parse_metadata: dict[str, object],
    ) -> RequirementDocumentVersion:
        document = await self.get_document(organization_id, project_id, document_id)
        if stored_file_id is not None:
            file_result = await self.session.execute(
                select(StoredFile).where(
                    StoredFile.id == stored_file_id,
                    StoredFile.organization_id == organization_id,
                    StoredFile.project_id == project_id,
                    StoredFile.status == "available",
                    StoredFile.deleted_at.is_(None),
                )
            )
            if file_result.scalar_one_or_none() is None:
                raise HTTPException(status_code=404, detail="Stored file not found")
        locked = await self.session.execute(
            select(RequirementDocument)
            .where(RequirementDocument.id == document.id)
            .with_for_update()
        )
        locked.scalar_one()
        next_no = await self.session.scalar(
            select(func.coalesce(func.max(RequirementDocumentVersion.version_no), 0) + 1).where(
                RequirementDocumentVersion.requirement_document_id == document_id
            )
        )
        version = RequirementDocumentVersion(
            organization_id=organization_id,
            project_id=project_id,
            requirement_document_id=document_id,
            version_no=int(next_no or 1),
            stored_file_id=stored_file_id,
            original_filename=original_filename,
            content_type=content_type,
            extracted_text=extracted_text,
            content_sha256=_sha256(extracted_text),
            parser_name=parser_name,
            parser_version=parser_version,
            parse_metadata=parse_metadata,
            parse_status="succeeded",
            created_by=actor_user_id,
        )
        self.session.add(version)
        await self.session.commit()
        await self.session.refresh(version)
        return version

    async def list_versions(
        self, organization_id: UUID, project_id: UUID, document_id: UUID
    ) -> list[RequirementDocumentVersion]:
        await self.get_document(organization_id, project_id, document_id)
        result = await self.session.execute(
            select(RequirementDocumentVersion)
            .where(
                RequirementDocumentVersion.requirement_document_id == document_id,
                RequirementDocumentVersion.organization_id == organization_id,
                RequirementDocumentVersion.project_id == project_id,
            )
            .order_by(RequirementDocumentVersion.version_no.desc())
        )
        return list(result.scalars())

    async def create_analysis(
        self,
        organization_id: UUID,
        project_id: UUID,
        document_id: UUID,
        version_id: UUID,
        actor_user_id: UUID,
        *,
        analysis_result: dict[str, object],
        questions: list[dict[str, str]],
        analysis_schema_version: str,
    ) -> RequirementAnalysis:
        version_result = await self.session.execute(
            select(RequirementDocumentVersion)
            .where(
                RequirementDocumentVersion.id == version_id,
                RequirementDocumentVersion.requirement_document_id == document_id,
                RequirementDocumentVersion.organization_id == organization_id,
                RequirementDocumentVersion.project_id == project_id,
                RequirementDocumentVersion.parse_status == "succeeded",
            )
            .with_for_update()
        )
        version = version_result.scalar_one_or_none()
        if version is None:
            raise HTTPException(status_code=404, detail="Parsed requirement version not found")
        previous = await self.session.execute(
            select(RequirementAnalysis)
            .where(
                RequirementAnalysis.document_version_id == version_id,
                RequirementAnalysis.is_current.is_(True),
            )
            .with_for_update()
        )
        for old in previous.scalars():
            old.is_current = False
        await self.session.flush()
        revision = await self.session.scalar(
            select(func.coalesce(func.max(RequirementAnalysis.revision_no), 0) + 1).where(
                RequirementAnalysis.document_version_id == version_id
            )
        )
        analysis = RequirementAnalysis(
            organization_id=organization_id,
            project_id=project_id,
            requirement_document_id=document_id,
            document_version_id=version_id,
            revision_no=int(revision or 1),
            is_current=True,
            status="succeeded",
            analysis_schema_version=analysis_schema_version,
            analysis_result=analysis_result,
            analysis_sha256=_canonical_sha256(analysis_result),
            source_content_sha256=version.content_sha256,
            created_by=actor_user_id,
            finished_at=datetime.now(UTC),
        )
        self.session.add(analysis)
        await self.session.flush()
        seen_keys: set[str] = set()
        for index, item in enumerate(questions, start=1):
            key = item.get("question_key") or f"Q-{index:03d}"
            if key in seen_keys:
                raise HTTPException(
                    status_code=422, detail="Question keys must be unique within an analysis"
                )
            seen_keys.add(key)
            question_text = item["question_text"].strip()
            self.session.add(
                RequirementQuestion(
                    organization_id=organization_id,
                    project_id=project_id,
                    analysis_id=analysis.id,
                    question_no=index,
                    question_key=key,
                    question_text=question_text,
                    source_text=item.get("source_text"),
                    question_fingerprint=_sha256(question_text),
                )
            )
        await self.session.commit()
        await self.session.refresh(analysis)
        return analysis

    async def get_analysis(
        self, organization_id: UUID, project_id: UUID, analysis_id: UUID
    ) -> RequirementAnalysis:
        result = await self.session.execute(
            select(RequirementAnalysis).where(
                RequirementAnalysis.id == analysis_id,
                RequirementAnalysis.organization_id == organization_id,
                RequirementAnalysis.project_id == project_id,
            )
        )
        analysis = result.scalar_one_or_none()
        if analysis is None:
            raise HTTPException(status_code=404, detail="Requirement analysis not found")
        return analysis

    async def list_analyses(
        self, organization_id: UUID, project_id: UUID, document_id: UUID
    ) -> list[RequirementAnalysis]:
        await self.get_document(organization_id, project_id, document_id)
        result = await self.session.execute(
            select(RequirementAnalysis)
            .where(
                RequirementAnalysis.requirement_document_id == document_id,
                RequirementAnalysis.organization_id == organization_id,
                RequirementAnalysis.project_id == project_id,
            )
            .order_by(RequirementAnalysis.revision_no.desc())
        )
        return list(result.scalars())

    async def list_questions(
        self, organization_id: UUID, project_id: UUID, analysis_id: UUID
    ) -> list[dict[str, object]]:
        await self.get_analysis(organization_id, project_id, analysis_id)
        result = await self.session.execute(
            select(RequirementQuestion)
            .where(
                RequirementQuestion.analysis_id == analysis_id,
                RequirementQuestion.organization_id == organization_id,
                RequirementQuestion.project_id == project_id,
            )
            .order_by(RequirementQuestion.question_no)
        )
        questions = list(result.scalars())
        events = await self.session.execute(
            select(QuestionResolutionEvent)
            .where(QuestionResolutionEvent.analysis_id == analysis_id)
            .order_by(QuestionResolutionEvent.revision_no)
        )
        latest: dict[UUID, QuestionResolutionEvent] = {}
        for event in events.scalars():
            latest[event.question_id] = event
        return [
            {
                "id": q.id,
                "analysis_id": q.analysis_id,
                "question_no": q.question_no,
                "question_key": q.question_key,
                "question_text": q.question_text,
                "source_text": q.source_text,
                "current_status": "pending"
                if latest.get(q.id) is None or latest[q.id].action == "reopened"
                else "confirmed",
                "latest_event": latest.get(q.id),
            }
            for q in questions
        ]

    async def list_events(
        self, organization_id: UUID, project_id: UUID, analysis_id: UUID, question_id: UUID
    ) -> list[QuestionResolutionEvent]:
        await self.get_analysis(organization_id, project_id, analysis_id)
        result = await self.session.execute(
            select(RequirementQuestion.id).where(
                RequirementQuestion.id == question_id,
                RequirementQuestion.analysis_id == analysis_id,
                RequirementQuestion.organization_id == organization_id,
                RequirementQuestion.project_id == project_id,
            )
        )
        if result.scalar_one_or_none() is None:
            raise HTTPException(status_code=404, detail="Requirement question not found")
        rows = await self.session.execute(
            select(QuestionResolutionEvent)
            .where(
                QuestionResolutionEvent.question_id == question_id,
                QuestionResolutionEvent.analysis_id == analysis_id,
            )
            .order_by(QuestionResolutionEvent.revision_no)
        )
        return list(rows.scalars())

    async def append_resolution_event(
        self,
        organization_id: UUID,
        project_id: UUID,
        analysis_id: UUID,
        question_id: UUID,
        actor_user_id: UUID,
        *,
        action: str,
        resolution_text: str | None,
        comment: str | None,
        expected_clarification_revision: int,
    ) -> QuestionResolutionEvent:
        analysis_result = await self.session.execute(
            select(RequirementAnalysis)
            .where(
                RequirementAnalysis.id == analysis_id,
                RequirementAnalysis.organization_id == organization_id,
                RequirementAnalysis.project_id == project_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        analysis = analysis_result.scalar_one_or_none()
        if analysis is None:
            raise HTTPException(status_code=404, detail="Requirement analysis not found")
        if analysis.status != "succeeded":
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "ANALYSIS_NOT_READY",
                    "message": "Analysis is not ready for clarification",
                },
            )
        if analysis.clarification_revision != expected_clarification_revision:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CLARIFICATION_REVISION_CONFLICT",
                    "message": "Clarification revision changed; refresh and retry",
                },
            )
        question_result = await self.session.execute(
            select(RequirementQuestion).where(
                RequirementQuestion.id == question_id,
                RequirementQuestion.analysis_id == analysis_id,
                RequirementQuestion.organization_id == organization_id,
                RequirementQuestion.project_id == project_id,
            )
        )
        question = question_result.scalar_one_or_none()
        if question is None:
            raise HTTPException(status_code=404, detail="Requirement question not found")
        latest_result = await self.session.execute(
            select(QuestionResolutionEvent)
            .where(QuestionResolutionEvent.question_id == question_id)
            .order_by(QuestionResolutionEvent.revision_no.desc())
            .limit(1)
        )
        latest = latest_result.scalar_one_or_none()
        current_status = "pending" if latest is None or latest.action == "reopened" else "confirmed"
        if action == "resolved" and current_status != "pending":
            raise HTTPException(
                status_code=409, detail="Question is already confirmed; use revised"
            )
        if action == "revised" and current_status != "confirmed":
            raise HTTPException(status_code=409, detail="Only a confirmed question can be revised")
        if action == "reopened" and current_status != "confirmed":
            raise HTTPException(status_code=409, detail="Only a confirmed question can be reopened")
        if action not in {"resolved", "revised", "reopened"}:
            raise HTTPException(status_code=422, detail="Unsupported clarification event action")
        if action in {"resolved", "revised"} and not (resolution_text and resolution_text.strip()):
            raise HTTPException(status_code=422, detail="Resolution text is required")
        event = QuestionResolutionEvent(
            organization_id=organization_id,
            project_id=project_id,
            analysis_id=analysis_id,
            question_id=question_id,
            revision_no=analysis.clarification_revision + 1,
            action=action,
            resolution_text=resolution_text.strip() if resolution_text else None,
            comment=comment.strip() if comment else None,
            actor_user_id=actor_user_id,
        )
        analysis.clarification_revision += 1
        self.session.add(event)
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CLARIFICATION_REVISION_CONFLICT",
                    "message": "Clarification revision changed; refresh and retry",
                },
            ) from exc
        await self.session.refresh(event)
        return event
