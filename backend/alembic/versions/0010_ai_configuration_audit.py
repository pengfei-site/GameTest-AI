"""Create append-only AI configuration audit events.

Revision ID: 0010_ai_configuration_audit
Revises: 0009_ai_config_permissions
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0010_ai_configuration_audit"
down_revision: str | None = "0009_ai_config_permissions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "ai_configuration_audit_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("resource_type", sa.String(60), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=False),
        sa.Column("before_snapshot", postgresql.JSONB()),
        sa.Column("after_snapshot", postgresql.JSONB()),
        sa.Column(
            "changed_fields",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("result", sa.String(20), server_default="success", nullable=False),
        sa.Column("request_id", sa.String(120)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "resource_type IN ('provider', 'model', 'prompt_template', 'prompt_version')",
            name="ck_ai_configuration_audit_events_resource_type",
        ),
        sa.CheckConstraint(
            "action IN ("
            "'provider.created', 'provider.updated', 'provider.disabled', 'provider.enabled', "
            "'provider.credentials.replaced', 'provider.credentials.revoked', "
            "'model.created', 'model.updated', 'model.enabled', 'model.disabled', "
            "'prompt_template.created', 'prompt_template.updated', "
            "'prompt_template.enabled', 'prompt_template.disabled', "
            "'prompt_version.created')",
            name="ck_ai_configuration_audit_events_action",
        ),
        sa.CheckConstraint(
            "result IN ('success', 'failure')",
            name="ck_ai_configuration_audit_events_result",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(changed_fields) = 'array'",
            name="ck_ai_configuration_audit_events_changed_fields_array",
        ),
        sa.CheckConstraint(
            "before_snapshot IS NULL OR jsonb_typeof(before_snapshot) = 'object'",
            name="ck_ai_configuration_audit_events_before_snapshot_object",
        ),
        sa.CheckConstraint(
            "after_snapshot IS NULL OR jsonb_typeof(after_snapshot) = 'object'",
            name="ck_ai_configuration_audit_events_after_snapshot_object",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_ai_configuration_audit_events_organization",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_ai_configuration_audit_events_actor",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ai_configuration_audit_events"),
    )
    op.create_index(
        "ix_ai_configuration_audit_events_org_created",
        "ai_configuration_audit_events",
        ["organization_id", sa.text("created_at DESC"), sa.text("id DESC")],
    )
    op.create_index(
        "ix_ai_configuration_audit_events_org_resource_created",
        "ai_configuration_audit_events",
        [
            "organization_id",
            "resource_type",
            "resource_id",
            sa.text("created_at DESC"),
            sa.text("id DESC"),
        ],
    )
    op.create_index(
        "ix_ai_configuration_audit_events_org_actor_created",
        "ai_configuration_audit_events",
        [
            "organization_id",
            "actor_user_id",
            sa.text("created_at DESC"),
            sa.text("id DESC"),
        ],
    )

    op.execute("""
    CREATE FUNCTION reject_ai_configuration_audit_mutation() RETURNS trigger
    LANGUAGE plpgsql AS 'BEGIN
        RAISE EXCEPTION ''AI configuration audit events are append-only''
            USING ERRCODE = ''55000'';
    END;'
    """)
    op.execute("""
    CREATE TRIGGER trg_ai_configuration_audit_events_append_only
    BEFORE UPDATE OR DELETE ON ai_configuration_audit_events
    FOR EACH ROW EXECUTE FUNCTION reject_ai_configuration_audit_mutation()
    """)
    # PostgreSQL grants no table privileges to PUBLIC by default. Keep that
    # invariant explicit so later default-privilege changes cannot expose writes.
    op.execute(
        "REVOKE ALL PRIVILEGES ON TABLE ai_configuration_audit_events FROM PUBLIC"
    )


def downgrade() -> None:
    op.execute("""
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM ai_configuration_audit_events LIMIT 1) THEN
            RAISE EXCEPTION
                'Refusing to downgrade: AI configuration audit events contain history';
        END IF;
    END;
    $$
    """)
    op.execute(
        "DROP TRIGGER IF EXISTS trg_ai_configuration_audit_events_append_only "
        "ON ai_configuration_audit_events"
    )
    op.execute("DROP FUNCTION IF EXISTS reject_ai_configuration_audit_mutation()")
    op.drop_index(
        "ix_ai_configuration_audit_events_org_actor_created",
        table_name="ai_configuration_audit_events",
    )
    op.drop_index(
        "ix_ai_configuration_audit_events_org_resource_created",
        table_name="ai_configuration_audit_events",
    )
    op.drop_index(
        "ix_ai_configuration_audit_events_org_created",
        table_name="ai_configuration_audit_events",
    )
    op.drop_table("ai_configuration_audit_events")
