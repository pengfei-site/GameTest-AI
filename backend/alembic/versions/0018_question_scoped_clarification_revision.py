"""Scope clarification event revisions to individual questions.

Revision ID: 0018_question_clarify_rev
Revises: 0017_requirement_question_v2
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0018_question_clarify_rev"
down_revision: str | None = "0017_requirement_question_v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def _restore_event_immutability_trigger() -> None:
    op.execute(
        """
        CREATE TRIGGER trg_question_resolution_events_immutable
        BEFORE UPDATE OR DELETE ON question_resolution_events
        FOR EACH ROW EXECUTE FUNCTION reject_requirement_history_mutation()
        """
    )


def upgrade() -> None:
    # Remove the analysis-wide uniqueness rule before converting historical
    # event numbers to independent per-question sequences.
    op.drop_constraint(
        "uq_question_resolution_events_analysis_revision",
        "question_resolution_events",
        type_="unique",
    )
    op.drop_index(
        "ix_question_resolution_events_question_revision",
        table_name="question_resolution_events",
    )

    # Events are append-only at runtime. Temporarily remove the database trigger
    # only inside this schema migration so legacy global sequence numbers can be
    # normalized without changing event identity or content.
    op.execute(
        "DROP TRIGGER trg_question_resolution_events_immutable "
        "ON question_resolution_events"
    )
    op.execute(
        """
        WITH ranked_events AS (
            SELECT
                id,
                row_number() OVER (
                    PARTITION BY question_id
                    ORDER BY revision_no, created_at, id
                ) AS question_revision
            FROM question_resolution_events
        )
        UPDATE question_resolution_events AS event
        SET revision_no = ranked_events.question_revision
        FROM ranked_events
        WHERE event.id = ranked_events.id
        """
    )
    _restore_event_immutability_trigger()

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
    op.execute(
        "DROP TRIGGER trg_question_resolution_events_immutable "
        "ON question_resolution_events"
    )
    op.execute(
        """
        WITH ranked_events AS (
            SELECT
                id,
                row_number() OVER (
                    PARTITION BY analysis_id
                    ORDER BY created_at, revision_no, id
                ) AS analysis_revision
            FROM question_resolution_events
        )
        UPDATE question_resolution_events AS event
        SET revision_no = ranked_events.analysis_revision
        FROM ranked_events
        WHERE event.id = ranked_events.id
        """
    )
    _restore_event_immutability_trigger()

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
