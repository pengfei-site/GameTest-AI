"""Persist complete Requirement Analysis 1.0 clarification questions.

Revision ID: 0021_requirement_question_contract_payload
Revises: 0020_analysis_contract_version
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "0021_requirement_question_contract_payload"
down_revision: str | None = "0020_analysis_contract_version"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Keep legacy columns and rows intact. The nullable JSONB field stores the
    # exact formal Question object only for Requirement Analysis 1.0 records.
    op.add_column(
        "requirement_questions",
        sa.Column(
            "contract_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )
    # The formal contract defines question_id by pattern, not a 100-char cap.
    op.alter_column(
        "requirement_questions",
        "question_key",
        existing_type=sa.String(length=100),
        type_=sa.Text(),
        existing_nullable=False,
    )
    op.drop_constraint(
        "ck_requirement_questions_question_type",
        "requirement_questions",
        type_="check",
    )
    op.create_check_constraint(
        "ck_requirement_questions_question_type",
        "requirement_questions",
        "question_type IS NULL OR question_type IN "
        "('ambiguity', 'missing_information', 'conflict', 'unverifiable', 'dependency', "
        "'requirement_clarification', 'business_rule_confirmation', "
        "'numeric_rule_confirmation', 'state_transition_confirmation', "
        "'exception_handling_confirmation', 'design_confirmation', "
        "'player_value_confirmation', 'scope_confirmation', "
        "'dependency_confirmation', 'non_functional_confirmation', 'data_confirmation')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_requirement_questions_question_type",
        "requirement_questions",
        type_="check",
    )
    op.create_check_constraint(
        "ck_requirement_questions_question_type",
        "requirement_questions",
        "question_type IS NULL OR question_type IN "
        "('ambiguity', 'missing_information', 'conflict', 'unverifiable', 'dependency')",
    )
    op.alter_column(
        "requirement_questions",
        "question_key",
        existing_type=sa.Text(),
        type_=sa.String(length=100),
        existing_nullable=False,
    )
    op.drop_column("requirement_questions", "contract_payload")
