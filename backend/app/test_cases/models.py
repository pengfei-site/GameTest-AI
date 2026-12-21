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

from app.infrastructure.db.base import Base


class TestCaseGenerationBatch(Base):
    __tablename__ = "test_case_generation_batches"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "organization_id",
            "project_id",
            name="uq_test_case_generation_batches_scope",
        ),
        UniqueConstraint(
            "id",
            "source_test_point_batch_id",
            "organization_id",
            "project_id",
            name="uq_test_case_generation_batches_source_scope",
        ),
        UniqueConstraint(
            "id",
            "source_test_point_batch_id",
            "analysis_id",
            "organization_id",
            "project_id",
            name="uq_test_case_generation_batches_module_source_scope",
        ),
        UniqueConstraint(
            "source_test_point_batch_id",
            "batch_no",
            name="uq_test_case_generation_batches_source_batch_no",
        ),
        UniqueConstraint("ai_task_id", name="uq_test_case_generation_batches_ai_task"),
        ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="fk_test_case_generation_batches_project_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            [
                "source_test_point_batch_id",
                "analysis_id",
                "document_version_id",
                "document_id",
                "organization_id",
                "project_id",
            ],
            [
                "test_point_generation_batches.id",
                "test_point_generation_batches.analysis_id",
                "test_point_generation_batches.document_version_id",
                "test_point_generation_batches.document_id",
                "test_point_generation_batches.organization_id",
                "test_point_generation_batches.project_id",
            ],
            name="fk_test_case_generation_batches_source_chain",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["ai_task_id", "organization_id"],
            ["ai_tasks.id", "ai_tasks.organization_id"],
            name="fk_test_case_generation_batches_ai_task_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["model_config_id", "organization_id"],
            ["ai_model_configs.id", "ai_model_configs.organization_id"],
            name="fk_test_case_generation_batches_model_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["prompt_version_id"],
            ["prompt_versions.id"],
            name="fk_test_case_generation_batches_prompt_version",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["requested_by"],
            ["users.id"],
            name="fk_test_case_generation_batches_requested_by",
            ondelete="RESTRICT",
        ),
        CheckConstraint("batch_no >= 1", name="batch_no_positive"),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'partial', 'failed', 'cancelled')",
            name="status",
        ),
        Index(
            "ix_test_case_generation_batches_project_created",
            "organization_id",
            "project_id",
            "created_at",
        ),
        Index(
            "ix_test_case_generation_batches_source_created",
            "source_test_point_batch_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    document_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    analysis_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_test_point_batch_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ai_task_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    batch_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="queued")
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


class TestPointSnapshot(Base):
    __tablename__ = "test_point_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "test_case_generation_batch_id",
            "source_test_point_id",
            name="uq_test_point_snapshots_batch_source_point",
        ),
        UniqueConstraint(
            "id",
            "test_case_generation_batch_id",
            "organization_id",
            "project_id",
            name="uq_test_point_snapshots_scope",
        ),
        UniqueConstraint(
            "id",
            "module_id",
            "organization_id",
            "project_id",
            name="uq_test_point_snapshots_module_scope",
        ),
        ForeignKeyConstraint(
            [
                "test_case_generation_batch_id",
                "source_test_point_batch_id",
                "analysis_id",
                "organization_id",
                "project_id",
            ],
            [
                "test_case_generation_batches.id",
                "test_case_generation_batches.source_test_point_batch_id",
                "test_case_generation_batches.analysis_id",
                "test_case_generation_batches.organization_id",
                "test_case_generation_batches.project_id",
            ],
            name="fk_test_point_snapshots_case_batch_analysis_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            [
                "source_test_point_id",
                "source_test_point_batch_id",
                "analysis_id",
                "module_id",
                "organization_id",
                "project_id",
            ],
            [
                "test_points.id",
                "test_points.generation_batch_id",
                "test_points.analysis_id",
                "test_points.module_id",
                "test_points.organization_id",
                "test_points.project_id",
            ],
            name="fk_test_point_snapshots_source_point_module_scope",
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
            name="fk_test_point_snapshots_module_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            [
                "test_case_generation_batch_id",
                "source_test_point_batch_id",
                "organization_id",
                "project_id",
            ],
            [
                "test_case_generation_batches.id",
                "test_case_generation_batches.source_test_point_batch_id",
                "test_case_generation_batches.organization_id",
                "test_case_generation_batches.project_id",
            ],
            name="fk_test_point_snapshots_case_batch_source_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            [
                "source_test_point_id",
                "source_test_point_batch_id",
                "organization_id",
                "project_id",
            ],
            [
                "test_points.id",
                "test_points.generation_batch_id",
                "test_points.organization_id",
                "test_points.project_id",
            ],
            name="fk_test_point_snapshots_source_point_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            [
                "source_test_point_version_id",
                "source_test_point_id",
                "organization_id",
                "project_id",
            ],
            [
                "test_point_versions.id",
                "test_point_versions.test_point_id",
                "test_point_versions.organization_id",
                "test_point_versions.project_id",
            ],
            name="fk_test_point_snapshots_source_version_scope",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "length(content_sha256) = 64 AND content_sha256 !~ '[^0-9a-f]'",
            name="content_sha256_format",
        ),
        Index(
            "ix_test_point_snapshots_batch_created",
            "test_case_generation_batch_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    test_case_generation_batch_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_test_point_batch_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    analysis_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    module_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_test_point_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_test_point_version_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    point_key: Mapped[str] = mapped_column(String(80), nullable=False)
    content_snapshot: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    content_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TestCaseGenerationItem(Base):
    __tablename__ = "test_case_generation_items"
    __table_args__ = (
        UniqueConstraint(
            "test_case_generation_batch_id",
            "test_point_snapshot_id",
            name="uq_test_case_generation_items_batch_snapshot",
        ),
        UniqueConstraint(
            "id",
            "test_case_generation_batch_id",
            "test_point_snapshot_id",
            "organization_id",
            "project_id",
            name="uq_test_case_generation_items_scope",
        ),
        ForeignKeyConstraint(
            [
                "test_case_generation_batch_id",
                "organization_id",
                "project_id",
            ],
            [
                "test_case_generation_batches.id",
                "test_case_generation_batches.organization_id",
                "test_case_generation_batches.project_id",
            ],
            name="fk_test_case_generation_items_batch_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            [
                "test_point_snapshot_id",
                "test_case_generation_batch_id",
                "organization_id",
                "project_id",
            ],
            [
                "test_point_snapshots.id",
                "test_point_snapshots.test_case_generation_batch_id",
                "test_point_snapshots.organization_id",
                "test_point_snapshots.project_id",
            ],
            name="fk_test_case_generation_items_snapshot_scope",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'skipped')",
            name="status",
        ),
        CheckConstraint("generated_count >= 0", name="generated_count_nonnegative"),
        Index(
            "ix_test_case_generation_items_batch_status",
            "test_case_generation_batch_id",
            "status",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    test_case_generation_batch_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    test_point_snapshot_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="queued")
    generated_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    validation_summary: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TestCase(Base):
    __tablename__ = "test_cases"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "organization_id",
            "project_id",
            name="uq_test_cases_scope",
        ),
        UniqueConstraint(
            "test_case_generation_batch_id",
            "case_no",
            name="uq_test_cases_batch_case_no",
        ),
        UniqueConstraint(
            "test_case_generation_batch_id",
            "case_key",
            name="uq_test_cases_batch_case_key",
        ),
        CheckConstraint("case_no >= 1", name="case_no_positive"),
        ForeignKeyConstraint(
            [
                "test_case_generation_batch_id",
                "organization_id",
                "project_id",
            ],
            [
                "test_case_generation_batches.id",
                "test_case_generation_batches.organization_id",
                "test_case_generation_batches.project_id",
            ],
            name="fk_test_cases_batch_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            [
                "generation_item_id",
                "test_case_generation_batch_id",
                "test_point_snapshot_id",
                "organization_id",
                "project_id",
            ],
            [
                "test_case_generation_items.id",
                "test_case_generation_items.test_case_generation_batch_id",
                "test_case_generation_items.test_point_snapshot_id",
                "test_case_generation_items.organization_id",
                "test_case_generation_items.project_id",
            ],
            name="fk_test_cases_generation_item_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            [
                "test_point_snapshot_id",
                "test_case_generation_batch_id",
                "organization_id",
                "project_id",
            ],
            [
                "test_point_snapshots.id",
                "test_point_snapshots.test_case_generation_batch_id",
                "test_point_snapshots.organization_id",
                "test_point_snapshots.project_id",
            ],
            name="fk_test_cases_snapshot_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["test_point_snapshot_id", "module_id", "organization_id", "project_id"],
            [
                "test_point_snapshots.id",
                "test_point_snapshots.module_id",
                "test_point_snapshots.organization_id",
                "test_point_snapshots.project_id",
            ],
            name="fk_test_cases_snapshot_module_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            [
                "current_version_id",
                "id",
                "organization_id",
                "project_id",
            ],
            [
                "test_case_versions.id",
                "test_case_versions.test_case_id",
                "test_case_versions.organization_id",
                "test_case_versions.project_id",
            ],
            name="fk_test_cases_current_version_scope",
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
            use_alter=True,
        ),
        CheckConstraint("current_version_no >= 1", name="current_version_no_positive"),
        CheckConstraint("status IN ('active', 'deleted')", name="status"),
        Index(
            "ix_test_cases_batch_case_no",
            "test_case_generation_batch_id",
            "case_no",
        ),
        Index(
            "ix_test_cases_batch_status_created",
            "test_case_generation_batch_id",
            "status",
            "created_at",
        ),
        Index("ix_test_cases_generation_item_created", "generation_item_id", "created_at"),
        Index(
            "ix_test_cases_module_status_created",
            "organization_id",
            "project_id",
            "module_id",
            "status",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    test_case_generation_batch_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    generation_item_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    test_point_snapshot_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    module_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    case_no: Mapped[int] = mapped_column(Integer, nullable=False)
    case_key: Mapped[str] = mapped_column(String(80), nullable=False)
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


class TestCaseVersion(Base):
    __tablename__ = "test_case_versions"
    __table_args__ = (
        UniqueConstraint(
            "test_case_id",
            "version_no",
            name="uq_test_case_versions_case_version",
        ),
        UniqueConstraint(
            "id",
            "test_case_id",
            "organization_id",
            "project_id",
            name="uq_test_case_versions_scope",
        ),
        ForeignKeyConstraint(
            ["test_case_id", "organization_id", "project_id"],
            ["test_cases.id", "test_cases.organization_id", "test_cases.project_id"],
            name="fk_test_case_versions_case_scope",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_test_case_versions_created_by",
            ondelete="RESTRICT",
        ),
        CheckConstraint("version_no >= 1", name="version_no_positive"),
        CheckConstraint(
            "length(content_sha256) = 64 AND content_sha256 !~ '[^0-9a-f]'",
            name="content_sha256_format",
        ),
        CheckConstraint(
            "change_source IN ('generated', 'user_edit', 'system_update')",
            name="change_source",
        ),
        Index("ix_test_case_versions_case_created", "test_case_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    project_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    test_case_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    content_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    change_source: Mapped[str] = mapped_column(String(20), nullable=False)
    change_summary: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
