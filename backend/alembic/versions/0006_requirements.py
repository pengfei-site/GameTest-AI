"""Create requirement documents, immutable versions, isolated analyses and clarification events.

Revision ID: 0006_requirements
Revises: 0005_files
"""
from typing import Sequence, Union
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision: str = "0006_requirements"
down_revision: Union[str, None] = "0005_files"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_unique_constraint("uq_stored_files_id_org", "stored_files", ["id", "organization_id"])
    op.create_table(
        "requirement_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('active', 'archived')", name="ck_requirement_documents_status"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_requirement_documents_created_by_users", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_requirement_documents_organization_id_organizations", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["organization_id", "project_id"], ["projects.organization_id", "projects.id"], name="fk_requirement_documents_project_scope", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_requirement_documents"),
        sa.UniqueConstraint("id", "organization_id", "project_id", name="uq_requirement_documents_scope"),
    )
    op.create_index("ix_requirement_documents_project_created", "requirement_documents", ["project_id", "created_at"])
    op.create_table(
        "requirement_document_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("requirement_document_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("stored_file_id", sa.Uuid()),
        sa.Column("original_filename", sa.String(255)),
        sa.Column("content_type", sa.String(160)),
        sa.Column("extracted_text", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.CHAR(64), nullable=False),
        sa.Column("parser_name", sa.String(80)),
        sa.Column("parser_version", sa.String(80)),
        sa.Column("parse_metadata", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("parse_status", sa.String(20), server_default="succeeded", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("version_no >= 1", name="ck_requirement_document_versions_version_positive"),
        sa.CheckConstraint("parse_status IN ('pending', 'queued', 'running', 'succeeded', 'failed')", name="ck_requirement_document_versions_parse_status"),
        sa.CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_requirement_document_versions_content_sha256_format"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_requirement_document_versions_created_by_users", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["requirement_document_id", "organization_id", "project_id"], ["requirement_documents.id", "requirement_documents.organization_id", "requirement_documents.project_id"], name="fk_requirement_document_versions_document_scope", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["stored_file_id", "organization_id"], ["stored_files.id", "stored_files.organization_id"], name="fk_requirement_document_versions_file_scope", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_requirement_document_versions"),
        sa.UniqueConstraint("requirement_document_id", "version_no", name="uq_requirement_document_versions_no"),
        sa.UniqueConstraint("id", "organization_id", "project_id", name="uq_requirement_document_versions_scope"),
        sa.UniqueConstraint("id", "requirement_document_id", "organization_id", "project_id", name="uq_requirement_document_versions_analysis_scope"),
    )
    op.create_index("ix_requirement_document_versions_document", "requirement_document_versions", ["requirement_document_id", "version_no"])
    op.create_table(
        "requirement_analyses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("requirement_document_id", sa.Uuid(), nullable=False),
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column("revision_no", sa.Integer(), nullable=False),
        sa.Column("is_current", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("status", sa.String(20), server_default="succeeded", nullable=False),
        sa.Column("analysis_schema_version", sa.String(40), nullable=False),
        sa.Column("analysis_result", sa.dialects.postgresql.JSONB()),
        sa.Column("analysis_sha256", sa.CHAR(64)),
        sa.Column("source_content_sha256", sa.CHAR(64), nullable=False),
        sa.Column("prompt_version_id", sa.Uuid()),
        sa.Column("model_config_id", sa.Uuid()),
        sa.Column("ai_task_id", sa.Uuid()),
        sa.Column("clarification_revision", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("revision_no >= 1", name="ck_requirement_analyses_revision_positive"),
        sa.CheckConstraint("clarification_revision >= 0", name="ck_requirement_analyses_clarification_revision_nonnegative"),
        sa.CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')", name="ck_requirement_analyses_status"),
        sa.CheckConstraint("analysis_sha256 IS NULL OR analysis_sha256 ~ '^[0-9a-f]{64}
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_requirement_analyses_created_by_users", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["document_version_id", "requirement_document_id", "organization_id", "project_id"], ["requirement_document_versions.id", "requirement_document_versions.requirement_document_id", "requirement_document_versions.organization_id", "requirement_document_versions.project_id"], name="fk_requirement_analyses_version_scope", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_requirement_analyses"),
        sa.UniqueConstraint("document_version_id", "revision_no", name="uq_requirement_analyses_version_revision"),
        sa.UniqueConstraint("id", "organization_id", "project_id", name="uq_requirement_analyses_scope"),
        sa.UniqueConstraint("ai_task_id", name="uq_requirement_analyses_ai_task_id"),
    )
    op.create_index("uq_requirement_analyses_current", "requirement_analyses", ["document_version_id"], unique=True, postgresql_where=sa.text("is_current = true"))
    op.create_index("ix_requirement_analyses_document_version", "requirement_analyses", ["document_version_id", "revision_no"])
    op.create_table(
        "requirement_questions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("question_no", sa.Integer(), nullable=False),
        sa.Column("question_key", sa.String(100), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("source_text", sa.Text()),
        sa.Column("question_fingerprint", sa.CHAR(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("question_no >= 1", name="ck_requirement_questions_question_no_positive"),
        sa.CheckConstraint("question_fingerprint ~ '^[0-9a-f]{64}$'", name="ck_requirement_questions_question_fingerprint_format"),
        sa.ForeignKeyConstraint(["analysis_id", "organization_id", "project_id"], ["requirement_analyses.id", "requirement_analyses.organization_id", "requirement_analyses.project_id"], name="fk_requirement_questions_analysis_scope", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_requirement_questions"),
        sa.UniqueConstraint("analysis_id", "question_no", name="uq_requirement_questions_no"),
        sa.UniqueConstraint("analysis_id", "question_key", name="uq_requirement_questions_key"),
        sa.UniqueConstraint("id", "analysis_id", "organization_id", "project_id", name="uq_requirement_questions_scope"),
    )
    op.create_index("ix_requirement_questions_analysis", "requirement_questions", ["analysis_id", "question_no"])
    op.create_table(
        "question_resolution_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("revision_no", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("resolution_text", sa.Text()),
        sa.Column("comment", sa.Text()),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("revision_no >= 1", name="ck_question_resolution_events_revision_positive"),
        sa.CheckConstraint("action IN ('resolved', 'revised', 'reopened')", name="ck_question_resolution_events_action"),
        sa.CheckConstraint("(action IN ('resolved', 'revised') AND resolution_text IS NOT NULL AND btrim(resolution_text) <> '') OR action = 'reopened'", name="ck_question_resolution_events_resolution_required"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], name="fk_question_resolution_events_actor_user_id_users", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["question_id", "analysis_id", "organization_id", "project_id"], ["requirement_questions.id", "requirement_questions.analysis_id", "requirement_questions.organization_id", "requirement_questions.project_id"], name="fk_question_resolution_events_question_scope", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_question_resolution_events"),
        sa.UniqueConstraint("analysis_id", "revision_no", name="uq_question_resolution_events_analysis_revision"),
    )
    op.create_index("ix_question_resolution_events_question_revision", "question_resolution_events", ["question_id", "revision_no"])

    # Enforce append-only history at the database boundary, not only in the API.
    op.execute("""
    CREATE FUNCTION reject_requirement_history_mutation() RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'requirement history rows are immutable' USING ERRCODE = '55000';
    END;
    $$ LANGUAGE plpgsql
    """)
    op.execute("""
    CREATE TRIGGER trg_requirement_document_versions_immutable
    BEFORE UPDATE OR DELETE ON requirement_document_versions
    FOR EACH ROW EXECUTE FUNCTION reject_requirement_history_mutation()
    """)
    op.execute("""
    CREATE TRIGGER trg_requirement_questions_immutable
    BEFORE UPDATE OR DELETE ON requirement_questions
    FOR EACH ROW EXECUTE FUNCTION reject_requirement_history_mutation()
    """)
    op.execute("""
    CREATE TRIGGER trg_question_resolution_events_immutable
    BEFORE UPDATE OR DELETE ON question_resolution_events
    FOR EACH ROW EXECUTE FUNCTION reject_requirement_history_mutation()
    """)
    op.get_bind().exec_driver_sql("""
    CREATE FUNCTION protect_requirement_analysis_snapshot() RETURNS trigger AS $body$
    BEGIN
        IF TG_OP = 'DELETE' OR ROW(NEW.organization_id, NEW.project_id, NEW.requirement_document_id, NEW.document_version_id, NEW.revision_no, NEW.analysis_schema_version, NEW.analysis_result, NEW.analysis_sha256, NEW.source_content_sha256, NEW.created_by, NEW.created_at)
           IS DISTINCT FROM ROW(OLD.organization_id, OLD.project_id, OLD.requirement_document_id, OLD.document_version_id, OLD.revision_no, OLD.analysis_schema_version, OLD.analysis_result, OLD.analysis_sha256, OLD.source_content_sha256, OLD.created_by, OLD.created_at) THEN
            RAISE EXCEPTION 'requirement analysis snapshot is immutable' USING ERRCODE = '55000';
        END IF;
        RETURN NEW;
    END;
    $body$ LANGUAGE plpgsql
    """)
    op.execute("""
    CREATE TRIGGER trg_requirement_analyses_snapshot_immutable
    BEFORE UPDATE OR DELETE ON requirement_analyses
    FOR EACH ROW EXECUTE FUNCTION protect_requirement_analysis_snapshot()
    """)

    permissions = [
        ("requirement.analyze", "Create requirement analysis snapshots"),
        ("requirement.clarify", "Append requirement clarification events"),
    ]
    ids = {code: uuid4() for code, _ in permissions}
    permissions_table = sa.table("permissions", sa.column("id", sa.Uuid()), sa.column("code", sa.String()), sa.column("description", sa.Text()))
    links_table = sa.table("role_permissions", sa.column("role_id", sa.Uuid()), sa.column("permission_id", sa.Uuid()))
    op.bulk_insert(permissions_table, [{"id": ids[c], "code": c, "description": d} for c, d in permissions])
    connection = op.get_bind()
    roles = connection.execute(sa.text("SELECT id, code FROM roles WHERE organization_id IS NULL AND code IN ('owner', 'admin', 'test_lead')")).all()
    grants = [{"role_id": role.id, "permission_id": ids[code]} for role in roles for code, _ in permissions]
    op.bulk_insert(links_table, grants)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_requirement_analyses_snapshot_immutable ON requirement_analyses")
    op.execute("DROP FUNCTION IF EXISTS protect_requirement_analysis_snapshot()")
    op.execute("DROP TRIGGER IF EXISTS trg_requirement_questions_immutable ON requirement_questions")
    op.execute("DROP TRIGGER IF EXISTS trg_question_resolution_events_immutable ON question_resolution_events")
    op.execute("DROP TRIGGER IF EXISTS trg_requirement_document_versions_immutable ON requirement_document_versions")
    op.execute("DROP FUNCTION IF EXISTS reject_requirement_history_mutation()")
    op.execute("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code IN ('requirement.analyze', 'requirement.clarify'))")
    op.execute("DELETE FROM permissions WHERE code IN ('requirement.analyze', 'requirement.clarify')")
    op.drop_index("ix_question_resolution_events_question_revision", table_name="question_resolution_events")
    op.drop_table("question_resolution_events")
    op.drop_index("ix_requirement_questions_analysis", table_name="requirement_questions")
    op.drop_table("requirement_questions")
    op.drop_index("ix_requirement_analyses_document_version", table_name="requirement_analyses")
    op.drop_index("uq_requirement_analyses_current", table_name="requirement_analyses")
    op.drop_table("requirement_analyses")
    op.drop_index("ix_requirement_document_versions_document", table_name="requirement_document_versions")
    op.drop_table("requirement_document_versions")
    op.drop_index("ix_requirement_documents_project_created", table_name="requirement_documents")
    op.drop_table("requirement_documents")
    op.drop_constraint("uq_stored_files_id_org", "stored_files", type_="unique")
", name="ck_requirement_analyses_analysis_sha256_format"),
        sa.CheckConstraint("status != 'succeeded' OR (analysis_result IS NOT NULL AND analysis_sha256 IS NOT NULL)", name="ck_requirement_analyses_result_required_when_succeeded"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_requirement_analyses_created_by_users", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["document_version_id", "requirement_document_id", "organization_id", "project_id"], ["requirement_document_versions.id", "requirement_document_versions.requirement_document_id", "requirement_document_versions.organization_id", "requirement_document_versions.project_id"], name="fk_requirement_analyses_version_scope", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_requirement_analyses"),
        sa.UniqueConstraint("document_version_id", "revision_no", name="uq_requirement_analyses_version_revision"),
        sa.UniqueConstraint("id", "organization_id", "project_id", name="uq_requirement_analyses_scope"),
        sa.UniqueConstraint("ai_task_id", name="uq_requirement_analyses_ai_task_id"),
    )
    op.create_index("uq_requirement_analyses_current", "requirement_analyses", ["document_version_id"], unique=True, postgresql_where=sa.text("is_current = true"))
    op.create_index("ix_requirement_analyses_document_version", "requirement_analyses", ["document_version_id", "revision_no"])
    op.create_table(
        "requirement_questions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("question_no", sa.Integer(), nullable=False),
        sa.Column("question_key", sa.String(100), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("source_text", sa.Text()),
        sa.Column("question_fingerprint", sa.CHAR(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("question_no >= 1", name="ck_requirement_questions_question_no_positive"),
        sa.CheckConstraint("question_fingerprint ~ '^[0-9a-f]{64}$'", name="ck_requirement_questions_question_fingerprint_format"),
        sa.ForeignKeyConstraint(["analysis_id", "organization_id", "project_id"], ["requirement_analyses.id", "requirement_analyses.organization_id", "requirement_analyses.project_id"], name="fk_requirement_questions_analysis_scope", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_requirement_questions"),
        sa.UniqueConstraint("analysis_id", "question_no", name="uq_requirement_questions_no"),
        sa.UniqueConstraint("analysis_id", "question_key", name="uq_requirement_questions_key"),
        sa.UniqueConstraint("id", "analysis_id", "organization_id", "project_id", name="uq_requirement_questions_scope"),
    )
    op.create_index("ix_requirement_questions_analysis", "requirement_questions", ["analysis_id", "question_no"])
    op.create_table(
        "question_resolution_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("question_id", sa.Uuid(), nullable=False),
        sa.Column("revision_no", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("resolution_text", sa.Text()),
        sa.Column("comment", sa.Text()),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("revision_no >= 1", name="ck_question_resolution_events_revision_positive"),
        sa.CheckConstraint("action IN ('resolved', 'revised', 'reopened')", name="ck_question_resolution_events_action"),
        sa.CheckConstraint("(action IN ('resolved', 'revised') AND resolution_text IS NOT NULL AND btrim(resolution_text) <> '') OR action = 'reopened'", name="ck_question_resolution_events_resolution_required"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], name="fk_question_resolution_events_actor_user_id_users", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["question_id", "analysis_id", "organization_id", "project_id"], ["requirement_questions.id", "requirement_questions.analysis_id", "requirement_questions.organization_id", "requirement_questions.project_id"], name="fk_question_resolution_events_question_scope", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_question_resolution_events"),
        sa.UniqueConstraint("analysis_id", "revision_no", name="uq_question_resolution_events_analysis_revision"),
    )
    op.create_index("ix_question_resolution_events_question_revision", "question_resolution_events", ["question_id", "revision_no"])

    # Enforce append-only history at the database boundary, not only in the API.
    op.execute("""
    CREATE FUNCTION reject_requirement_history_mutation() RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'requirement history rows are immutable' USING ERRCODE = '55000';
    END;
    $$ LANGUAGE plpgsql
    """)
    op.execute("""
    CREATE TRIGGER trg_requirement_document_versions_immutable
    BEFORE UPDATE OR DELETE ON requirement_document_versions
    FOR EACH ROW EXECUTE FUNCTION reject_requirement_history_mutation()
    """)
    op.execute("""
    CREATE TRIGGER trg_requirement_questions_immutable
    BEFORE UPDATE OR DELETE ON requirement_questions
    FOR EACH ROW EXECUTE FUNCTION reject_requirement_history_mutation()
    """)
    op.execute("""
    CREATE TRIGGER trg_question_resolution_events_immutable
    BEFORE UPDATE OR DELETE ON question_resolution_events
    FOR EACH ROW EXECUTE FUNCTION reject_requirement_history_mutation()
    """)
    op.get_bind().exec_driver_sql("""
    CREATE FUNCTION protect_requirement_analysis_snapshot() RETURNS trigger AS $body$
    BEGIN
        IF TG_OP = 'DELETE' OR ROW(NEW.organization_id, NEW.project_id, NEW.requirement_document_id, NEW.document_version_id, NEW.revision_no, NEW.analysis_schema_version, NEW.analysis_result, NEW.analysis_sha256, NEW.source_content_sha256, NEW.created_by, NEW.created_at)
           IS DISTINCT FROM ROW(OLD.organization_id, OLD.project_id, OLD.requirement_document_id, OLD.document_version_id, OLD.revision_no, OLD.analysis_schema_version, OLD.analysis_result, OLD.analysis_sha256, OLD.source_content_sha256, OLD.created_by, OLD.created_at) THEN
            RAISE EXCEPTION 'requirement analysis snapshot is immutable' USING ERRCODE = '55000';
        END IF;
        RETURN NEW;
    END;
    $body$ LANGUAGE plpgsql
    """)
    op.execute("""
    CREATE TRIGGER trg_requirement_analyses_snapshot_immutable
    BEFORE UPDATE OR DELETE ON requirement_analyses
    FOR EACH ROW EXECUTE FUNCTION protect_requirement_analysis_snapshot()
    """)

    permissions = [
        ("requirement.analyze", "Create requirement analysis snapshots"),
        ("requirement.clarify", "Append requirement clarification events"),
    ]
    ids = {code: uuid4() for code, _ in permissions}
    permissions_table = sa.table("permissions", sa.column("id", sa.Uuid()), sa.column("code", sa.String()), sa.column("description", sa.Text()))
    links_table = sa.table("role_permissions", sa.column("role_id", sa.Uuid()), sa.column("permission_id", sa.Uuid()))
    op.bulk_insert(permissions_table, [{"id": ids[c], "code": c, "description": d} for c, d in permissions])
    connection = op.get_bind()
    roles = connection.execute(sa.text("SELECT id, code FROM roles WHERE organization_id IS NULL AND code IN ('owner', 'admin', 'test_lead')")).all()
    grants = [{"role_id": role.id, "permission_id": ids[code]} for role in roles for code, _ in permissions]
    op.bulk_insert(links_table, grants)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_requirement_analyses_snapshot_immutable ON requirement_analyses")
    op.execute("DROP FUNCTION IF EXISTS protect_requirement_analysis_snapshot()")
    op.execute("DROP TRIGGER IF EXISTS trg_requirement_questions_immutable ON requirement_questions")
    op.execute("DROP TRIGGER IF EXISTS trg_question_resolution_events_immutable ON question_resolution_events")
    op.execute("DROP TRIGGER IF EXISTS trg_requirement_document_versions_immutable ON requirement_document_versions")
    op.execute("DROP FUNCTION IF EXISTS reject_requirement_history_mutation()")
    op.execute("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code IN ('requirement.analyze', 'requirement.clarify'))")
    op.execute("DELETE FROM permissions WHERE code IN ('requirement.analyze', 'requirement.clarify')")
    op.drop_index("ix_question_resolution_events_question_revision", table_name="question_resolution_events")
    op.drop_table("question_resolution_events")
    op.drop_index("ix_requirement_questions_analysis", table_name="requirement_questions")
    op.drop_table("requirement_questions")
    op.drop_index("ix_requirement_analyses_document_version", table_name="requirement_analyses")
    op.drop_index("uq_requirement_analyses_current", table_name="requirement_analyses")
    op.drop_table("requirement_analyses")
    op.drop_index("ix_requirement_document_versions_document", table_name="requirement_document_versions")
    op.drop_table("requirement_document_versions")
    op.drop_index("ix_requirement_documents_project_created", table_name="requirement_documents")
    op.drop_table("requirement_documents")
    op.drop_constraint("uq_stored_files_id_org", "stored_files", type_="unique")
