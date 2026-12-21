"""Merge AI configuration audit and batch case numbering migration heads.

Revision ID: 0022_merge_ai_audit_batch_case_numbering
Revises: 0010_ai_configuration_audit, 0021_batch_case_numbering
"""

from collections.abc import Sequence

revision: str = "0022_merge_ai_audit_batch_case_numbering"
down_revision: tuple[str, str] = (
    "0010_ai_configuration_audit",
    "0021_batch_case_numbering",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
