"""Persist process-level AI Worker liveness for operational monitoring.

Revision ID: 0012_ai_worker_heartbeat
Revises: 0011_provider_cred_revoke
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0012_ai_worker_heartbeat"
down_revision: Union[str, None] = "0011_provider_cred_revoke"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ai_worker_heartbeats",
        sa.Column("worker_id", sa.String(length=120), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default="active",
            nullable=False,
        ),
        sa.Column("process_id", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('active', 'stopped')",
            name="ck_ai_worker_heartbeats_status",
        ),
        sa.PrimaryKeyConstraint("worker_id", name="pk_ai_worker_heartbeats"),
    )
    op.create_index(
        "ix_ai_worker_heartbeats_last_seen",
        "ai_worker_heartbeats",
        ["last_seen_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_ai_worker_heartbeats_last_seen",
        table_name="ai_worker_heartbeats",
    )
    op.drop_table("ai_worker_heartbeats")
