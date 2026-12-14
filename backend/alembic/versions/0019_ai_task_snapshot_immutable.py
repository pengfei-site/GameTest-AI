"""Protect persisted AI task execution snapshots from mutation.

Revision ID: 0019_ai_task_snapshot_immutable
Revises: 0018_question_clarify_rev
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0019_ai_task_snapshot_immutable"
down_revision: str | None = "0018_question_clarify_rev"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION reject_ai_task_execution_snapshot_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF OLD.execution_snapshot IS DISTINCT FROM NEW.execution_snapshot THEN
                RAISE EXCEPTION
                    'AITask execution_snapshot is immutable after task creation'
                    USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_ai_tasks_execution_snapshot_immutable
        BEFORE UPDATE OF execution_snapshot ON ai_tasks
        FOR EACH ROW
        EXECUTE FUNCTION reject_ai_task_execution_snapshot_mutation()
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_ai_tasks_execution_snapshot_immutable ON ai_tasks"
    )
    op.execute("DROP FUNCTION IF EXISTS reject_ai_task_execution_snapshot_mutation()")
