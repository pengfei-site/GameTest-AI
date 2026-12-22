"""Enforce tenant/provider scoped model code uniqueness.

Revision ID: 0011_ai_model_provider_code_unique
Revises: 0022_merge_ai_audit_batch_case_numbering
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0011_ai_model_provider_code_unique"
down_revision: str | None = "0022_merge_ai_audit_batch_case_numbering"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    # Fail safely rather than silently deleting or rewriting existing model records.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM ai_model_configs
                WHERE model_code <> regexp_replace(
                    model_code, '^[[:space:]]+|[[:space:]]+        END;
        $$
        """
    )
    op.create_check_constraint(
        "ck_ai_model_configs_model_code_trimmed",
        "ai_model_configs",
        "model_code = regexp_replace(model_code, '^[[:space:]]+|[[:space:]]+        "ai_model_configs",
        ["organization_id", "provider_config_id", "model_code"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_ai_model_configs_org_provider_model_code",
        "ai_model_configs",
        type_="unique",
    )
    op.drop_constraint(
        "ck_ai_model_configs_model_code_trimmed",
        "ai_model_configs",
        type_="check",
    )
, '', 'g'
                )
            ) THEN
                RAISE EXCEPTION
                    'Cannot add model code uniqueness: non-normalized model_code values exist; reconcile them first';
            END IF;

            IF EXISTS (
                SELECT 1
                FROM ai_model_configs
                GROUP BY
                    organization_id,
                    provider_config_id,
                    regexp_replace(model_code, '^[[:space:]]+|[[:space:]]+        END;
        $$
        """
    )
    op.create_unique_constraint(
        "uq_ai_model_configs_org_provider_model_code",
        "ai_model_configs",
        ["organization_id", "provider_config_id", "model_code"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_ai_model_configs_org_provider_model_code",
        "ai_model_configs",
        type_="unique",
    )
, '', 'g')
                HAVING COUNT(*) > 1
            ) THEN
                RAISE EXCEPTION
                    'Cannot add model code uniqueness: duplicate organization/provider/model_code rows exist';
            END IF;
        END;
        $$
        """
    )
    op.create_unique_constraint(
        "uq_ai_model_configs_org_provider_model_code",
        "ai_model_configs",
        ["organization_id", "provider_config_id", "model_code"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_ai_model_configs_org_provider_model_code",
        "ai_model_configs",
        type_="unique",
    )
, '', 'g')",
    )
    op.create_unique_constraint(
        "uq_ai_model_configs_org_provider_model_code",
        "ai_model_configs",
        ["organization_id", "provider_config_id", "model_code"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_ai_model_configs_org_provider_model_code",
        "ai_model_configs",
        type_="unique",
    )
, '', 'g'
                )
            ) THEN
                RAISE EXCEPTION
                    'Cannot add model code uniqueness: non-normalized model_code values exist; reconcile them first';
            END IF;

            IF EXISTS (
                SELECT 1
                FROM ai_model_configs
                GROUP BY
                    organization_id,
                    provider_config_id,
                    regexp_replace(model_code, '^[[:space:]]+|[[:space:]]+        END;
        $$
        """
    )
    op.create_unique_constraint(
        "uq_ai_model_configs_org_provider_model_code",
        "ai_model_configs",
        ["organization_id", "provider_config_id", "model_code"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_ai_model_configs_org_provider_model_code",
        "ai_model_configs",
        type_="unique",
    )
, '', 'g')
                HAVING COUNT(*) > 1
            ) THEN
                RAISE EXCEPTION
                    'Cannot add model code uniqueness: duplicate organization/provider/model_code rows exist';
            END IF;
        END;
        $$
        """
    )
    op.create_unique_constraint(
        "uq_ai_model_configs_org_provider_model_code",
        "ai_model_configs",
        ["organization_id", "provider_config_id", "model_code"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_ai_model_configs_org_provider_model_code",
        "ai_model_configs",
        type_="unique",
    )
