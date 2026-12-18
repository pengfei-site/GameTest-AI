"""Create AI provider and immutable prompt configuration.

Revision ID: 0007_ai_config
Revises: 0006_requirements
"""

from collections.abc import Sequence
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0007_ai_config"
down_revision: str | None = "0006_requirements"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "ai_provider_catalog",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(60), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("adapter_key", sa.String(80), nullable=False),
        sa.Column(
            "capabilities",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("is_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("length(code) > 0", name="ck_ai_provider_catalog_code_nonempty"),
        sa.CheckConstraint(
            "length(adapter_key) > 0", name="ck_ai_provider_catalog_adapter_key_nonempty"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ai_provider_catalog"),
        sa.UniqueConstraint("code", name="uq_ai_provider_catalog_code"),
    )
    op.bulk_insert(
        sa.table(
            "ai_provider_catalog",
            sa.column("id", sa.Uuid()),
            sa.column("code", sa.String()),
            sa.column("display_name", sa.String()),
            sa.column("adapter_key", sa.String()),
            sa.column("capabilities", postgresql.JSONB()),
            sa.column("is_enabled", sa.Boolean()),
        ),
        [
            {
                "id": uuid4(),
                "code": "openai_compatible",
                "display_name": "OpenAI-compatible API",
                "adapter_key": "openai_compatible",
                "capabilities": {"chat_completions": True, "json_mode": True},
                "is_enabled": True,
            },
        ],
    )

    op.create_table(
        "ai_provider_configs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("provider_catalog_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("base_url", sa.Text()),
        sa.Column("credential_secret_ref", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('active', 'disabled', 'error')", name="ck_ai_provider_configs_status"
        ),
        sa.CheckConstraint(
            "btrim(credential_secret_ref) <> ''",
            name="ck_ai_provider_configs_credential_secret_ref_nonempty",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_ai_provider_configs_created_by",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_ai_provider_configs_organization",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["provider_catalog_id"],
            ["ai_provider_catalog.id"],
            name="fk_ai_provider_configs_catalog",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ai_provider_configs"),
        sa.UniqueConstraint("id", "organization_id", name="uq_ai_provider_configs_scope"),
    )
    op.create_index(
        "ix_ai_provider_configs_org_status", "ai_provider_configs", ["organization_id", "status"]
    )

    op.create_table(
        "ai_model_configs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("provider_config_id", sa.Uuid(), nullable=False),
        sa.Column("model_code", sa.String(160), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column(
            "parameters", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column(
            "capabilities",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("is_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "btrim(model_code) <> ''", name="ck_ai_model_configs_model_code_nonempty"
        ),
        sa.CheckConstraint(
            "btrim(display_name) <> ''", name="ck_ai_model_configs_display_name_nonempty"
        ),
        sa.ForeignKeyConstraint(
            ["provider_config_id", "organization_id"],
            ["ai_provider_configs.id", "ai_provider_configs.organization_id"],
            name="fk_ai_model_configs_provider_scope",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ai_model_configs"),
        sa.UniqueConstraint("id", "organization_id", name="uq_ai_model_configs_scope"),
    )
    op.create_index(
        "ix_ai_model_configs_org_provider",
        "ai_model_configs",
        ["organization_id", "provider_config_id"],
    )

    op.create_table(
        "prompt_templates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid()),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("business_type", sa.String(60), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("btrim(code) <> ''", name="ck_prompt_templates_code_nonempty"),
        sa.CheckConstraint(
            "business_type IN ('requirement_analysis', 'test_point_generation', "
            "'test_case_generation', 'validation')",
            name="ck_prompt_templates_business_type",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_prompt_templates_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_prompt_templates"),
        sa.UniqueConstraint("id", "organization_id", name="uq_prompt_templates_scope"),
    )
    op.create_index(
        "uq_prompt_templates_system_code",
        "prompt_templates",
        ["code"],
        unique=True,
        postgresql_where=sa.text("organization_id IS NULL"),
    )
    op.create_index(
        "uq_prompt_templates_org_code",
        "prompt_templates",
        ["organization_id", "code"],
        unique=True,
        postgresql_where=sa.text("organization_id IS NOT NULL"),
    )

    op.create_table(
        "prompt_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid()),
        sa.Column("prompt_template_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("template_text", sa.Text(), nullable=False),
        sa.Column(
            "variables_schema",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "output_schema",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("change_summary", sa.Text()),
        sa.Column("created_by", sa.Uuid()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("version_no >= 1", name="ck_prompt_versions_version_positive"),
        sa.CheckConstraint(
            "btrim(template_text) <> ''", name="ck_prompt_versions_template_text_nonempty"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_prompt_versions_created_by", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["prompt_template_id"],
            ["prompt_templates.id"],
            name="fk_prompt_versions_template",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["prompt_template_id", "organization_id"],
            ["prompt_templates.id", "prompt_templates.organization_id"],
            name="fk_prompt_versions_template_scope",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_prompt_versions"),
        sa.UniqueConstraint(
            "prompt_template_id", "version_no", name="uq_prompt_versions_template_version"
        ),
        sa.UniqueConstraint("id", "organization_id", name="uq_prompt_versions_scope"),
    )
    op.create_index(
        "ix_prompt_versions_template_created",
        "prompt_versions",
        ["prompt_template_id", "version_no"],
    )

    op.execute("""
    CREATE FUNCTION reject_ai_prompt_version_mutation() RETURNS trigger
    LANGUAGE plpgsql AS 'BEGIN
        RAISE EXCEPTION ''prompt versions are immutable'' USING ERRCODE = ''55000'';
    END;'
    """)
    op.execute("""
    CREATE TRIGGER trg_prompt_versions_immutable
    BEFORE UPDATE OR DELETE ON prompt_versions
    FOR EACH ROW EXECUTE FUNCTION reject_ai_prompt_version_mutation()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_prompt_versions_immutable ON prompt_versions")
    op.execute("DROP FUNCTION IF EXISTS reject_ai_prompt_version_mutation()")
    op.drop_index("ix_prompt_versions_template_created", table_name="prompt_versions")
    op.drop_table("prompt_versions")
    op.drop_index("uq_prompt_templates_org_code", table_name="prompt_templates")
    op.drop_index("uq_prompt_templates_system_code", table_name="prompt_templates")
    op.drop_table("prompt_templates")
    op.drop_index("ix_ai_model_configs_org_provider", table_name="ai_model_configs")
    op.drop_table("ai_model_configs")
    op.drop_index("ix_ai_provider_configs_org_status", table_name="ai_provider_configs")
    op.drop_table("ai_provider_configs")
    op.drop_table("ai_provider_catalog")
