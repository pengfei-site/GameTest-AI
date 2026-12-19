"""Inherit immutable G6 module ownership into G7 snapshots and cases.

Revision ID: 0020_test_case_module_inheritance
Revises: 0019_test_point_modules
"""
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "0020_test_case_module_inheritance"
down_revision: str | None = "0019_test_point_modules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _preflight(connection: sa.Connection) -> None:
    bad_snapshot = connection.execute(sa.text("""
        SELECT s.id::text
          FROM test_point_snapshots s
          LEFT JOIN test_case_generation_batches b
            ON b.id=s.test_case_generation_batch_id
           AND b.source_test_point_batch_id=s.source_test_point_batch_id
           AND b.organization_id=s.organization_id AND b.project_id=s.project_id
          LEFT JOIN test_points p
            ON p.id=s.source_test_point_id
           AND p.generation_batch_id=s.source_test_point_batch_id
           AND p.organization_id=s.organization_id AND p.project_id=s.project_id
          LEFT JOIN requirement_analysis_modules m
            ON m.id=p.module_id AND m.analysis_id=p.analysis_id
           AND m.organization_id=p.organization_id AND m.project_id=p.project_id
         WHERE b.id IS NULL OR p.id IS NULL OR p.analysis_id IS NULL
            OR p.module_id IS NULL OR m.id IS NULL
            OR b.analysis_id IS DISTINCT FROM p.analysis_id
         ORDER BY s.id LIMIT 1
    """)).scalar_one_or_none()
    if bad_snapshot:
        raise RuntimeError(f"G7-M02 invalid Snapshot source chain: {bad_snapshot}")
    bad_case = connection.execute(sa.text("""
        SELECT c.id::text FROM test_cases c
        LEFT JOIN test_point_snapshots s
          ON s.id=c.test_point_snapshot_id
         AND s.test_case_generation_batch_id=c.test_case_generation_batch_id
         AND s.organization_id=c.organization_id AND s.project_id=c.project_id
        WHERE s.id IS NULL ORDER BY c.id LIMIT 1
    """)).scalar_one_or_none()
    if bad_case:
        raise RuntimeError(f"G7-M02 missing Case source Snapshot: {bad_case}")


def upgrade() -> None:
    # Alembic's default version_num column is VARCHAR(32); this revision ID is
    # 33 characters, so widen it transactionally before Alembic records the head.
    op.execute(
        "ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(64)"
    )
    op.execute("""
        LOCK TABLE requirement_analysis_modules, test_point_generation_batches,
          test_points, test_case_generation_batches, test_point_snapshots,
          test_case_generation_items, test_cases IN ACCESS EXCLUSIVE MODE
    """)
    op.add_column("test_point_snapshots", sa.Column("analysis_id", sa.Uuid(), nullable=True))
    op.add_column("test_point_snapshots", sa.Column("module_id", sa.Uuid(), nullable=True))
    op.add_column("test_cases", sa.Column("module_id", sa.Uuid(), nullable=True))
    # The DDL is transactional: if any validation fails, this DROP is rolled back.
    op.execute("DROP TRIGGER trg_test_point_snapshots_append_only ON test_point_snapshots")
    _preflight(op.get_bind())
    op.execute("""
        UPDATE test_point_snapshots s
           SET analysis_id=p.analysis_id, module_id=p.module_id
          FROM test_points p, test_case_generation_batches b
         WHERE p.id=s.source_test_point_id
           AND p.generation_batch_id=s.source_test_point_batch_id
           AND p.organization_id=s.organization_id AND p.project_id=s.project_id
           AND b.id=s.test_case_generation_batch_id
           AND b.source_test_point_batch_id=s.source_test_point_batch_id
           AND b.analysis_id=p.analysis_id
           AND b.organization_id=s.organization_id AND b.project_id=s.project_id
    """)
    op.execute("""
        UPDATE test_cases c SET module_id=s.module_id
          FROM test_point_snapshots s
         WHERE s.id=c.test_point_snapshot_id
           AND s.test_case_generation_batch_id=c.test_case_generation_batch_id
           AND s.organization_id=c.organization_id AND s.project_id=c.project_id
    """)
    unassigned = op.get_bind().execute(sa.text("""
        SELECT (SELECT count(*) FROM test_point_snapshots WHERE analysis_id IS NULL OR module_id IS NULL)
             + (SELECT count(*) FROM test_cases WHERE module_id IS NULL)
    """)).scalar_one()
    if unassigned:
        raise RuntimeError(f"G7-M02 backfill left {unassigned} unassigned Snapshot/Case rows")
    mismatch = op.get_bind().execute(sa.text("""
        SELECT s.id::text FROM test_point_snapshots s
        JOIN test_points p ON p.id=s.source_test_point_id
        WHERE s.analysis_id IS DISTINCT FROM p.analysis_id
           OR s.module_id IS DISTINCT FROM p.module_id LIMIT 1
    """)).scalar_one_or_none()
    if mismatch:
        raise RuntimeError(f"G7-M02 Snapshot/TestPoint mismatch: {mismatch}")
    mismatch_case = op.get_bind().execute(sa.text("""
        SELECT c.id::text FROM test_cases c
        JOIN test_point_snapshots s ON s.id=c.test_point_snapshot_id
        WHERE c.module_id IS DISTINCT FROM s.module_id LIMIT 1
    """)).scalar_one_or_none()
    if mismatch_case:
        raise RuntimeError(f"G7-M02 Case/Snapshot mismatch: {mismatch_case}")

    op.alter_column("test_point_snapshots", "analysis_id", nullable=False)
    op.alter_column("test_point_snapshots", "module_id", nullable=False)
    op.alter_column("test_cases", "module_id", nullable=False)
    op.create_unique_constraint("uq_test_case_generation_batches_module_source_scope",
        "test_case_generation_batches", ["id","source_test_point_batch_id","analysis_id","organization_id","project_id"])
    op.create_unique_constraint("uq_test_points_module_source_scope", "test_points",
        ["id","generation_batch_id","analysis_id","module_id","organization_id","project_id"])
    op.create_unique_constraint("uq_test_point_snapshots_module_scope", "test_point_snapshots",
        ["id","module_id","organization_id","project_id"])
    op.create_foreign_key("fk_test_point_snapshots_case_batch_analysis_scope",
        "test_point_snapshots","test_case_generation_batches",
        ["test_case_generation_batch_id","source_test_point_batch_id","analysis_id","organization_id","project_id"],
        ["id","source_test_point_batch_id","analysis_id","organization_id","project_id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_test_point_snapshots_source_point_module_scope",
        "test_point_snapshots","test_points",
        ["source_test_point_id","source_test_point_batch_id","analysis_id","module_id","organization_id","project_id"],
        ["id","generation_batch_id","analysis_id","module_id","organization_id","project_id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_test_point_snapshots_module_scope",
        "test_point_snapshots","requirement_analysis_modules",
        ["module_id","analysis_id","organization_id","project_id"],
        ["id","analysis_id","organization_id","project_id"], ondelete="RESTRICT")
    op.create_foreign_key("fk_test_cases_snapshot_module_scope","test_cases","test_point_snapshots",
        ["test_point_snapshot_id","module_id","organization_id","project_id"],
        ["id","module_id","organization_id","project_id"], ondelete="RESTRICT")
    op.create_index("ix_test_cases_module_status_created","test_cases",
        ["organization_id","project_id","module_id","status","created_at"])
    op.execute("""
        CREATE TRIGGER trg_test_point_snapshots_append_only
        BEFORE UPDATE OR DELETE ON test_point_snapshots
        FOR EACH ROW EXECUTE FUNCTION reject_test_point_snapshot_mutation()
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION protect_test_case_identity() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='DELETE' THEN
            RAISE EXCEPTION 'test cases must be soft deleted' USING ERRCODE='55000';
          END IF;
          IF ROW(NEW.id,NEW.organization_id,NEW.project_id,NEW.test_case_generation_batch_id,
                 NEW.generation_item_id,NEW.test_point_snapshot_id,NEW.module_id,NEW.case_key,NEW.created_at)
             IS DISTINCT FROM
             ROW(OLD.id,OLD.organization_id,OLD.project_id,OLD.test_case_generation_batch_id,
                 OLD.generation_item_id,OLD.test_point_snapshot_id,OLD.module_id,OLD.case_key,OLD.created_at)
          THEN
            RAISE EXCEPTION 'test case source identity is immutable' USING ERRCODE='55000';
          END IF;
          RETURN NEW;
        END;
        $$
    """)


def downgrade() -> None:
    count = op.get_bind().execute(sa.text("""
        SELECT (SELECT count(*) FROM test_point_snapshots)+(SELECT count(*) FROM test_cases)
    """)).scalar_one()
    if count:
        raise RuntimeError("G7-M02 downgrade is allowed only when Snapshot and Case tables are empty")
    op.drop_index("ix_test_cases_module_status_created", table_name="test_cases")
    op.drop_constraint("fk_test_cases_snapshot_module_scope","test_cases",type_="foreignkey")
    op.drop_constraint("fk_test_point_snapshots_module_scope","test_point_snapshots",type_="foreignkey")
    op.drop_constraint("fk_test_point_snapshots_source_point_module_scope","test_point_snapshots",type_="foreignkey")
    op.drop_constraint("fk_test_point_snapshots_case_batch_analysis_scope","test_point_snapshots",type_="foreignkey")
    op.drop_constraint("uq_test_point_snapshots_module_scope","test_point_snapshots",type_="unique")
    op.drop_constraint("uq_test_points_module_source_scope","test_points",type_="unique")
    op.drop_constraint("uq_test_case_generation_batches_module_source_scope","test_case_generation_batches",type_="unique")
    op.drop_column("test_cases","module_id")
    op.drop_column("test_point_snapshots","module_id")
    op.drop_column("test_point_snapshots","analysis_id")
    op.execute("""
        CREATE OR REPLACE FUNCTION protect_test_case_identity() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='DELETE' THEN
            RAISE EXCEPTION 'test cases must be soft deleted' USING ERRCODE='55000';
          END IF;
          IF ROW(NEW.id,NEW.organization_id,NEW.project_id,NEW.test_case_generation_batch_id,
                 NEW.generation_item_id,NEW.test_point_snapshot_id,NEW.case_key,NEW.created_at)
             IS DISTINCT FROM
             ROW(OLD.id,OLD.organization_id,OLD.project_id,OLD.test_case_generation_batch_id,
                 OLD.generation_item_id,OLD.test_point_snapshot_id,OLD.case_key,OLD.created_at)
          THEN
            RAISE EXCEPTION 'test case source identity is immutable' USING ERRCODE='55000';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
