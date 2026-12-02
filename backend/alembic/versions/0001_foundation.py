"""Initialize empty V2.0 PostgreSQL schema baseline.

Revision ID: 0001_foundation
Revises:
Create Date: 2026-12-02
"""

from typing import Sequence, Union

revision: str = "0001_foundation"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Domain tables are introduced in later, separately reviewable migrations.
    pass


def downgrade() -> None:
    # No domain objects are created by the foundation revision.
    pass
