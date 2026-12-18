"""Scope prompt template codes by business type.

Revision ID: 0017_prompt_business_type_scope
Revises: 0016_auth_refresh_sessions
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0017_prompt_business_type_scope"
down_revision: str | None = "0016_auth_refresh_sessions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The previous indexes enforced a stricter uniqueness rule (organization +
    # code, or system code). Replacing them with business-type-scoped indexes
    # cannot create duplicates during migration and does not modify prompt data.
    op.drop_index("uq_prompt_templates_org_code", table_name="prompt_templates")
    op.drop_index("uq_prompt_templates_system_code", table_name="prompt_templates")
    op.create_index(
        "uq_prompt_templates_system_business_code",
        "prompt_templates",
        ["business_type", "code"],
        unique=True,
        postgresql_where=sa.text("organization_id IS NULL"),
    )
    op.create_index(
        "uq_prompt_templates_org_business_code",
        "prompt_templates",
        ["organization_id", "business_type", "code"],
        unique=True,
        postgresql_where=sa.text("organization_id IS NOT NULL"),
    )


def downgrade() -> None:
    # A downgrade can only restore the old, stricter rule if no two templates
    # now share a code across business types in the same scope.
    op.drop_index(
        "uq_prompt_templates_org_business_code", table_name="prompt_templates"
    )
    op.drop_index(
        "uq_prompt_templates_system_business_code", table_name="prompt_templates"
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
