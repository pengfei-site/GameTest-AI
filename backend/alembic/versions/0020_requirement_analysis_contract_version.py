"""Add explicit requirement analysis business contract identity.

Revision ID: 0020_requirement_analysis_contract_version
Revises: 0019_ai_task_snapshot_immutable
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "0020_requirement_analysis_contract_version"
down_revision: str | None = "0019_ai_task_snapshot_immutable"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column(
        "requirement_analyses",
        sa.Column("analysis_contract_version", sa.String(length=80), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("requirement_analyses", "analysis_contract_version")
