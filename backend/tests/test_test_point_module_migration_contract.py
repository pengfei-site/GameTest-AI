from pathlib import Path

from app.requirements.models import RequirementAnalysisModule
from app.test_points.models import TestPoint
from app.test_points.models import TestPointGenerationBatch as _TestPointGenerationBatch

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_test_points_have_analysis_scoped_module_ownership() -> None:
    point_table = TestPoint.__table__
    batch_table = _TestPointGenerationBatch.__table__
    module_table = RequirementAnalysisModule.__table__

    assert point_table.c.analysis_id.nullable is False
    assert point_table.c.module_id.nullable is False
    assert any(
        constraint.name == "fk_test_points_generation_batch_analysis_scope"
        for constraint in point_table.foreign_key_constraints
    )
    assert any(
        constraint.name == "fk_test_points_module_scope"
        for constraint in point_table.foreign_key_constraints
    )
    assert any(
        constraint.name == "uq_test_point_generation_batches_analysis_scope"
        for constraint in batch_table.constraints
    )
    assert any(index.name == "ix_test_points_analysis_module" for index in point_table.indexes)
    assert {"id", "analysis_id", "organization_id", "project_id"} <= set(
        module_table.columns.keys()
    )


def test_test_point_module_migration_backfills_from_source_rule_and_fails_closed() -> None:
    migration = (REPO_ROOT / "backend/alembic/versions/0019_test_point_modules.py").read_text(
        encoding="utf-8"
    )

    assert 'revision: str = "0019_test_point_modules"' in migration
    assert 'down_revision: str | None = "0018_requirement_modules"' in migration
    assert "LOCK TABLE requirement_analyses" in migration
    assert "requirement_analysis_modules, " in migration
    assert "test_point_generation_batches, test_points IN ACCESS EXCLUSIVE MODE" in migration
    assert "current_content ->> 'requirement_id'" in migration
    assert "rule_item.value ->> 'rule_id' = requirement_id" in migration
    assert "source_module_id" in migration and "source_module_key" in migration
    assert "LEGACY_MAIN" in migration and "G6-A module backfill" in migration
    assert "no unambiguous module" in migration
    assert "does not match its source analysis" in migration
    assert "analysis.document_version_id = batch.document_version_id" in migration
    assert "fk_test_points_generation_batch_analysis_scope" in migration
    assert "fk_test_points_module_scope" in migration
    assert "trg_test_points_module_assignment" in migration
    assert "test point module assignment is immutable" in migration
    assert "BEFORE INSERT OR UPDATE OF analysis_id, module_id" in migration


def test_test_point_module_migration_does_not_rewrite_versions_or_batch_snapshots() -> None:
    migration = (REPO_ROOT / "backend/alembic/versions/0019_test_point_modules.py").read_text(
        encoding="utf-8"
    )

    assert "UPDATE test_point_versions" not in migration
    assert "UPDATE test_point_generation_batches" not in migration
    assert "content_sha256" not in migration
