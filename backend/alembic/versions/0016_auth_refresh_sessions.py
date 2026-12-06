"""Add hashed refresh credentials to server-side user sessions.

Revision ID: 0016_auth_refresh_sessions
Revises: 0015_project_restore_state
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016_auth_refresh_sessions"
down_revision: str | None = "0015_project_restore_state"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "user_sessions",
        sa.Column("refresh_token_hash", sa.CHAR(length=64), nullable=True),
    )
    op.create_unique_constraint(
        "uq_user_sessions_refresh_token_hash", "user_sessions", ["refresh_token_hash"]
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_user_sessions_refresh_token_hash", "user_sessions", type_="unique"
    )
    op.drop_column("user_sessions", "refresh_token_hash")
