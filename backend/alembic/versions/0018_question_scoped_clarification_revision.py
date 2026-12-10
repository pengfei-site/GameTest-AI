"""Scope clarification event revisions to individual questions.

Revision ID: 0018_question_clarification_revision
Revises: 0017_requirement_question_v2
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0018_question_clarification_revision"
down_revision: str | None = "0017_requirement_question_v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.drop_constraint(
        "uq_question_resolution_events_analysis_revision",
        "question_resolution_events",
        type_="unique",
    )
    op.drop_index(
        "ix_question_resolution_events_question_revision",
        table_name="question_resolution_events",
    )
    op.create_unique_constraint(
        "uq_question_resolution_events_question_revision",
        "question_resolution_events",
        ["question_id", "revision_no"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_question_resolution_events_question_revision",
        "question_resolution_events",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_question_resolution_events_analysis_revision",
        "question_resolution_events",
        ["analysis_id", "revision_no"],
    )
    op.create_index(
        "ix_question_resolution_events_question_revision",
        "question_resolution_events",
        ["question_id", "revision_no"],
        unique=False,
    )
