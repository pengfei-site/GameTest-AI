"""Protect AI task execution snapshots from database-level mutation.

Revision ID: 0023_ai_task_execution_snapshot_immutable
Revises: 0022_merge_ai_audit_batch_case_numbering
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0023_ai_task_execution_snapshot_immutable"
down_revision: str | None = "0022_merge_ai_audit_batch_case_numbering"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
    CREATE FUNCTION reject_ai_task_execution_snapshot_mutation() RETURNS trigger
    LANGUAGE plpgsql AS 'BEGIN
        IF OLD.execution_snapshot IS DISTINCT FROM NEW.execution_snapshot THEN
            RAISE EXCEPTION ''AI task execution snapshot is immutable''
                USING ERRCODE = ''55000'';
        END IF;
        RETURN NEW;
    END;'
    """)
    op.execute("""
    CREATE TRIGGER trg_ai_tasks_execution_snapshot_immutable
    BEFORE UPDATE OF execution_snapshot ON ai_tasks
    FOR EACH ROW EXECUTE FUNCTION reject_ai_task_execution_snapshot_mutation()
    """)


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_ai_tasks_execution_snapshot_immutable ON ai_tasks"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS reject_ai_task_execution_snapshot_mutation()"
    )
