"""Track emergency revocation state for AI provider credentials.

Revision ID: 0011_provider_credential_revocation
Revises: 0010_req_analysis_finalize
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0011_provider_credential_revocation"
down_revision: Union[str, None] = "0010_req_analysis_finalize"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "ai_provider_configs",
        sa.Column("credential_revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "ai_provider_configs",
        sa.Column("credential_revoked_by", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "ai_provider_configs",
        sa.Column("credential_revocation_reason", sa.Text(), nullable=True),
    )
    op.create_foreign_key(
        "fk_ai_provider_configs_credential_revoked_by",
        "ai_provider_configs",
        "users",
        ["credential_revoked_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_ai_provider_configs_credential_revoked_at",
        "ai_provider_configs",
        ["credential_revoked_at"],
        postgresql_where=sa.text("credential_revoked_at IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_ai_provider_configs_credential_revoked_at",
        table_name="ai_provider_configs",
    )
    op.drop_constraint(
        "fk_ai_provider_configs_credential_revoked_by",
        "ai_provider_configs",
        type_="foreignkey",
    )
    op.drop_column("ai_provider_configs", "credential_revocation_reason")
    op.drop_column("ai_provider_configs", "credential_revoked_by")
    op.drop_column("ai_provider_configs", "credential_revoked_at")
