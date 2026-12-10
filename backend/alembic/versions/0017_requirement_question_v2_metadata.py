"""Persist V2 clarification question metadata without changing legacy rows.

Revision ID: 0017_requirement_question_v2
Revises: 0016_auth_refresh_sessions
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0017_requirement_question_v2"
down_revision: str | None = "0016_auth_refresh_sessions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column(
        "requirement_questions",
        sa.Column("question_type", sa.String(length=40), nullable=True),
    )
    op.add_column(
        "requirement_questions",
        sa.Column(
            "related_rule_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "requirement_questions",
        sa.Column("impact", sa.String(length=20), nullable=True),
    )
    op.add_column(
        "requirement_questions",
        sa.Column("suggested_resolution", sa.Text(), nullable=True),
    )
    op.create_check_constraint(
        "ck_requirement_questions_question_type",
        "requirement_questions",
        "question_type IS NULL OR question_type IN "
        "('ambiguity', 'missing_information', 'conflict', 'unverifiable', 'dependency')",
    )
    op.create_check_constraint(
        "ck_requirement_questions_impact",
        "requirement_questions",
        "impact IS NULL OR impact IN ('high', 'medium', 'low', 'unknown')",
    )
    op.create_check_constraint(
        "ck_requirement_questions_related_rule_ids_array",
        "requirement_questions",
        "jsonb_typeof(related_rule_ids) = 'array'",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_requirement_questions_related_rule_ids_array",
        "requirement_questions",
        type_="check",
    )
    op.drop_constraint(
        "ck_requirement_questions_impact",
        "requirement_questions",
        type_="check",
    )
    op.drop_constraint(
        "ck_requirement_questions_question_type",
        "requirement_questions",
        type_="check",
    )
    op.drop_column("requirement_questions", "suggested_resolution")
    op.drop_column("requirement_questions", "impact")
    op.drop_column("requirement_questions", "related_rule_ids")
    op.drop_column("requirement_questions", "question_type")
