"""Create PR-07 TestCase assets and enforce immutable source/version relations.

Revision ID: 0014_test_cases
Revises: 0013_test_points
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014_test_cases"
down_revision: Union[str, None] = "0013_test_points"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Fail before DDL if legacy G6 rows do not satisfy the newly enforced
    # analysis -> document version -> document source chain. This makes the
    # migration failure actionable and avoids partially applying later DDL.
    op.execute(
        """
        DO $
        DECLARE
            invalid_count BIGINT;
            sample_batch_ids TEXT;
        BEGIN
            SELECT COUNT(*)
              INTO invalid_count
              FROM test_point_generation_batches AS batch
              LEFT JOIN requirement_analyses AS analysis
                ON analysis.id = batch.analysis_id
               AND analysis.document_version_id = batch.document_version_id
               AND analysis.requirement_document_id = batch.document_id
               AND analysis.organization_id = batch.organization_id
               AND analysis.project_id = batch.project_id
             WHERE analysis.id IS NULL;

            IF invalid_count > 0 THEN
                SELECT string_agg(batch.id::text, ', ')
                  INTO sample_batch_ids
                  FROM (
                      SELECT batch.id
                        FROM test_point_generation_batches AS batch
                        LEFT JOIN requirement_analyses AS analysis
                          ON analysis.id = batch.analysis_id
                         AND analysis.document_version_id = batch.document_version_id
                         AND analysis.requirement_document_id = batch.document_id
                         AND analysis.organization_id = batch.organization_id
                         AND analysis.project_id = batch.project_id
                       WHERE analysis.id IS NULL
                       ORDER BY batch.id
                       LIMIT 10
                  ) AS batch;

                RAISE EXCEPTION
                    'DB-14 preflight failed: % legacy test_point_generation_batches violate the analysis/document source chain; sample batch IDs: %',
                    invalid_count,
                    COALESCE(sample_batch_ids, '<unavailable>')
                    USING ERRCODE = '23514';
            END IF;
        END;
        $;
        """
    )

    # Add forward-only candidate keys and the missing same-source-chain FK.
    op.create_unique_constraint(
        "uq_requirement_analyses_source_chain",
        "requirement_analyses",
        [
            "id",
            "document_version_id",
            "requirement_document_id",
            "organization_id",
            "project_id",
        ],
    )
    op.create_unique_constraint(
        "uq_test_point_generation_batches_source_chain",
        "test_point_generation_batches",
        [
            "id",
            "analysis_id",
            "document_version_id",
            "document_id",
            "organization_id",
            "project_id",
        ],
    )
    op.create_foreign_key(
        "fk_test_point_generation_batches_analysis_source_chain",
        "test_point_generation_batches",
        "requirement_analyses",
        [
            "analysis_id",
            "document_version_id",
            "document_id",
            "organization_id",
            "project_id",
        ],
        [
            "id",
            "document_version_id",
            "requirement_document_id",
            "organization_id",
            "project_id",
        ],
        ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        "uq_test_points_source_batch_scope",
        "test_points",
        ["id", "generation_batch_id", "organization_id", "project_id"],
    )

    op.create_table(
        "test_case_generation_batches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("source_test_point_batch_id", sa.Uuid(), nullable=False),
        sa.Column("ai_task_id", sa.Uuid(), nullable=False),
        sa.Column("batch_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="queued", nullable=False),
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
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "batch_no >= 1",
            name="ck_test_case_generation_batches_batch_no_positive",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'partial', 'failed', 'cancelled')",
            name="ck_test_case_generation_batches_status",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="fk_test_case_generation_batches_project_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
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
        sa.ForeignKeyConstraint(
            ["ai_task_id", "organization_id"],
            ["ai_tasks.id", "ai_tasks.organization_id"],
            name="fk_test_case_generation_batches_ai_task_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["model_config_id", "organization_id"],
            ["ai_model_configs.id", "ai_model_configs.organization_id"],
            name="fk_test_case_generation_batches_model_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["prompt_version_id"],
            ["prompt_versions.id"],
            name="fk_test_case_generation_batches_prompt_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"],
            ["users.id"],
            name="fk_test_case_generation_batches_requested_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_test_case_generation_batches"),
        sa.UniqueConstraint(
            "id",
            "organization_id",
            "project_id",
            name="uq_test_case_generation_batches_scope",
        ),
        sa.UniqueConstraint(
            "id",
            "source_test_point_batch_id",
            "organization_id",
            "project_id",
            name="uq_test_case_generation_batches_source_scope",
        ),
        sa.UniqueConstraint(
            "source_test_point_batch_id",
            "batch_no",
            name="uq_test_case_generation_batches_source_batch_no",
        ),
        sa.UniqueConstraint("ai_task_id", name="uq_test_case_generation_batches_ai_task"),
    )
    op.create_index(
        "ix_test_case_generation_batches_project_created",
        "test_case_generation_batches",
        ["organization_id", "project_id", "created_at"],
    )
    op.create_index(
        "ix_test_case_generation_batches_source_created",
        "test_case_generation_batches",
        ["source_test_point_batch_id", "created_at"],
    )

    op.create_table(
        "test_point_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("test_case_generation_batch_id", sa.Uuid(), nullable=False),
        sa.Column("source_test_point_batch_id", sa.Uuid(), nullable=False),
        sa.Column("source_test_point_id", sa.Uuid(), nullable=False),
        sa.Column("source_test_point_version_id", sa.Uuid(), nullable=False),
        sa.Column("point_key", sa.String(length=80), nullable=False),
        sa.Column("content_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("content_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(content_sha256) = 64 AND content_sha256 !~ '[^0-9a-f]'",
            name="ck_test_point_snapshots_content_sha256_format",
        ),
        sa.ForeignKeyConstraint(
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
        sa.ForeignKeyConstraint(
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
        sa.ForeignKeyConstraint(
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
        sa.PrimaryKeyConstraint("id", name="pk_test_point_snapshots"),
        sa.UniqueConstraint(
            "test_case_generation_batch_id",
            "source_test_point_id",
            name="uq_test_point_snapshots_batch_source_point",
        ),
        sa.UniqueConstraint(
            "id",
            "test_case_generation_batch_id",
            "organization_id",
            "project_id",
            name="uq_test_point_snapshots_scope",
        ),
    )
    op.create_index(
        "ix_test_point_snapshots_batch_created",
        "test_point_snapshots",
        ["test_case_generation_batch_id", "created_at"],
    )

    op.create_table(
        "test_case_generation_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("test_case_generation_batch_id", sa.Uuid(), nullable=False),
        sa.Column("test_point_snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="queued", nullable=False),
        sa.Column("generated_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "validation_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed', 'skipped')",
            name="ck_test_case_generation_items_status",
        ),
        sa.CheckConstraint(
            "generated_count >= 0",
            name="ck_test_case_generation_items_generated_count_nonnegative",
        ),
        sa.ForeignKeyConstraint(
            ["test_case_generation_batch_id", "organization_id", "project_id"],
            [
                "test_case_generation_batches.id",
                "test_case_generation_batches.organization_id",
                "test_case_generation_batches.project_id",
            ],
            name="fk_test_case_generation_items_batch_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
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
        sa.PrimaryKeyConstraint("id", name="pk_test_case_generation_items"),
        sa.UniqueConstraint(
            "test_case_generation_batch_id",
            "test_point_snapshot_id",
            name="uq_test_case_generation_items_batch_snapshot",
        ),
        sa.UniqueConstraint(
            "id",
            "test_case_generation_batch_id",
            "test_point_snapshot_id",
            "organization_id",
            "project_id",
            name="uq_test_case_generation_items_scope",
        ),
    )
    op.create_index(
        "ix_test_case_generation_items_batch_status",
        "test_case_generation_items",
        ["test_case_generation_batch_id", "status", "created_at"],
    )

    op.create_table(
        "test_cases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("test_case_generation_batch_id", sa.Uuid(), nullable=False),
        sa.Column("generation_item_id", sa.Uuid(), nullable=False),
        sa.Column("test_point_snapshot_id", sa.Uuid(), nullable=False),
        sa.Column("case_key", sa.String(length=80), nullable=False),
        sa.Column("current_version_id", sa.Uuid(), nullable=False),
        sa.Column("current_version_no", sa.Integer(), nullable=False),
        sa.Column("current_content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "current_version_no >= 1",
            name="ck_test_cases_current_version_no_positive",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'deleted')",
            name="ck_test_cases_status",
        ),
        sa.ForeignKeyConstraint(
            ["test_case_generation_batch_id", "organization_id", "project_id"],
            [
                "test_case_generation_batches.id",
                "test_case_generation_batches.organization_id",
                "test_case_generation_batches.project_id",
            ],
            name="fk_test_cases_batch_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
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
        sa.ForeignKeyConstraint(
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
        sa.PrimaryKeyConstraint("id", name="pk_test_cases"),
        sa.UniqueConstraint(
            "id",
            "organization_id",
            "project_id",
            name="uq_test_cases_scope",
        ),
        sa.UniqueConstraint(
            "generation_item_id",
            "case_key",
            name="uq_test_cases_item_case_key",
        ),
    )
    op.create_index(
        "ix_test_cases_batch_status_created",
        "test_cases",
        ["test_case_generation_batch_id", "status", "created_at"],
    )
    op.create_index(
        "ix_test_cases_generation_item_created",
        "test_cases",
        ["generation_item_id", "created_at"],
    )

    op.create_table(
        "test_case_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("test_case_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("content_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("change_source", sa.String(length=20), nullable=False),
        sa.Column("change_summary", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "version_no >= 1",
            name="ck_test_case_versions_version_no_positive",
        ),
        sa.CheckConstraint(
            "length(content_sha256) = 64 AND content_sha256 !~ '[^0-9a-f]'",
            name="ck_test_case_versions_content_sha256_format",
        ),
        sa.CheckConstraint(
            "change_source IN ('generated', 'user_edit', 'system_update')",
            name="ck_test_case_versions_change_source",
        ),
        sa.ForeignKeyConstraint(
            ["test_case_id", "organization_id", "project_id"],
            ["test_cases.id", "test_cases.organization_id", "test_cases.project_id"],
            name="fk_test_case_versions_case_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_test_case_versions_created_by",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_test_case_versions"),
        sa.UniqueConstraint(
            "test_case_id",
            "version_no",
            name="uq_test_case_versions_case_version",
        ),
        sa.UniqueConstraint(
            "id",
            "test_case_id",
            "organization_id",
            "project_id",
            name="uq_test_case_versions_scope",
        ),
    )
    op.create_index(
        "ix_test_case_versions_case_created",
        "test_case_versions",
        ["test_case_id", "created_at"],
    )

    op.create_foreign_key(
        "fk_test_cases_current_version_scope",
        "test_cases",
        "test_case_versions",
        ["current_version_id", "id", "organization_id", "project_id"],
        ["id", "test_case_id", "organization_id", "project_id"],
        ondelete="RESTRICT",
        deferrable=True,
        initially="DEFERRED",
    )

    op.execute(
        """
        CREATE FUNCTION protect_test_case_generation_batch_identity() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'test case generation batches cannot be physically deleted'
                    USING ERRCODE = '55000';
            END IF;
            IF ROW(
                NEW.id, NEW.organization_id, NEW.project_id, NEW.document_id,
                NEW.document_version_id, NEW.analysis_id,
                NEW.source_test_point_batch_id, NEW.ai_task_id, NEW.batch_no,
                NEW.prompt_version_id, NEW.model_config_id, NEW.requested_by,
                NEW.created_at
            ) IS DISTINCT FROM ROW(
                OLD.id, OLD.organization_id, OLD.project_id, OLD.document_id,
                OLD.document_version_id, OLD.analysis_id,
                OLD.source_test_point_batch_id, OLD.ai_task_id, OLD.batch_no,
                OLD.prompt_version_id, OLD.model_config_id, OLD.requested_by,
                OLD.created_at
            ) THEN
                RAISE EXCEPTION 'test case generation batch source identity is immutable'
                    USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_test_case_generation_batches_identity_immutable
        BEFORE UPDATE OR DELETE ON test_case_generation_batches
        FOR EACH ROW EXECUTE FUNCTION protect_test_case_generation_batch_identity();
        """
    )

    op.execute(
        """
        CREATE FUNCTION reject_test_point_snapshot_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'test point snapshots are immutable'
                USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_test_point_snapshots_append_only
        BEFORE UPDATE OR DELETE ON test_point_snapshots
        FOR EACH ROW EXECUTE FUNCTION reject_test_point_snapshot_mutation();
        """
    )

    op.execute(
        """
        CREATE FUNCTION protect_test_case_generation_item_identity() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'test case generation items cannot be physically deleted'
                    USING ERRCODE = '55000';
            END IF;
            IF ROW(
                NEW.id, NEW.organization_id, NEW.project_id,
                NEW.test_case_generation_batch_id, NEW.test_point_snapshot_id,
                NEW.created_at
            ) IS DISTINCT FROM ROW(
                OLD.id, OLD.organization_id, OLD.project_id,
                OLD.test_case_generation_batch_id, OLD.test_point_snapshot_id,
                OLD.created_at
            ) THEN
                RAISE EXCEPTION 'test case generation item source identity is immutable'
                    USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_test_case_generation_items_identity_immutable
        BEFORE UPDATE OR DELETE ON test_case_generation_items
        FOR EACH ROW EXECUTE FUNCTION protect_test_case_generation_item_identity();
        """
    )

    op.execute(
        """
        CREATE FUNCTION protect_test_case_identity() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'test cases must be soft deleted'
                    USING ERRCODE = '55000';
            END IF;
            IF ROW(
                NEW.id, NEW.organization_id, NEW.project_id,
                NEW.test_case_generation_batch_id, NEW.generation_item_id,
                NEW.test_point_snapshot_id, NEW.case_key, NEW.created_at
            ) IS DISTINCT FROM ROW(
                OLD.id, OLD.organization_id, OLD.project_id,
                OLD.test_case_generation_batch_id, OLD.generation_item_id,
                OLD.test_point_snapshot_id, OLD.case_key, OLD.created_at
            ) THEN
                RAISE EXCEPTION 'test case source identity is immutable'
                    USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_test_cases_identity_immutable
        BEFORE UPDATE OR DELETE ON test_cases
        FOR EACH ROW EXECUTE FUNCTION protect_test_case_identity();
        """
    )

    op.execute(
        """
        CREATE FUNCTION reject_test_case_version_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'test case versions are append-only'
                USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_test_case_versions_append_only
        BEFORE UPDATE OR DELETE ON test_case_versions
        FOR EACH ROW EXECUTE FUNCTION reject_test_case_version_mutation();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_test_case_versions_append_only ON test_case_versions"
    )
    op.execute("DROP FUNCTION IF EXISTS reject_test_case_version_mutation()")
    op.execute("DROP TRIGGER IF EXISTS trg_test_cases_identity_immutable ON test_cases")
    op.execute("DROP FUNCTION IF EXISTS protect_test_case_identity()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_test_case_generation_items_identity_immutable "
        "ON test_case_generation_items"
    )
    op.execute("DROP FUNCTION IF EXISTS protect_test_case_generation_item_identity()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_test_point_snapshots_append_only ON test_point_snapshots"
    )
    op.execute("DROP FUNCTION IF EXISTS reject_test_point_snapshot_mutation()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_test_case_generation_batches_identity_immutable "
        "ON test_case_generation_batches"
    )
    op.execute("DROP FUNCTION IF EXISTS protect_test_case_generation_batch_identity()")

    op.drop_constraint(
        "fk_test_cases_current_version_scope",
        "test_cases",
        type_="foreignkey",
    )
    op.drop_index("ix_test_case_versions_case_created", table_name="test_case_versions")
    op.drop_table("test_case_versions")
    op.drop_index("ix_test_cases_generation_item_created", table_name="test_cases")
    op.drop_index("ix_test_cases_batch_status_created", table_name="test_cases")
    op.drop_table("test_cases")
    op.drop_index(
        "ix_test_case_generation_items_batch_status",
        table_name="test_case_generation_items",
    )
    op.drop_table("test_case_generation_items")
    op.drop_index("ix_test_point_snapshots_batch_created", table_name="test_point_snapshots")
    op.drop_table("test_point_snapshots")
    op.drop_index(
        "ix_test_case_generation_batches_source_created",
        table_name="test_case_generation_batches",
    )
    op.drop_index(
        "ix_test_case_generation_batches_project_created",
        table_name="test_case_generation_batches",
    )
    op.drop_table("test_case_generation_batches")

    op.drop_constraint(
        "fk_test_point_generation_batches_analysis_source_chain",
        "test_point_generation_batches",
        type_="foreignkey",
    )
    op.drop_constraint(
        "uq_test_points_source_batch_scope",
        "test_points",
        type_="unique",
    )
    op.drop_constraint(
        "uq_test_point_generation_batches_source_chain",
        "test_point_generation_batches",
        type_="unique",
    )
    op.drop_constraint(
        "uq_requirement_analyses_source_chain",
        "requirement_analyses",
        type_="unique",
    )
