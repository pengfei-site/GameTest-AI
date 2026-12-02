"""Allow one-time finalization of queued AI requirement analysis snapshots.

Revision ID: 0010_req_analysis_finalize
Revises: 0009_ai_config_permissions
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0010_req_analysis_finalize"
down_revision: Union[str, None] = "0009_ai_config_permissions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION protect_requirement_analysis_snapshot() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'requirement analysis snapshot is immutable'
                    USING ERRCODE = '55000';
            END IF;

            IF ROW(
                NEW.organization_id,
                NEW.project_id,
                NEW.requirement_document_id,
                NEW.document_version_id,
                NEW.revision_no,
                NEW.analysis_schema_version,
                NEW.source_content_sha256,
                NEW.created_by,
                NEW.created_at
            ) IS DISTINCT FROM ROW(
                OLD.organization_id,
                OLD.project_id,
                OLD.requirement_document_id,
                OLD.document_version_id,
                OLD.revision_no,
                OLD.analysis_schema_version,
                OLD.source_content_sha256,
                OLD.created_by,
                OLD.created_at
            ) THEN
                RAISE EXCEPTION 'requirement analysis snapshot is immutable'
                    USING ERRCODE = '55000';
            END IF;

            IF ROW(NEW.analysis_result, NEW.analysis_sha256)
                IS DISTINCT FROM ROW(OLD.analysis_result, OLD.analysis_sha256) THEN
                IF (
                        OLD.analysis_result IS NOT NULL
                        AND OLD.analysis_result <> 'null'::jsonb
                    )
                    OR OLD.analysis_sha256 IS NOT NULL
                    OR NEW.analysis_result IS NULL
                    OR NEW.analysis_result = 'null'::jsonb
                    OR NEW.analysis_sha256 IS NULL
                    OR OLD.status NOT IN ('queued', 'running')
                    OR NEW.status <> 'succeeded'
                    OR NEW.finished_at IS NULL THEN
                    RAISE EXCEPTION 'requirement analysis snapshot is immutable'
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$
        """
    )


def downgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION protect_requirement_analysis_snapshot() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'requirement analysis snapshot is immutable'
                    USING ERRCODE = '55000';
            END IF;
            IF ROW(
                NEW.organization_id,
                NEW.project_id,
                NEW.requirement_document_id,
                NEW.document_version_id,
                NEW.revision_no,
                NEW.analysis_schema_version,
                NEW.analysis_result,
                NEW.analysis_sha256,
                NEW.source_content_sha256,
                NEW.created_by,
                NEW.created_at
            ) IS DISTINCT FROM ROW(
                OLD.organization_id,
                OLD.project_id,
                OLD.requirement_document_id,
                OLD.document_version_id,
                OLD.revision_no,
                OLD.analysis_schema_version,
                OLD.analysis_result,
                OLD.analysis_sha256,
                OLD.source_content_sha256,
                OLD.created_by,
                OLD.created_at
            ) THEN
                RAISE EXCEPTION 'requirement analysis snapshot is immutable'
                    USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
