from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    DateTime,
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
from sqlalchemy.schema import FetchedValue

from app.infrastructure.db.base import Base


class TestPointGenerationBatch(Base):
    __tablename__ = "test_point_generation_batches"
    __table_args__ = (
        UniqueConstraint(
            "id", "organization_id", "project_id", name="uq_test_point_generation_batches_scope"
        ),
        UniqueConstraint(
            "id",
            "analysis_id",
            "organization_id",
            "project_id",
            name="uq_test_point_generation_batches_analysis_scope",
        ),
        UniqueConstraint(
            "id",
            "analysis_id",
            "document_version_id",
            "document_id",
            "organization_id",
            "project_id",
            name="uq_test_point_generation_batches_source_chain",
        ),
        UniqueConstraint(
            "analysis_id", "batch_no", name="uq_test_point_generation_batches_analysis_batch"
        ),
        UniqueConstraint("ai_task_id", name="uq_test_point_generation_batches_ai_task"),
        ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="fk_test_point_generation_batches_project_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["document_id", "organization_id", "project_id"],
            [
                "requirement_documents.id",
                "requirement_documents.organization_id",
                "requirement_documents.project_id",
            ],
            name="fk_test_point_generation_batches_document_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["document_version_id", "document_id", "organization_id", "project_id"],
            [
                "requirement_document_versions.id",
                "requirement_document_versions.requirement_document_id",
                "requirement_document_versions.organization_id",
                "requirement_document_versions.project_id",
            ],
            name="fk_test_point_generation_batches_document_version_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["analysis_id", "organization_id", "project_id"],
            [
                "requirement_analyses.id",
                "requirement_analyses.organization_id",
                "requirement_analyses.project_id",
            ],
            name="fk_test_point_generation_batches_analysis_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            [
                "analysis_id",
                "document_version_id",
                "document_id",
                "organization_id",
                "project_id",
            ],
            [
                "requirement_analyses.id",
                "requirement_analyses.document_version_id",
                "requirement_analyses.requirement_document_id",
                "requirement_analyses.organization_id",
                "requirement_analyses.project_id",
            ],
            name="fk_test_point_generation_batches_analysis_source_chain",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["ai_task_id", "organization_id"],
            ["ai_tasks.id", "ai_tasks.organization_id"],
            name="fk_test_point_generation_batches_ai_task_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["model_config_id", "organization_id"],
            ["ai_model_configs.id", "ai_model_configs.organization_id"],
            name="fk_test_point_generation_batches_model_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["prompt_version_id"],
            ["prompt_versions.id"],
            name="fk_test_point_generation_batches_prompt_version",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["requested_by"],
            ["users.id"],
            name="fk_test_point_generation_batches_requested_by",
            ondelete="RESTRICT",
        ),
        CheckConstraint("batch_no >= 1", name="batch_no_positive"),
        CheckConstraint("clarification_revision >= 0", name="clarification_revision_nonnegative"),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'partial', 'failed', 'cancelled')",
            name="status",
        ),
        CheckConstraint(
            "length(context_sha256) = 64 AND context_sha256 !~ '[^0-9a-f]'",
            name="context_sha256_format",
        ),
        Index(
            "ix_test_point_generation_batches_project_created",
            "organization_id",
            "project_id",
            "created_at",
        ),
        Index("ix_test_point_generation_batches_analysis_created", "analysis_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    analysis_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ai_task_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    batch_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="queued")
    clarification_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    context_schema_version: Mapped[str] = mapped_column(String(40), nullable=False)
    context_snapshot: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    context_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    prompt_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    model_config_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    requested_by: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_summary: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TestPoint(Base):
    __test__ = False

    __tablename__ = "test_points"
    __table_args__ = (
        UniqueConstraint("id", "organization_id", "project_id", name="uq_test_points_scope"),
        ForeignKeyConstraint(
            ["generation_batch_id", "analysis_id", "organization_id", "project_id"],
            [
                "test_point_generation_batches.id",
                "test_point_generation_batches.analysis_id",
                "test_point_generation_batches.organization_id",
                "test_point_generation_batches.project_id",
            ],
            name="fk_test_points_generation_batch_analysis_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["module_id", "analysis_id", "organization_id", "project_id"],
            [
                "requirement_analysis_modules.id",
                "requirement_analysis_modules.analysis_id",
                "requirement_analysis_modules.organization_id",
                "requirement_analysis_modules.project_id",
            ],
            name="fk_test_points_module_scope",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "id",
            "generation_batch_id",
            "organization_id",
            "project_id",
            name="uq_test_points_source_batch_scope",
        ),
        UniqueConstraint(
            "id",
            "generation_batch_id",
            "analysis_id",
            "module_id",
            "organization_id",
            "project_id",
            name="uq_test_points_module_source_scope",
        ),
        UniqueConstraint("generation_batch_id", "point_key", name="uq_test_points_batch_point_key"),
        ForeignKeyConstraint(
            ["generation_batch_id", "organization_id", "project_id"],
            [
                "test_point_generation_batches.id",
                "test_point_generation_batches.organization_id",
                "test_point_generation_batches.project_id",
            ],
            name="fk_test_points_generation_batch_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["current_version_id", "id", "organization_id", "project_id"],
            [
                "test_point_versions.id",
                "test_point_versions.test_point_id",
                "test_point_versions.organization_id",
                "test_point_versions.project_id",
            ],
            name="fk_test_points_current_version_scope",
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
            use_alter=True,
        ),
        CheckConstraint("current_version_no >= 1", name="current_version_no_positive"),
        CheckConstraint("status IN ('active', 'deleted')", name="status"),
        Index("ix_test_points_batch_status_created", "generation_batch_id", "status", "created_at"),
        Index("ix_test_points_analysis_module", "analysis_id", "module_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    generation_batch_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    analysis_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False, server_default=FetchedValue()
    )
    module_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False, server_default=FetchedValue()
    )
    point_key: Mapped[str] = mapped_column(String(80), nullable=False)
    current_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    current_version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    current_content: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TestPointVersion(Base):
    __test__ = False

    __tablename__ = "test_point_versions"
    __table_args__ = (
        UniqueConstraint(
            "test_point_id", "version_no", name="uq_test_point_versions_point_version"
        ),
        UniqueConstraint(
            "id",
            "test_point_id",
            "organization_id",
            "project_id",
            name="uq_test_point_versions_scope",
        ),
        ForeignKeyConstraint(
            ["test_point_id", "organization_id", "project_id"],
            ["test_points.id", "test_points.organization_id", "test_points.project_id"],
            name="fk_test_point_versions_point_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_test_point_versions_created_by",
            ondelete="RESTRICT",
        ),
        CheckConstraint("version_no >= 1", name="version_no_positive"),
        CheckConstraint(
            "length(content_sha256) = 64 AND content_sha256 !~ '[^0-9a-f]'",
            name="content_sha256_format",
        ),
        CheckConstraint(
            "change_source IN ('generated', 'user_edit', 'system_update')", name="change_source"
        ),
        Index("ix_test_point_versions_point_created", "test_point_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    test_point_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    content_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    change_source: Mapped[str] = mapped_column(String(20), nullable=False)
    change_summary: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
