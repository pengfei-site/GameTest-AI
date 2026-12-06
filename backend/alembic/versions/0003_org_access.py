"""Create membership and RBAC tables and seed system roles.

Revision ID: 0003_org_access
Revises: 0002_identity
"""

from collections.abc import Sequence
from uuid import uuid4

import sqlalchemy as sa

from alembic import op

revision: str = "0003_org_access"
down_revision: str | None = "0002_identity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERMISSIONS = [
    ("organization.read", "Read organization"),
    ("organization.update", "Update organization"),
    ("member.invite", "Invite organization members"),
    ("member.remove", "Remove organization members"),
    ("member.role.update", "Change member roles"),
    ("project.read", "Read projects"),
    ("project.create", "Create projects"),
    ("project.update", "Update projects"),
    ("project.delete", "Delete projects"),
    ("requirement.read", "Read requirements"),
    ("requirement.create", "Create requirements"),
    ("requirement.update", "Update requirements"),
    ("test_point.read", "Read test points"),
    ("test_point.generate", "Generate test points"),
    ("test_point.update", "Update test points"),
    ("test_case.read", "Read test cases"),
    ("test_case.generate", "Generate test cases"),
    ("test_case.update", "Update test cases"),
    ("test_case.export", "Export test cases"),
    ("ai_provider.read", "Read AI provider settings"),
    ("ai_provider.manage", "Manage AI provider settings"),
    ("prompt.read", "Read prompt templates"),
    ("prompt.manage", "Manage prompt templates"),
]
ROLE_NAMES = {
    "owner": "Owner",
    "admin": "Admin",
    "test_lead": "Test Lead",
    "tester": "Tester",
    "viewer": "Viewer",
}
ROLE_PERMISSIONS = {
    "owner": {code for code, _ in PERMISSIONS},
    "admin": {code for code, _ in PERMISSIONS if code != "organization.update"},
    "test_lead": {
        code
        for code, _ in PERMISSIONS
        if code.startswith(("project.", "requirement.", "test_point.", "test_case.", "prompt."))
        or code == "organization.read"
    },
    "tester": {
        "organization.read",
        "project.read",
        "requirement.read",
        "test_point.read",
        "test_case.read",
        "test_case.export",
    },
    "viewer": {
        "organization.read",
        "project.read",
        "requirement.read",
        "test_point.read",
        "test_case.read",
    },
}


def upgrade() -> None:
    op.create_table(
        "permissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_permissions"),
        sa.UniqueConstraint("code", name="uq_permissions_code"),
    )
    op.create_table(
        "roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid()),
        sa.Column("code", sa.String(60), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("is_system", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            (
                "(is_system = true AND organization_id IS NULL) "
                "OR (is_system = false AND organization_id IS NOT NULL)"
            ),
            name="ck_roles_system_scope",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_roles_organization_id_organizations",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_roles"),
    )
    op.create_index(
        "uq_roles_system_code",
        "roles",
        ["code"],
        unique=True,
        postgresql_where=sa.text("organization_id IS NULL"),
    )
    op.create_index(
        "uq_roles_org_code",
        "roles",
        ["organization_id", "code"],
        unique=True,
        postgresql_where=sa.text("organization_id IS NOT NULL"),
    )
    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("permission_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["permission_id"],
            ["permissions.id"],
            name="fk_role_permissions_permission_id_permissions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"], ["roles.id"], name="fk_role_permissions_role_id_roles", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("role_id", "permission_id", name="pk_role_permissions"),
    )
    op.create_table(
        "memberships",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(20), server_default="invited", nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('invited', 'active', 'suspended', 'removed')", name="ck_memberships_status"
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name="fk_memberships_organization_id_organizations",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"], ["roles.id"], name="fk_memberships_role_id_roles", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_memberships_user_id_users", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_memberships"),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_memberships_org_user"),
    )
    op.create_index("ix_memberships_user_status", "memberships", ["user_id", "status"])

    permission_ids = {code: uuid4() for code, _ in PERMISSIONS}
    role_ids = {code: uuid4() for code in ROLE_NAMES}
    permissions_table = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("description", sa.Text()),
    )
    roles_table = sa.table(
        "roles",
        sa.column("id", sa.Uuid()),
        sa.column("organization_id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("name", sa.String()),
        sa.column("is_system", sa.Boolean()),
    )
    links_table = sa.table(
        "role_permissions", sa.column("role_id", sa.Uuid()), sa.column("permission_id", sa.Uuid())
    )
    op.bulk_insert(
        permissions_table,
        [{"id": permission_ids[c], "code": c, "description": d} for c, d in PERMISSIONS],
    )
    op.bulk_insert(
        roles_table,
        [
            {
                "id": role_ids[c],
                "organization_id": None,
                "code": c,
                "name": ROLE_NAMES[c],
                "is_system": True,
            }
            for c in ROLE_NAMES
        ],
    )
    op.bulk_insert(
        links_table,
        [
            {"role_id": role_ids[r], "permission_id": permission_ids[p]}
            for r, codes in ROLE_PERMISSIONS.items()
            for p in codes
        ],
    )


def downgrade() -> None:
    op.drop_index("ix_memberships_user_status", table_name="memberships")
    op.drop_table("memberships")
    op.drop_table("role_permissions")
    op.drop_index("uq_roles_org_code", table_name="roles")
    op.drop_index("uq_roles_system_code", table_name="roles")
    op.drop_table("roles")
    op.drop_table("permissions")
