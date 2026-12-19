from pathlib import Path

from app.test_cases import models as test_case_models
from app.test_points import models as test_point_models

ROOT = Path(__file__).resolve().parents[1]


def test_g7_m02_orm_metadata_matches_frozen_module_inheritance_contract() -> None:
    snapshot = test_case_models.TestPointSnapshot.__table__
    case = test_case_models.TestCase.__table__
    batch = test_case_models.TestCaseGenerationBatch.__table__
    point = test_point_models.TestPoint.__table__
    assert snapshot.c.analysis_id.nullable is False
    assert snapshot.c.module_id.nullable is False
    assert case.c.module_id.nullable is False
    assert "module_id" not in {
        column.name for column in test_case_models.TestCaseVersion.__table__.columns
    }
    assert "uq_test_case_generation_batches_module_source_scope" in {
        c.name for c in batch.constraints
    }
    assert "uq_test_points_module_source_scope" in {c.name for c in point.constraints}
    assert "uq_test_point_snapshots_module_scope" in {c.name for c in snapshot.constraints}
    assert "fk_test_point_snapshots_case_batch_analysis_scope" in {
        c.name for c in snapshot.foreign_key_constraints
    }
    assert "fk_test_point_snapshots_source_point_module_scope" in {
        c.name for c in snapshot.foreign_key_constraints
    }
    assert "fk_test_point_snapshots_module_scope" in {
        c.name for c in snapshot.foreign_key_constraints
    }
    assert "fk_test_cases_snapshot_module_scope" in {c.name for c in case.foreign_key_constraints}
    assert any(i.name == "ix_test_cases_module_status_created" for i in case.indexes)


def test_g7_m02_migration_backfills_only_from_authoritative_relations_and_restores_guards() -> None:
    migration = (ROOT / "alembic/versions/0020_test_case_module_inheritance.py").read_text(
        encoding="utf-8"
    )
    assert 'revision: str = "0020_test_case_module_inheritance"' in migration
    assert 'down_revision: str | None = "0019_test_point_modules"' in migration
    assert "ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(64)" in migration
    assert "LOCK TABLE requirement_analysis_modules" in migration
    assert "UPDATE test_point_snapshots s" in migration
    assert "UPDATE test_cases c SET module_id=s.module_id" in migration
    assert "DROP TRIGGER trg_test_point_snapshots_append_only" in migration
    assert "CREATE TRIGGER trg_test_point_snapshots_append_only" in migration
    assert "NEW.test_point_snapshot_id,NEW.module_id" in migration
    assert "G7-M02 invalid Snapshot source chain" in migration
    assert "G7-M02 downgrade is allowed only" in migration
    assert "content_snapshot" not in migration and "content_sha256" not in migration
