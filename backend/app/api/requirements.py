from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.api.identity import AuthenticatedPrincipal, get_current_principal
from app.core.config import Settings, get_settings
from app.files.service import StoredFileService
from app.files.storage import LocalFilesystemStorage
from app.identity.service import IdentityRepository
from app.infrastructure.db.session import get_session
from app.projects.models import Project
from app.requirements.analysis_schema_v1 import RequirementAnalysisV1Payload
from app.requirements.models import (
    QuestionResolutionEvent,
    RequirementAnalysis,
    RequirementDocument,
    RequirementDocumentVersion,
)
from app.requirements.parser import parse_requirement_file
from app.requirements.service import RequirementService

router = APIRouter(tags=["Requirements"])


class DocumentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=240)
    description: str | None = None


class VersionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    extracted_text: str = Field(min_length=1)
    stored_file_id: UUID | None = None
    original_filename: str | None = Field(default=None, max_length=255)
    content_type: str | None = Field(default=None, max_length=160)
    parser_name: str | None = Field(default=None, max_length=80)
    parser_version: str | None = Field(default=None, max_length=80)
    parse_metadata: dict[str, object] = Field(default_factory=dict)


class QuestionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question_id: str | None = Field(default=None, max_length=100)
    question_key: str | None = Field(default=None, max_length=100)
    question_text: str = Field(min_length=1)
    source_text: str | None = None
    question_type: (
        Literal["ambiguity", "missing_information", "conflict", "unverifiable", "dependency"] | None
    ) = None
    related_rule_ids: list[str] = Field(default_factory=list)
    impact: Literal["high", "medium", "low", "unknown"] | None = None
    suggested_resolution: str | None = None


class AnalysisCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analysis_contract_version: str | None = Field(default=None, min_length=1, max_length=80)
    analysis_schema_version: str = Field(default="1.0", min_length=1, max_length=40)
    analysis_result: dict[str, object] | None = None
    questions: list[QuestionInput] = Field(default_factory=list)
    contract_payload: RequirementAnalysisV1Payload | None = None

    @model_validator(mode="after")
    def validate_contract_payload_pairing(self) -> "AnalysisCreateRequest":
        formal_v1 = self.analysis_contract_version == "requirement-analysis-1.0"
        if formal_v1:
            if self.analysis_schema_version != "1.0" or self.contract_payload is None:
                raise ValueError("Formal Requirement Analysis 1.0 requires its complete payload")
            if self.analysis_result is not None or self.questions:
                raise ValueError("Formal Requirement Analysis 1.0 must not mix legacy fields")
        elif self.contract_payload is not None:
            raise ValueError("contract_payload is only valid for formal Requirement Analysis 1.0")
        elif self.analysis_result is None:
            raise ValueError("analysis_result is required for legacy analysis requests")
        return self


class ProjectContextSourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source_id: str = Field(min_length=1, max_length=200)
    source_name: str = Field(min_length=1, max_length=240)
    source_version: str = Field(min_length=1, max_length=120)
    location: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1, max_length=100_000)


class AnalysisTaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_config_id: UUID
    prompt_version_id: UUID
    analysis_contract_version: str | None = Field(default=None, min_length=1, max_length=80)
    analysis_schema_version: str = Field(default="1.0", min_length=1, max_length=40)
    project_context_sources: list[ProjectContextSourceInput] = Field(
        default_factory=list, max_length=100
    )

    @model_validator(mode="after")
    def validate_context_source_ids(self) -> "AnalysisTaskCreateRequest":
        source_ids = [item.source_id for item in self.project_context_sources]
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("Project context source IDs must be unique")
        if self.analysis_contract_version != "requirement-analysis-1.0" and source_ids:
            raise ValueError(
                "Project context sources are only supported by formal Requirement Analysis 1.0"
            )
        return self


class ResolutionEventCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str = Field(pattern=r"^(resolved|revised|reopened)$")
    resolution_text: str | None = None
    comment: str | None = None
    expected_clarification_revision: int = Field(ge=0)


async def _project_scope(
    project_id: UUID, principal: AuthenticatedPrincipal, session: AsyncSession, permission: str
) -> UUID:
    result = await session.execute(
        select(Project.organization_id).where(
            Project.id == project_id,
            Project.deleted_at.is_(None),
            Project.status == "active",
        )
    )
    organization_id = result.scalar_one_or_none()
    if organization_id is None or not await IdentityRepository(session).has_permission(
        principal.user.id, organization_id, permission
    ):
        raise HTTPException(status_code=404, detail="Project not found")
    return organization_id


def _meta(request: Request) -> dict[str, object]:
    return {"request_id": getattr(request.state, "request_id", None)}


def _document(item: RequirementDocument) -> dict[str, object]:
    return {
        "id": item.id,
        "organization_id": item.organization_id,
        "project_id": item.project_id,
        "title": item.title,
        "description": item.description,
        "status": item.status,
        "created_by": item.created_by,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def _version(item: RequirementDocumentVersion) -> dict[str, object]:
    return {
        "id": item.id,
        "requirement_document_id": item.requirement_document_id,
        "version_no": item.version_no,
        "stored_file_id": item.stored_file_id,
        "original_filename": item.original_filename,
        "content_type": item.content_type,
        "extracted_text": item.extracted_text,
        "content_sha256": item.content_sha256,
        "parser_name": item.parser_name,
        "parser_version": item.parser_version,
        "parse_metadata": item.parse_metadata,
        "parse_status": item.parse_status,
        "created_at": item.created_at,
    }


def _analysis(item: RequirementAnalysis) -> dict[str, object]:
    return {
        "id": item.id,
        "requirement_document_id": item.requirement_document_id,
        "document_version_id": item.document_version_id,
        "revision_no": item.revision_no,
        "is_current": item.is_current,
        "status": item.status,
        "analysis_contract_version": item.analysis_contract_version,
        "analysis_schema_version": item.analysis_schema_version,
        "analysis_result": item.analysis_result,
        "analysis_sha256": item.analysis_sha256,
        "source_content_sha256": item.source_content_sha256,
        "created_at": item.created_at,
        "finished_at": item.finished_at,
    }


def _event(item: QuestionResolutionEvent) -> dict[str, object]:
    return {
        "id": item.id,
        "question_id": item.question_id,
        "analysis_id": item.analysis_id,
        "revision_no": item.revision_no,
        "action": item.action,
        "resolution_text": item.resolution_text,
        "comment": item.comment,
        "actor_user_id": item.actor_user_id,
        "created_at": item.created_at,
    }


@router.get("/projects/{project_id}/requirement-documents")
async def list_documents(
    project_id: Annotated[UUID, Path()],
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "requirement.read")
    items = await RequirementService(session).list_documents(organization_id, project_id)
    return {"data": [_document(x) for x in items], "meta": _meta(request)}


@router.get("/projects/{project_id}/requirement-documents/{document_id}")
async def get_document(
    project_id: UUID,
    document_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "requirement.read")
    item = await RequirementService(session).get_document(organization_id, project_id, document_id)
    return {"data": _document(item), "meta": _meta(request)}


@router.post("/projects/{project_id}/requirement-documents", status_code=201)
async def create_document(
    project_id: Annotated[UUID, Path()],
    payload: DocumentCreateRequest,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "requirement.create")
    item = await RequirementService(session).create_document(
        organization_id,
        project_id,
        principal.user.id,
        title=payload.title,
        description=payload.description,
    )
    return {"data": _document(item), "meta": _meta(request)}


@router.post("/projects/{project_id}/requirement-documents/{document_id}/versions", status_code=201)
async def create_version(
    project_id: UUID,
    document_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "requirement.update")
    request_content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()

    if request_content_type == "multipart/form-data":
        await RequirementService(session).get_document(organization_id, project_id, document_id)
        form = await request.form(max_files=1, max_fields=0)
        try:
            uploaded_file = form.get("file")
            if not isinstance(uploaded_file, StarletteUploadFile):
                raise HTTPException(status_code=422, detail="A requirement file is required")
            filename = uploaded_file.filename or ""
            content = await uploaded_file.read(25 * 1024 * 1024 + 1)
            parsed = parse_requirement_file(filename, uploaded_file.content_type, content)
        finally:
            await form.close()

        storage = LocalFilesystemStorage(settings.file_storage_local_root)
        stored = await StoredFileService(session, storage).upload(
            organization_id,
            principal.user.id,
            filename=filename,
            content_type=parsed.content_type,
            content=content,
            project_id=project_id,
        )
        stored_file_id = stored.id
        stored_filename = stored.original_filename
        try:
            item = await RequirementService(session).create_version(
                organization_id,
                project_id,
                document_id,
                principal.user.id,
                extracted_text=parsed.extracted_text,
                stored_file_id=stored_file_id,
                original_filename=stored_filename,
                content_type=parsed.content_type,
                parser_name=parsed.parser_name,
                parser_version=parsed.parser_version,
                parse_metadata=parsed.parse_metadata,
            )
        except BaseException:
            await session.rollback()
            try:
                persisted_version_id = await session.scalar(
                    select(RequirementDocumentVersion.id).where(
                        RequirementDocumentVersion.organization_id == organization_id,
                        RequirementDocumentVersion.project_id == project_id,
                        RequirementDocumentVersion.requirement_document_id == document_id,
                        RequirementDocumentVersion.stored_file_id == stored_file_id,
                    )
                )
            except Exception:
                # If commit outcome cannot be queried, keep the object rather than
                # risk deleting a file referenced by an already committed version.
                persisted_version_id = stored_file_id
            if persisted_version_id is None:
                await StoredFileService(session, storage).discard_upload(stored_file_id)
            raise
    elif request_content_type == "application/json" or request_content_type.endswith("+json"):
        try:
            payload = VersionCreateRequest.model_validate(await request.json())
        except (ValidationError, ValueError) as exc:
            raise HTTPException(
                status_code=422, detail="Invalid requirement version payload"
            ) from exc
        item = await RequirementService(session).create_version(
            organization_id,
            project_id,
            document_id,
            principal.user.id,
            extracted_text=payload.extracted_text,
            stored_file_id=payload.stored_file_id,
            original_filename=payload.original_filename,
            content_type=payload.content_type,
            parser_name=payload.parser_name,
            parser_version=payload.parser_version,
            parse_metadata=payload.parse_metadata,
        )
    else:
        raise HTTPException(status_code=415, detail="Use application/json or multipart/form-data")
    return {"data": _version(item), "meta": _meta(request)}


@router.get("/projects/{project_id}/requirement-documents/{document_id}/versions")
async def list_versions(
    project_id: UUID,
    document_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "requirement.read")
    items = await RequirementService(session).list_versions(
        organization_id, project_id, document_id
    )
    return {"data": [_version(x) for x in items], "meta": _meta(request)}


@router.get("/projects/{project_id}/requirement-documents/{document_id}/versions/{version_id}")
async def get_version(
    project_id: UUID,
    document_id: UUID,
    version_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "requirement.read")
    item = await RequirementService(session).get_version(
        organization_id, project_id, document_id, version_id
    )
    return {"data": _version(item), "meta": _meta(request)}


@router.post(
    "/projects/{project_id}/requirement-documents/{document_id}/versions/{version_id}/analyses",
    status_code=201,
)
async def create_analysis(
    project_id: UUID,
    document_id: UUID,
    version_id: UUID,
    payload: AnalysisCreateRequest,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "requirement.analyze")
    item = await RequirementService(session).create_analysis(
        organization_id,
        project_id,
        document_id,
        version_id,
        principal.user.id,
        analysis_result=payload.analysis_result or {},
        questions=[q.model_dump(exclude_none=True) for q in payload.questions],
        analysis_contract_version=payload.analysis_contract_version,
        analysis_schema_version=payload.analysis_schema_version,
        contract_payload=(
            payload.contract_payload.model_dump(mode="json")
            if payload.contract_payload is not None
            else None
        ),
    )
    return {"data": _analysis(item), "meta": _meta(request)}


@router.post(
    "/projects/{project_id}/requirement-documents/{document_id}/versions/{version_id}/analysis-tasks",
    status_code=202,
)
async def create_analysis_task(
    project_id: UUID,
    document_id: UUID,
    version_id: UUID,
    payload: AnalysisTaskCreateRequest,
    request: Request,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)],
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "requirement.analyze")
    analysis, task = await RequirementService(session).create_analysis_task(
        organization_id,
        project_id,
        document_id,
        version_id,
        principal.user.id,
        model_config_id=payload.model_config_id,
        prompt_version_id=payload.prompt_version_id,
        idempotency_key=idempotency_key,
        analysis_contract_version=payload.analysis_contract_version,
        analysis_schema_version=payload.analysis_schema_version,
        project_context_sources=[
            item.model_dump(mode="json") for item in payload.project_context_sources
        ],
    )
    return {
        "data": {
            "analysis": _analysis(analysis),
            "task": {
                "id": task.id,
                "task_type": task.task_type,
                "status": task.status,
                "business_type": task.business_type,
                "business_id": task.business_id,
                "created_at": task.created_at,
            },
        },
        "meta": _meta(request),
    }


@router.get("/projects/{project_id}/requirement-documents/{document_id}/analyses")
async def list_analyses(
    project_id: UUID,
    document_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "requirement.read")
    items = await RequirementService(session).list_analyses(
        organization_id, project_id, document_id
    )
    return {"data": [_analysis(x) for x in items], "meta": _meta(request)}


@router.get("/projects/{project_id}/analyses/{analysis_id}")
async def get_analysis(
    project_id: UUID,
    analysis_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "requirement.read")
    item = await RequirementService(session).get_analysis(organization_id, project_id, analysis_id)
    return {"data": _analysis(item), "meta": _meta(request)}


@router.get("/projects/{project_id}/analyses/{analysis_id}/questions")
async def list_questions(
    project_id: UUID,
    analysis_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "requirement.read")
    items = await RequirementService(session).list_questions(
        organization_id, project_id, analysis_id
    )
    data = []
    for item in items:
        event = item["latest_event"]
        data.append(
            {
                **item,
                "latest_event": _event(event)
                if isinstance(event, QuestionResolutionEvent)
                else None,
            }
        )
    return {"data": data, "meta": _meta(request)}


@router.get("/projects/{project_id}/analyses/{analysis_id}/questions/{question_id}/events")
async def list_events(
    project_id: UUID,
    analysis_id: UUID,
    question_id: UUID,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "requirement.read")
    items = await RequirementService(session).list_events(
        organization_id, project_id, analysis_id, question_id
    )
    return {"data": [_event(x) for x in items], "meta": _meta(request)}


@router.post(
    "/projects/{project_id}/analyses/{analysis_id}/questions/{question_id}/resolution-events",
    status_code=201,
)
async def append_event(
    project_id: UUID,
    analysis_id: UUID,
    question_id: UUID,
    payload: ResolutionEventCreateRequest,
    request: Request,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, object]:
    organization_id = await _project_scope(project_id, principal, session, "requirement.clarify")
    item = await RequirementService(session).append_resolution_event(
        organization_id,
        project_id,
        analysis_id,
        question_id,
        principal.user.id,
        action=payload.action,
        resolution_text=payload.resolution_text,
        comment=payload.comment,
        expected_clarification_revision=payload.expected_clarification_revision,
    )
    return {"data": _event(item), "meta": _meta(request)}
