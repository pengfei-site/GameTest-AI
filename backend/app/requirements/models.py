from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.infrastructure.db.base import Base


class RequirementDocument(Base):
    __tablename__ = "requirement_documents"
    __table_args__ = (
        UniqueConstraint(
            "id", "organization_id", "project_id", name="uq_requirement_documents_scope"
        ),
        ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="fk_requirement_documents_project_scope",
            ondelete="RESTRICT",
        ),
        CheckConstraint("status IN ('active', 'archived')", name="status"),
        Index("ix_requirement_documents_project_created", "project_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="active")
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RequirementDocumentVersion(Base):
    __tablename__ = "requirement_document_versions"
    __table_args__ = (
        UniqueConstraint(
            "requirement_document_id", "version_no", name="uq_requirement_document_versions_no"
        ),
        UniqueConstraint(
            "id", "organization_id", "project_id", name="uq_requirement_document_versions_scope"
        ),
        UniqueConstraint(
            "id",
            "requirement_document_id",
            "organization_id",
            "project_id",
            name="uq_requirement_document_versions_analysis_scope",
        ),
        ForeignKeyConstraint(
            ["requirement_document_id", "organization_id", "project_id"],
            [
                "requirement_documents.id",
                "requirement_documents.organization_id",
                "requirement_documents.project_id",
            ],
            name="fk_requirement_document_versions_document_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["stored_file_id", "organization_id"],
            ["stored_files.id", "stored_files.organization_id"],
            name="fk_requirement_document_versions_file_scope",
            ondelete="RESTRICT",
        ),
        CheckConstraint("version_no >= 1", name="version_positive"),
        CheckConstraint(
            "parse_status IN ('pending', 'queued', 'running', 'succeeded', 'failed')",
            name="parse_status",
        ),
        CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="content_sha256_format"),
        Index("ix_requirement_document_versions_document", "requirement_document_id", "version_no"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    requirement_document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    stored_file_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    original_filename: Mapped[str | None] = mapped_column(String(255))
    content_type: Mapped[str | None] = mapped_column(String(160))
    extracted_text: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    parser_name: Mapped[str | None] = mapped_column(String(80))
    parser_version: Mapped[str | None] = mapped_column(String(80))
    parse_metadata: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    parse_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="succeeded"
    )
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RequirementAnalysis(Base):
    __tablename__ = "requirement_analyses"
    __table_args__ = (
        UniqueConstraint(
            "document_version_id", "revision_no", name="uq_requirement_analyses_version_revision"
        ),
        UniqueConstraint(
            "id", "organization_id", "project_id", name="uq_requirement_analyses_scope"
        ),
        ForeignKeyConstraint(
            ["document_version_id", "requirement_document_id", "organization_id", "project_id"],
            [
                "requirement_document_versions.id",
                "requirement_document_versions.requirement_document_id",
                "requirement_document_versions.organization_id",
                "requirement_document_versions.project_id",
            ],
            name="fk_requirement_analyses_version_scope",
            ondelete="RESTRICT",
        ),
        CheckConstraint("revision_no >= 1", name="revision_positive"),
        CheckConstraint("clarification_revision >= 0", name="clarification_revision_nonnegative"),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')", name="status"
        ),
        CheckConstraint(
            "analysis_sha256 IS NULL OR analysis_sha256 ~ '^[0-9a-f]{64}
        Index(
            "uq_requirement_analyses_current",
            "document_version_id",
            unique=True,
            postgresql_where=text("is_current = true"),
        ),
        Index("ix_requirement_analyses_document_version", "document_version_id", "revision_no"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    requirement_document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="succeeded")
    analysis_schema_version: Mapped[str] = mapped_column(String(40), nullable=False)
    analysis_result: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    analysis_sha256: Mapped[str | None] = mapped_column(CHAR(64))
    source_content_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    # AI Platform is PR-05. These nullable integration references are populated there;
    # no dangling FK or synthetic task/config rows are created in PR-04.
    prompt_version_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    model_config_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    ai_task_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), unique=True)
    clarification_revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RequirementQuestion(Base):
    __tablename__ = "requirement_questions"
    __table_args__ = (
        UniqueConstraint("analysis_id", "question_no", name="uq_requirement_questions_no"),
        UniqueConstraint("analysis_id", "question_key", name="uq_requirement_questions_key"),
        UniqueConstraint(
            "id",
            "analysis_id",
            "organization_id",
            "project_id",
            name="uq_requirement_questions_scope",
        ),
        ForeignKeyConstraint(
            ["analysis_id", "organization_id", "project_id"],
            [
                "requirement_analyses.id",
                "requirement_analyses.organization_id",
                "requirement_analyses.project_id",
            ],
            name="fk_requirement_questions_analysis_scope",
            ondelete="RESTRICT",
        ),
        CheckConstraint("question_no >= 1", name="question_no_positive"),
        CheckConstraint(
            "question_fingerprint ~ '^[0-9a-f]{64}$'", name="question_fingerprint_format"
        ),
        Index("ix_requirement_questions_analysis", "analysis_id", "question_no"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    analysis_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    question_no: Mapped[int] = mapped_column(Integer, nullable=False)
    question_key: Mapped[str] = mapped_column(String(100), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_text: Mapped[str | None] = mapped_column(Text)
    question_fingerprint: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class QuestionResolutionEvent(Base):
    __tablename__ = "question_resolution_events"
    __table_args__ = (
        UniqueConstraint(
            "analysis_id", "revision_no", name="uq_question_resolution_events_analysis_revision"
        ),
        ForeignKeyConstraint(
            ["question_id", "analysis_id", "organization_id", "project_id"],
            [
                "requirement_questions.id",
                "requirement_questions.analysis_id",
                "requirement_questions.organization_id",
                "requirement_questions.project_id",
            ],
            name="fk_question_resolution_events_question_scope",
            ondelete="RESTRICT",
        ),
        CheckConstraint("revision_no >= 1", name="revision_positive"),
        CheckConstraint("action IN ('resolved', 'revised', 'reopened')", name="action"),
        CheckConstraint(
            "(action IN ('resolved', 'revised') "
            "AND resolution_text IS NOT NULL AND btrim(resolution_text) <> '') "
            "OR action = 'reopened'",
            name="resolution_required",
        ),
        Index("ix_question_resolution_events_question_revision", "question_id", "revision_no"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    analysis_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    question_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    resolution_text: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    actor_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
",
            name="analysis_sha256_format",
        ),
        CheckConstraint(
            "status != 'succeeded' OR (analysis_result IS NOT NULL AND analysis_sha256 IS NOT NULL)",
            name="result_required_when_succeeded",
        ),
        Index(
            "uq_requirement_analyses_current",
            "document_version_id",
            unique=True,
            postgresql_where=text("is_current = true"),
        ),
        Index("ix_requirement_analyses_document_version", "document_version_id", "revision_no"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    requirement_document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="succeeded")
    analysis_schema_version: Mapped[str] = mapped_column(String(40), nullable=False)
    analysis_result: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    analysis_sha256: Mapped[str | None] = mapped_column(CHAR(64))
    source_content_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    # AI Platform is PR-05. These nullable integration references are populated there;
    # no dangling FK or synthetic task/config rows are created in PR-04.
    prompt_version_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    model_config_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    ai_task_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), unique=True)
    clarification_revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RequirementQuestion(Base):
    __tablename__ = "requirement_questions"
    __table_args__ = (
        UniqueConstraint("analysis_id", "question_no", name="uq_requirement_questions_no"),
        UniqueConstraint("analysis_id", "question_key", name="uq_requirement_questions_key"),
        UniqueConstraint(
            "id",
            "analysis_id",
            "organization_id",
            "project_id",
            name="uq_requirement_questions_scope",
        ),
        ForeignKeyConstraint(
            ["analysis_id", "organization_id", "project_id"],
            [
                "requirement_analyses.id",
                "requirement_analyses.organization_id",
                "requirement_analyses.project_id",
            ],
            name="fk_requirement_questions_analysis_scope",
            ondelete="RESTRICT",
        ),
        CheckConstraint("question_no >= 1", name="question_no_positive"),
        CheckConstraint(
            "question_fingerprint ~ '^[0-9a-f]{64}$'", name="question_fingerprint_format"
        ),
        Index("ix_requirement_questions_analysis", "analysis_id", "question_no"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    analysis_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    question_no: Mapped[int] = mapped_column(Integer, nullable=False)
    question_key: Mapped[str] = mapped_column(String(100), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_text: Mapped[str | None] = mapped_column(Text)
    question_fingerprint: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class QuestionResolutionEvent(Base):
    __tablename__ = "question_resolution_events"
    __table_args__ = (
        UniqueConstraint(
            "analysis_id", "revision_no", name="uq_question_resolution_events_analysis_revision"
        ),
        ForeignKeyConstraint(
            ["question_id", "analysis_id", "organization_id", "project_id"],
            [
                "requirement_questions.id",
                "requirement_questions.analysis_id",
                "requirement_questions.organization_id",
                "requirement_questions.project_id",
            ],
            name="fk_question_resolution_events_question_scope",
            ondelete="RESTRICT",
        ),
        CheckConstraint("revision_no >= 1", name="revision_positive"),
        CheckConstraint("action IN ('resolved', 'revised', 'reopened')", name="action"),
        CheckConstraint(
            "(action IN ('resolved', 'revised') "
            "AND resolution_text IS NOT NULL AND btrim(resolution_text) <> '') "
            "OR action = 'reopened'",
            name="resolution_required",
        ),
        Index("ix_question_resolution_events_question_revision", "question_id", "revision_no"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    analysis_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    question_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    resolution_text: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    actor_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
