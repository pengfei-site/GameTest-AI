"""Create TestPoint generation batches, points, and immutable versions.

Revision ID: 0013_test_points
Revises: 0012_ai_worker_heartbeat
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0013_test_points"
down_revision: str | None = "0012_ai_worker_heartbeat"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "test_point_generation_batches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("ai_task_id", sa.Uuid(), nullable=False),
        sa.Column("batch_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="queued", nullable=False),
        sa.Column("clarification_revision", sa.Integer(), nullable=False),
        sa.Column("context_schema_version", sa.String(length=40), nullable=False),
        sa.Column("context_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("context_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("prompt_version_id", sa.Uuid(), nullable=False),
        sa.Column("model_config_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "result_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "batch_no >= 1", name="ck_test_point_generation_batches_batch_no_positive"
        ),
        sa.CheckConstraint(
            "clarification_revision >= 0",
            name="ck_test_point_generation_batches_clarification_revision_nonnegative",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'partial', 'failed', 'cancelled')",
            name="ck_test_point_generation_batches_status",
        ),
        sa.CheckConstraint(
            "length(context_sha256) = 64 AND context_sha256 !~ '[^0-9a-f]'",
            name="ck_test_point_generation_batches_context_sha256_format",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="fk_test_point_generation_batches_project_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["document_id", "organization_id", "project_id"],
            [
                "requirement_documents.id",
                "requirement_documents.organization_id",
                "requirement_documents.project_id",
            ],
            name="fk_test_point_generation_batches_document_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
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
        sa.ForeignKeyConstraint(
            ["analysis_id", "organization_id", "project_id"],
            [
                "requirement_analyses.id",
                "requirement_analyses.organization_id",
                "requirement_analyses.project_id",
            ],
            name="fk_test_point_generation_batches_analysis_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["ai_task_id", "organization_id"],
            ["ai_tasks.id", "ai_tasks.organization_id"],
            name="fk_test_point_generation_batches_ai_task_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["model_config_id", "organization_id"],
            ["ai_model_configs.id", "ai_model_configs.organization_id"],
            name="fk_test_point_generation_batches_model_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["prompt_version_id"],
            ["prompt_versions.id"],
            name="fk_test_point_generation_batches_prompt_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"],
            ["users.id"],
            name="fk_test_point_generation_batches_requested_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_test_point_generation_batches"),
        sa.UniqueConstraint(
            "id", "organization_id", "project_id", name="uq_test_point_generation_batches_scope"
        ),
        sa.UniqueConstraint(
            "analysis_id", "batch_no", name="uq_test_point_generation_batches_analysis_batch"
        ),
        sa.UniqueConstraint("ai_task_id", name="uq_test_point_generation_batches_ai_task"),
    )
    op.create_index(
        "ix_test_point_generation_batches_project_created",
        "test_point_generation_batches",
        ["organization_id", "project_id", "created_at"],
    )
    op.create_index(
        "ix_test_point_generation_batches_analysis_created",
        "test_point_generation_batches",
        ["analysis_id", "created_at"],
    )

    op.create_table(
        "test_points",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("generation_batch_id", sa.Uuid(), nullable=False),
        sa.Column("point_key", sa.String(length=80), nullable=False),
        sa.Column("current_version_id", sa.Uuid(), nullable=False),
        sa.Column("current_version_no", sa.Integer(), nullable=False),
        sa.Column("current_content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "current_version_no >= 1", name="ck_test_points_current_version_no_positive"
        ),
        sa.CheckConstraint("status IN ('active', 'deleted')", name="ck_test_points_status"),
        sa.ForeignKeyConstraint(
            ["generation_batch_id", "organization_id", "project_id"],
            [
                "test_point_generation_batches.id",
                "test_point_generation_batches.organization_id",
                "test_point_generation_batches.project_id",
            ],
            name="fk_test_points_generation_batch_scope",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_test_points"),
        sa.UniqueConstraint("id", "organization_id", "project_id", name="uq_test_points_scope"),
        sa.UniqueConstraint(
            "generation_batch_id", "point_key", name="uq_test_points_batch_point_key"
        ),
    )
    op.create_index(
        "ix_test_points_batch_status_created",
        "test_points",
        ["generation_batch_id", "status", "created_at"],
    )

    op.create_table(
        "test_point_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("test_point_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("content_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("change_source", sa.String(length=20), nullable=False),
        sa.Column("change_summary", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("version_no >= 1", name="ck_test_point_versions_version_no_positive"),
        sa.CheckConstraint(
            "length(content_sha256) = 64 AND content_sha256 !~ '[^0-9a-f]'",
            name="ck_test_point_versions_content_sha256_format",
        ),
        sa.CheckConstraint(
            "change_source IN ('generated', 'user_edit', 'system_update')",
            name="ck_test_point_versions_change_source",
        ),
        sa.ForeignKeyConstraint(
            ["test_point_id", "organization_id", "project_id"],
            ["test_points.id", "test_points.organization_id", "test_points.project_id"],
            name="fk_test_point_versions_point_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_test_point_versions_created_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_test_point_versions"),
        sa.UniqueConstraint(
            "test_point_id", "version_no", name="uq_test_point_versions_point_version"
        ),
        sa.UniqueConstraint(
            "id",
            "test_point_id",
            "organization_id",
            "project_id",
            name="uq_test_point_versions_scope",
        ),
    )
    op.create_index(
        "ix_test_point_versions_point_created",
        "test_point_versions",
        ["test_point_id", "created_at"],
    )

    op.create_foreign_key(
        "fk_test_points_current_version_scope",
        "test_points",
        "test_point_versions",
        ["current_version_id", "id", "organization_id", "project_id"],
        ["id", "test_point_id", "organization_id", "project_id"],
        ondelete="RESTRICT",
        deferrable=True,
        initially="DEFERRED",
    )

    op.execute("""
    CREATE FUNCTION protect_test_point_generation_batch_snapshot() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'test point generation batch snapshot is immutable'
                USING ERRCODE = '55000';
        END IF;
        IF ROW(
            NEW.organization_id, NEW.project_id, NEW.document_id,
            NEW.document_version_id, NEW.analysis_id, NEW.ai_task_id,
            NEW.batch_no, NEW.clarification_revision, NEW.context_schema_version,
            NEW.context_snapshot, NEW.context_sha256, NEW.prompt_version_id,
            NEW.model_config_id, NEW.requested_by, NEW.created_at
        ) IS DISTINCT FROM ROW(
            OLD.organization_id, OLD.project_id, OLD.document_id,
            OLD.document_version_id, OLD.analysis_id, OLD.ai_task_id,
            OLD.batch_no, OLD.clarification_revision, OLD.context_schema_version,
            OLD.context_snapshot, OLD.context_sha256, OLD.prompt_version_id,
            OLD.model_config_id, OLD.requested_by, OLD.created_at
        ) THEN
            RAISE EXCEPTION 'test point generation batch snapshot is immutable'
                USING ERRCODE = '55000';
        END IF;
        RETURN NEW;
    END;
    $$;
    """)
    op.execute("""
    CREATE TRIGGER trg_test_point_generation_batches_snapshot_immutable
    BEFORE UPDATE OR DELETE ON test_point_generation_batches
    FOR EACH ROW EXECUTE FUNCTION protect_test_point_generation_batch_snapshot();
    """)

    op.execute("""
    CREATE FUNCTION reject_test_point_version_mutation() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'test point versions are append-only'
            USING ERRCODE = '55000';
    END;
    $$;
    """)
    op.execute("""
    CREATE TRIGGER trg_test_point_versions_append_only
    BEFORE UPDATE OR DELETE ON test_point_versions
    FOR EACH ROW EXECUTE FUNCTION reject_test_point_version_mutation();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_test_point_versions_append_only ON test_point_versions")
    op.execute("DROP FUNCTION IF EXISTS reject_test_point_version_mutation()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_test_point_generation_batches_snapshot_immutable "
        "ON test_point_generation_batches"
    )
    op.execute("DROP FUNCTION IF EXISTS protect_test_point_generation_batch_snapshot()")
    op.drop_constraint("fk_test_points_current_version_scope", "test_points", type_="foreignkey")
    op.drop_index("ix_test_point_versions_point_created", table_name="test_point_versions")
    op.drop_table("test_point_versions")
    op.drop_index("ix_test_points_batch_status_created", table_name="test_points")
    op.drop_table("test_points")
    op.drop_index(
        "ix_test_point_generation_batches_analysis_created",
        table_name="test_point_generation_batches",
    )
    op.drop_index(
        "ix_test_point_generation_batches_project_created",
        table_name="test_point_generation_batches",
    )
    op.drop_table("test_point_generation_batches")
