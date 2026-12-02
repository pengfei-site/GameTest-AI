"""Seed organization-scoped AI configuration permissions.

Revision ID: 0009_ai_config_permissions
Revises: 0008_ai_tasks
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0009_ai_config_permissions"
down_revision: Union[str, None] = "0008_ai_tasks"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.execute("""
    INSERT INTO permissions (id, code, description)
    VALUES
        (gen_random_uuid(), 'ai_config.read', 'Read AI provider, model and prompt configuration'),
        (
            gen_random_uuid(),
            'ai_config.manage',
            'Manage AI provider, model and prompt configuration'
        )
    ON CONFLICT (code) DO NOTHING
    """)
    op.execute("""
    INSERT INTO role_permissions (role_id, permission_id)
    SELECT roles.id, permissions.id
    FROM roles
    CROSS JOIN permissions
    WHERE roles.organization_id IS NULL
      AND roles.code IN ('owner', 'admin', 'test_lead')
      AND permissions.code IN ('ai_config.read', 'ai_config.manage')
    ON CONFLICT DO NOTHING
    """)


def downgrade() -> None:
    op.execute("""
    DELETE FROM role_permissions
    WHERE permission_id IN (
        SELECT id FROM permissions
        WHERE code IN ('ai_config.read', 'ai_config.manage')
    )
    """)
    op.execute("""
    DELETE FROM permissions
    WHERE code IN ('ai_config.read', 'ai_config.manage')
    """)
