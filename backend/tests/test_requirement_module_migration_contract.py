from pathlib import Path

from app.requirements.models import (
    QuestionResolutionEvent,
    RequirementAnalysisModule,
    RequirementQuestion,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_requirement_module_schema_binds_questions_and_resolution_events() -> None:
    module_table = RequirementAnalysisModule.__table__
    question_table = RequirementQuestion.__table__
    event_table = QuestionResolutionEvent.__table__

    assert {
        "id",
        "analysis_id",
        "organization_id",
        "project_id",
        "module_key",
        "module_order",
    } <= set(module_table.columns.keys())
    assert question_table.c.module_id.nullable is False
    assert event_table.c.module_id.nullable is False
    assert any(
        constraint.name == "fk_requirement_questions_module_scope"
        for constraint in question_table.foreign_key_constraints
    )
    assert any(
        constraint.name == "fk_question_resolution_events_question_module_scope"
        for constraint in event_table.foreign_key_constraints
    )
    assert any(
        index.name == "uq_requirement_analysis_modules_single_other" and index.unique
        for index in module_table.indexes
    )
    assert any(
        index.name == "uq_requirement_analysis_modules_analysis_order"
        and index.unique
        and "module_order" in {column.name for column in index.columns}
        for index in module_table.indexes
    )


def test_requirement_module_migration_backfills_without_rewriting_analysis_snapshots() -> None:
    migration = (
        REPO_ROOT / "backend" / "alembic" / "versions" / "0018_requirement_modules.py"
    ).read_text(encoding="utf-8")

    assert 'down_revision: str | None = "0017_prompt_business_type_scope"' in migration
    assert "LOCK TABLE requirement_analyses, requirement_questions" in migration
    assert "DROP TRIGGER trg_requirement_questions_immutable" in migration
    assert "DROP TRIGGER trg_question_resolution_events_immutable" in migration
    assert "'OTHER', '其他模块', true" in migration
    assert "'LEGACY_MAIN'" in migration
    assert "UPDATE requirement_questions q" in migration
    assert "UPDATE question_resolution_events e" in migration
    assert "analysis_sha256" not in migration
    assert "UPDATE requirement_analyses" not in migration
    assert "trg_requirement_questions_immutable" in migration
    assert "trg_question_resolution_events_immutable" in migration
    assert "trg_requirement_analysis_modules_immutable" in migration


def test_g8_10_migration_persists_module_order_and_batch_case_numbers() -> None:
    migration = (
        REPO_ROOT / "backend" / "alembic" / "versions" / "0021_batch_case_numbering.py"
    ).read_text(encoding="utf-8")

    assert 'revision: str = "0021_batch_case_numbering"' in migration
    assert 'down_revision: str | None = "0020_test_case_module_inheritance"' in migration
    assert "jsonb_array_elements" in migration
    assert "entry.ordinality - 1" in migration
    assert "CREATE TEMP TABLE _g8_case_numbering" in migration
    assert "PARTITION BY c.test_case_generation_batch_id" in migration
    assert "ORDER BY m.module_order" in migration
    assert "s.point_key" in migration
    assert "substring(c.case_key FROM 4)::bigint" in migration
    assert "uq_test_cases_batch_case_no" in migration
    assert "uq_test_cases_batch_case_key" in migration
    assert "UPDATE test_case_generation_items i" in migration
    assert "SET CONSTRAINTS ALL IMMEDIATE" in migration
    assert "'{validated_cases}'" in migration
    assert "'{validation,validated_cases}'" in migration
    assert "'{case_numbering}'" in migration
    assert "DROP TRIGGER IF EXISTS trg_test_cases_identity_immutable" in migration
    assert migration.count("CREATE TRIGGER trg_test_cases_identity_immutable") == 2
    assert "DROP TRIGGER IF EXISTS trg_test_cases_identity_immutable" in migration
    assert "protect_requirement_analysis_module_order" in migration


def test_runtime_acl_scripts_allow_module_read_insert_but_not_mutation() -> None:
    scripts = (
        ("dev", "05_apply_runtime_acl.sql", "gametest_dev", "0019_test_point_modules", 35),
        ("e2e", "04_apply_runtime_acl.sql", "gametest_e2e", None, 35),
        ("staging", "04_apply_runtime_acl.sql", "gametest_staging_runtime", None, 35),
    )
    for environment, filename, runtime_role, revision, table_count in scripts:
        sql = (REPO_ROOT / "backend" / "scripts" / "postgres" / environment / filename).read_text(
            encoding="utf-8"
        )
        assert "public.requirement_analysis_modules" in sql
        assert "('requirement_analysis_modules',true,true,false,false)" in sql
        normalized_sql = sql.replace(" ", "")
        assert f"expected_count<>{table_count}" in normalized_sql or (
            environment == "dev" and f"<>{table_count}THEN" in normalized_sql
        )
        if revision:
            assert revision in sql
        assert f"TO {runtime_role}" in sql
