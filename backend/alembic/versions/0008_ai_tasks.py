"""Create durable AI task, attempt, event, outbox and idempotency records.

Revision ID: 0008_ai_tasks
Revises: 0007_ai_config
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0008_ai_tasks"
down_revision: str | None = "0007_ai_config"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "ai_tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid()),
        sa.Column("task_type", sa.String(60), nullable=False),
        sa.Column("status", sa.String(24), server_default="queued", nullable=False),
        sa.Column("idempotency_key", sa.String(160), nullable=False),
        sa.Column("business_type", sa.String(60), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("model_config_id", sa.Uuid(), nullable=False),
        sa.Column("prompt_version_id", sa.Uuid(), nullable=False),
        sa.Column(
            "execution_snapshot",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "available_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("progress_current", sa.Integer(), server_default="0", nullable=False),
        sa.Column("progress_total", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cancel_requested_at", sa.DateTime(timezone=True)),
        sa.Column("error_code", sa.String(80)),
        sa.Column("error_message", sa.Text()),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "task_type IN ('requirement_analysis', 'test_point_generation', "
            "'test_case_generation', 'validation')",
            name="ck_ai_tasks_task_type",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'partial', "
            "'failed', 'cancel_requested', 'cancelled')",
            name="ck_ai_tasks_status",
        ),
        sa.CheckConstraint(
            "progress_current >= 0 AND progress_total >= 0", name="ck_ai_tasks_progress_nonnegative"
        ),
        sa.CheckConstraint(
            "btrim(idempotency_key) <> ''", name="ck_ai_tasks_idempotency_key_nonempty"
        ),
        sa.CheckConstraint("btrim(business_type) <> ''", name="ck_ai_tasks_business_type_nonempty"),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_ai_tasks_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="fk_ai_tasks_project_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["model_config_id", "organization_id"],
            ["ai_model_configs.id", "ai_model_configs.organization_id"],
            name="fk_ai_tasks_model_scope",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["prompt_version_id"],
            ["prompt_versions.id"],
            name="fk_ai_tasks_prompt_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_ai_tasks_created_by_users", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ai_tasks"),
        sa.UniqueConstraint("id", "organization_id", name="uq_ai_tasks_scope"),
    )
    op.create_index(
        "ix_ai_tasks_org_status_created", "ai_tasks", ["organization_id", "status", "created_at"]
    )
    op.create_index("ix_ai_tasks_status_created", "ai_tasks", ["status", "created_at"])
    op.create_index("ix_ai_tasks_available", "ai_tasks", ["status", "available_at"])

    op.create_table(
        "ai_task_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), server_default="running", nullable=False),
        sa.Column("worker_id", sa.String(120)),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("error_code", sa.String(80)),
        sa.Column("error_message", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("attempt_no >= 1", name="ck_ai_task_attempts_attempt_no_positive"),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'failed', 'cancelled')",
            name="ck_ai_task_attempts_status",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["ai_tasks.id"],
            name="fk_ai_task_attempts_task_id_ai_tasks",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ai_task_attempts"),
        sa.UniqueConstraint("task_id", "attempt_no", name="uq_ai_task_attempts_task_no"),
    )
    op.create_index("ix_ai_task_attempts_task_status", "ai_task_attempts", ["task_id", "status"])
    op.create_index("ix_ai_task_attempts_lease", "ai_task_attempts", ["status", "lease_until"])
    op.create_index(
        "uq_ai_task_attempts_one_running",
        "ai_task_attempts",
        ["task_id"],
        unique=True,
        postgresql_where=sa.text("status = 'running'"),
    )

    op.create_table(
        "ai_task_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("sequence_no", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.String(80), nullable=False),
        sa.Column(
            "payload", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("sequence_no >= 1", name="ck_ai_task_events_sequence_positive"),
        sa.ForeignKeyConstraint(
            ["task_id"],
            ["ai_tasks.id"],
            name="fk_ai_task_events_task_id_ai_tasks",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ai_task_events"),
        sa.UniqueConstraint("task_id", "sequence_no", name="uq_ai_task_events_task_sequence"),
    )
    op.create_index("ix_ai_task_events_task_created", "ai_task_events", ["task_id", "created_at"])

    op.create_table(
        "outbox_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(80), nullable=False),
        sa.Column(
            "payload", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("dispatched_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "status IN ('pending', 'dispatching', 'dispatched', 'failed')",
            name="ck_outbox_events_status",
        ),
        sa.CheckConstraint("attempt_count >= 0", name="ck_outbox_events_attempt_count_nonnegative"),
        sa.ForeignKeyConstraint(
            ["task_id", "organization_id"],
            ["ai_tasks.id", "ai_tasks.organization_id"],
            name="fk_outbox_events_task_scope",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_outbox_events"),
        sa.UniqueConstraint("task_id", "event_type", name="uq_outbox_events_task_type"),
    )
    op.create_index("ix_outbox_events_dispatch", "outbox_events", ["status", "next_attempt_at"])
    op.create_index("ix_outbox_events_lease", "outbox_events", ["status", "lease_until"])

    op.create_table(
        "idempotency_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("endpoint_key", sa.String(160), nullable=False),
        sa.Column("idempotency_key", sa.String(160), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=False),
        sa.Column(
            "response_body",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("resource_type", sa.String(60), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "length(request_hash) = 64 AND request_hash !~ '[^0-9a-f]'",
            name="ck_idempotency_records_request_hash_format",
        ),
        sa.CheckConstraint(
            "response_status >= 100 AND response_status <= 599",
            name="ck_idempotency_records_response_status",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_idempotency_records_organization",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_idempotency_records_actor",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_idempotency_records"),
        sa.UniqueConstraint(
            "organization_id",
            "actor_user_id",
            "endpoint_key",
            "idempotency_key",
            name="uq_idempotency_records_scope",
        ),
    )
    op.create_index("ix_idempotency_records_expires", "idempotency_records", ["expires_at"])

    op.execute("""
    CREATE FUNCTION reject_ai_task_event_mutation() RETURNS trigger
    LANGUAGE plpgsql AS 'BEGIN
        RAISE EXCEPTION ''AI task events are append-only'' USING ERRCODE = ''55000'';
    END;'
    """)
    op.execute("""
    CREATE TRIGGER trg_ai_task_events_append_only
    BEFORE UPDATE OR DELETE ON ai_task_events
    FOR EACH ROW EXECUTE FUNCTION reject_ai_task_event_mutation()
    """)

    op.create_foreign_key(
        "fk_requirement_analyses_ai_task",
        "requirement_analyses",
        "ai_tasks",
        ["ai_task_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_requirement_analyses_prompt_version",
        "requirement_analyses",
        "prompt_versions",
        ["prompt_version_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.execute("""
    INSERT INTO permissions (id, code, description)
    VALUES
        (gen_random_uuid(), 'ai_task.read', 'Read AI tasks and events'),
        (gen_random_uuid(), 'ai_task.create', 'Create AI tasks'),
        (gen_random_uuid(), 'ai_task.cancel', 'Cancel AI tasks')
    ON CONFLICT (code) DO NOTHING
    """)
    op.execute("""
    INSERT INTO role_permissions (role_id, permission_id)
    SELECT roles.id, permissions.id
    FROM roles
    CROSS JOIN permissions
    WHERE roles.organization_id IS NULL
      AND roles.code IN ('owner', 'admin', 'test_lead')
      AND permissions.code IN ('ai_task.read', 'ai_task.create', 'ai_task.cancel')
    ON CONFLICT DO NOTHING
    """)

    op.create_foreign_key(
        "fk_requirement_analyses_model_config",
        "requirement_analyses",
        "ai_model_configs",
        ["model_config_id", "organization_id"],
        ["id", "organization_id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.execute("""
    DELETE FROM role_permissions
    WHERE permission_id IN (
        SELECT id FROM permissions
        WHERE code IN ('ai_task.read', 'ai_task.create', 'ai_task.cancel')
    )
    """)
    op.execute(
        "DELETE FROM permissions WHERE code IN ('ai_task.read', 'ai_task.create', 'ai_task.cancel')"
    )
    op.drop_constraint(
        "fk_requirement_analyses_model_config", "requirement_analyses", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_requirement_analyses_prompt_version", "requirement_analyses", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_requirement_analyses_ai_task", "requirement_analyses", type_="foreignkey"
    )
    op.execute("DROP TRIGGER IF EXISTS trg_ai_task_events_append_only ON ai_task_events")
    op.execute("DROP FUNCTION IF EXISTS reject_ai_task_event_mutation()")
    op.drop_index("ix_idempotency_records_expires", table_name="idempotency_records")
    op.drop_table("idempotency_records")
    op.drop_index("ix_outbox_events_lease", table_name="outbox_events")
    op.drop_index("ix_outbox_events_dispatch", table_name="outbox_events")
    op.drop_table("outbox_events")
    op.drop_index("ix_ai_task_events_task_created", table_name="ai_task_events")
    op.drop_table("ai_task_events")
    op.drop_index("uq_ai_task_attempts_one_running", table_name="ai_task_attempts")
    op.drop_index("ix_ai_task_attempts_lease", table_name="ai_task_attempts")
    op.drop_index("ix_ai_task_attempts_task_status", table_name="ai_task_attempts")
    op.drop_table("ai_task_attempts")
    op.drop_index("ix_ai_tasks_available", table_name="ai_tasks")
    op.drop_index("ix_ai_tasks_status_created", table_name="ai_tasks")
    op.drop_index("ix_ai_tasks_org_status_created", table_name="ai_tasks")
    op.drop_table("ai_tasks")
