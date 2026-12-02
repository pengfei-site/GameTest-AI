"""Create tenant-scoped stored file metadata.

Revision ID: 0005_files
Revises: 0004_projects
"""
from typing import Sequence, Union
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision: str = "0005_files"
down_revision: Union[str, None] = "0004_projects"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "stored_files",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid()),
        sa.Column("storage_provider", sa.String(30), nullable=False),
        sa.Column("bucket", sa.String(120), nullable=False),
        sa.Column("object_key", sa.Text(), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(160), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.CHAR(64), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("size_bytes >= 0", name="ck_stored_files_size_nonnegative"),
        sa.CheckConstraint("sha256 ~ '^[0-9a-f]{64}
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_stored_files_created_by_users", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_stored_files_organization_id_organizations", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"], ["projects.organization_id", "projects.id"],
            name="fk_stored_files_project_tenant", ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_stored_files"),
        sa.UniqueConstraint("storage_provider", "bucket", "object_key", name="uq_stored_files_object"),
    )

    permissions = [
        ("file.read", "Read organization files"),
        ("file.upload", "Upload organization files"),
        ("file.delete", "Logically delete organization files"),
    ]
    permission_ids = {code: uuid4() for code, _ in permissions}
    permissions_table = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("description", sa.Text()),
    )
    links_table = sa.table(
        "role_permissions",
        sa.column("role_id", sa.Uuid()),
        sa.column("permission_id", sa.Uuid()),
    )
    op.bulk_insert(
        permissions_table,
        [
            {"id": permission_ids[code], "code": code, "description": description}
            for code, description in permissions
        ],
    )

    connection = op.get_bind()
    role_rows = connection.execute(
        sa.text(
            "SELECT id, code FROM roles "
            "WHERE organization_id IS NULL AND code IN "
            "('owner', 'admin', 'test_lead', 'tester', 'viewer')"
        )
    ).all()
    grants = {
        "owner": {"file.read", "file.upload", "file.delete"},
        "admin": {"file.read", "file.upload", "file.delete"},
        "test_lead": {"file.read", "file.upload"},
        "tester": {"file.read"},
        "viewer": {"file.read"},
    }
    op.bulk_insert(
        links_table,
        [
            {"role_id": role.id, "permission_id": permission_ids[permission]}
            for role in role_rows
            for permission in grants[role.code]
        ],
    )


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(
        sa.text(
            "DELETE FROM role_permissions rp USING permissions p "
            "WHERE rp.permission_id = p.id AND p.code IN "
            "('file.read', 'file.upload', 'file.delete')"
        )
    )
    connection.execute(
        sa.text(
            "DELETE FROM permissions WHERE code IN "
            "('file.read', 'file.upload', 'file.delete')"
        )
    )
    op.drop_table("stored_files")
", name="ck_stored_files_sha256_format"),
        sa.CheckConstraint("status IN ('pending', 'available', 'deleted', 'failed')", name="ck_stored_files_status"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_stored_files_created_by_users", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_stored_files_organization_id_organizations", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"], ["projects.organization_id", "projects.id"],
            name="fk_stored_files_project_tenant", ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_stored_files"),
        sa.UniqueConstraint("storage_provider", "bucket", "object_key", name="uq_stored_files_object"),
    )


def downgrade() -> None:
    op.drop_table("stored_files")
