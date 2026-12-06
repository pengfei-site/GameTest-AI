"""Preserve project status across soft delete and support restore.

Revision ID: 0015_project_restore_state
Revises: 0014_test_cases

Legacy compatibility:
Projects already soft-deleted before this migration had their status overwritten
with 'archived'. Their original active/archived state was not recorded and cannot
be reconstructed. Set their restore state to 'active' as the documented fallback.
New soft deletes record the exact pre-delete status.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0015_project_restore_state"
down_revision: Union[str, None] = "0014_test_cases"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("deleted_previous_status", sa.String(length=20), nullable=True),
    )
    # Historical soft-deleted rows had status forced to 'archived'; their prior
    # status is unknowable. Use active as the explicit compatibility default.
    op.execute(
        sa.text(
            "UPDATE projects "
            "SET deleted_previous_status = 'active' "
            "WHERE deleted_at IS NOT NULL"
        )
    )
    op.create_check_constraint(
        "ck_projects_deleted_previous_status",
        "projects",
        "deleted_previous_status IS NULL "
        "OR deleted_previous_status IN ('active', 'archived')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_projects_deleted_previous_status", "projects", type_="check"
    )
    op.drop_column("projects", "deleted_previous_status")
