import runpy
from pathlib import Path

import pytest
from sqlalchemy import bindparam, text
from sqlalchemy.engine import Connection

from app.core.config import Settings
from app.infrastructure.db import models as _models  # noqa: F401
from app.infrastructure.db.base import Base
from app.infrastructure.db.session import create_engine
from db_config import get_test_database_url


def _settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=get_test_database_url(),
        auth_jwt_secret="test-only-secret-do-not-use-outside-ci-0123456789abcdef",
    )


def test_g7_metadata_registers_all_five_p0_tables_and_composite_keys() -> None:
    """G7 五张 P0 表必须注册到 Alembic metadata，并声明冻结的复合约束。"""
    expected_tables = {
        "test_case_generation_batches",
        "test_point_snapshots",
        "test_case_generation_items",
        "test_cases",
        "test_case_versions",
    }
    assert expected_tables.issubset(Base.metadata.tables)

    batch = Base.metadata.tables["test_case_generation_batches"]
    batch_constraints = {constraint.name: constraint for constraint in batch.constraints}
    assert "uq_test_case_generation_batches_source_scope" in batch_constraints
    assert "fk_test_case_generation_batches_source_chain" in batch_constraints

    snapshot = Base.metadata.tables["test_point_snapshots"]
    snapshot_constraints = {constraint.name: constraint for constraint in snapshot.constraints}
    assert "fk_test_point_snapshots_source_point_scope" in snapshot_constraints
    assert "fk_test_point_snapshots_source_version_scope" in snapshot_constraints

    item = Base.metadata.tables["test_case_generation_items"]
    item_constraints = {constraint.name: constraint for constraint in item.constraints}
    assert "fk_test_case_generation_items_snapshot_scope" in item_constraints

    case = Base.metadata.tables["test_cases"]
    case_constraints = {constraint.name: constraint for constraint in case.constraints}
    current_version_fk = case_constraints["fk_test_cases_current_version_scope"]
    assert current_version_fk.deferrable is True
    assert current_version_fk.initially == "DEFERRED"
    assert "uq_test_cases_batch_case_no" in case_constraints
    assert "uq_test_cases_batch_case_key" in case_constraints
    assert "case_no_positive" in {
        constraint.name.removeprefix("ck_test_cases_")
        for constraint in case_constraints.values()
        if constraint.name
    }
    assert "uq_test_cases_item_case_key" not in case_constraints

    module = Base.metadata.tables["requirement_analysis_modules"]
    module_constraints = {constraint.name: constraint for constraint in module.constraints}
    assert "module_order_nonnegative" in {
        constraint.name.removeprefix("ck_requirement_analysis_modules_")
        for constraint in module_constraints.values()
        if constraint.name
    }
    assert "module_order" in module.c

    version = Base.metadata.tables["test_case_versions"]
    version_constraints = {constraint.name: constraint for constraint in version.constraints}
    assert "uq_test_case_versions_scope" in version_constraints


async def test_g7_postgresql_migration_installs_source_constraints_and_guards() -> None:
    """PostgreSQL 必须真实安装 G7 来源复合约束、延迟版本外键和不可变保护触发器。"""
    engine = create_engine(_settings())
    constraint_names = [
        "uq_requirement_analyses_source_chain",
        "uq_test_point_generation_batches_source_chain",
        "fk_test_point_generation_batches_analysis_source_chain",
        "uq_test_points_source_batch_scope",
        "fk_test_case_generation_batches_source_chain",
        "fk_test_point_snapshots_case_batch_source_scope",
        "fk_test_point_snapshots_source_point_scope",
        "fk_test_point_snapshots_source_version_scope",
        "fk_test_case_generation_items_snapshot_scope",
        "fk_test_cases_generation_item_scope",
        "fk_test_case_versions_case_scope",
        "fk_test_cases_current_version_scope",
        "uq_test_cases_batch_case_no",
        "uq_test_cases_batch_case_key",
    ]
    trigger_names = [
        "trg_test_case_generation_batches_identity_immutable",
        "trg_test_point_snapshots_append_only",
        "trg_test_case_generation_items_identity_immutable",
        "trg_test_cases_identity_immutable",
        "trg_test_case_versions_append_only",
    ]
    try:
        async with engine.connect() as connection:
            constraint_result = await connection.execute(
                text(
                    """
                    SELECT conname, contype, condeferrable, condeferred, confdeltype
                    FROM pg_constraint
                    WHERE conname IN :names
                    """
                ).bindparams(bindparam("names", expanding=True)),
                {"names": constraint_names},
            )
            constraints = {row.conname: row for row in constraint_result}
            assert set(constraint_names).issubset(constraints)
            case_no_check_count = await connection.scalar(
                text(
                    """
                    SELECT count(*)
                      FROM pg_constraint
                     WHERE conrelid='test_cases'::regclass
                       AND contype='c'
                       AND pg_get_constraintdef(oid) LIKE '%case_no%'
                    """
                )
            )
            assert case_no_check_count == 1
            assert constraints["fk_test_cases_current_version_scope"].condeferrable is True
            assert constraints["fk_test_cases_current_version_scope"].condeferred is True
            for name in constraint_names:
                row = constraints[name]
                if row.contype == "f":
                    assert row.confdeltype == "r"

            trigger_result = await connection.execute(
                text(
                    """
                    SELECT trigger.tgname
                    FROM pg_trigger AS trigger
                    JOIN pg_class AS relation ON relation.oid = trigger.tgrelid
                    WHERE NOT trigger.tgisinternal
                      AND relation.relname IN (
                          'test_case_generation_batches',
                          'test_point_snapshots',
                          'test_case_generation_items',
                          'test_cases',
                          'test_case_versions',
                          'requirement_analysis_modules'
                      )
                    """
                )
            )
            installed_triggers = {row.tgname for row in trigger_result}
            assert set(trigger_names).issubset(installed_triggers)
            module_guard = await connection.scalar(
                text(
                    "SELECT pg_get_triggerdef(oid) FROM pg_trigger "
                    "WHERE tgname='trg_requirement_analysis_modules_immutable'"
                )
            )
            assert module_guard is not None
            assert "protect_requirement_analysis_module_order" in module_guard
    finally:
        await engine.dispose()


async def test_db14_legacy_preflight_accepts_valid_rows_and_rejects_mismatched_history() -> None:
    """真实 PostgreSQL 验证 DB-14 历史来源链 preflight 的成功与拒绝分支。"""
    migration = runpy.run_path("alembic/versions/0014_test_cases.py")
    preflight = migration["_preflight_legacy_source_chain"]
    engine = create_engine(_settings())
    try:
        async with engine.connect() as connection:

            def exercise(sync_connection: Connection) -> None:
                sync_connection.exec_driver_sql(
                    """
                    CREATE TEMP TABLE requirement_analyses (
                        id UUID PRIMARY KEY,
                        document_version_id UUID NOT NULL,
                        requirement_document_id UUID NOT NULL,
                        organization_id UUID NOT NULL,
                        project_id UUID NOT NULL
                    )
                    """
                )
                sync_connection.exec_driver_sql(
                    """
                    CREATE TEMP TABLE test_point_generation_batches (
                        id UUID PRIMARY KEY,
                        analysis_id UUID NOT NULL,
                        document_version_id UUID NOT NULL,
                        document_id UUID NOT NULL,
                        organization_id UUID NOT NULL,
                        project_id UUID NOT NULL
                    )
                    """
                )
                sync_connection.exec_driver_sql(
                    """
                    INSERT INTO requirement_analyses
                    VALUES (
                        '10000000-0000-0000-0000-000000000001',
                        '20000000-0000-0000-0000-000000000001',
                        '30000000-0000-0000-0000-000000000001',
                        '40000000-0000-0000-0000-000000000001',
                        '50000000-0000-0000-0000-000000000001'
                    )
                    """
                )
                sync_connection.exec_driver_sql(
                    """
                    INSERT INTO test_point_generation_batches
                    VALUES (
                        '60000000-0000-0000-0000-000000000001',
                        '10000000-0000-0000-0000-000000000001',
                        '20000000-0000-0000-0000-000000000001',
                        '30000000-0000-0000-0000-000000000001',
                        '40000000-0000-0000-0000-000000000001',
                        '50000000-0000-0000-0000-000000000001'
                    )
                    """
                )
                preflight(sync_connection)
                sync_connection.exec_driver_sql(
                    """
                    INSERT INTO test_point_generation_batches
                    VALUES (
                        '60000000-0000-0000-0000-000000000002',
                        '10000000-0000-0000-0000-000000000001',
                        '20000000-0000-0000-0000-000000000099',
                        '30000000-0000-0000-0000-000000000001',
                        '40000000-0000-0000-0000-000000000001',
                        '50000000-0000-0000-0000-000000000001'
                    )
                    """
                )
                with pytest.raises(RuntimeError, match="60000000-0000-0000-0000-000000000002"):
                    preflight(sync_connection)

            await connection.run_sync(exercise)
    finally:
        await engine.dispose()


async def test_g7_m02_postgresql_rejects_case_module_mutation_and_snapshot_update() -> None:
    """已有历史数据时，PostgreSQL 必须拒绝 Case 模块修改及 Snapshot 更新。"""
    from sqlalchemy.exc import DBAPIError

    engine = create_engine(_settings())
    try:
        async with engine.connect() as connection:
            case_id = await connection.scalar(
                text("SELECT id FROM test_cases ORDER BY created_at, id LIMIT 1")
            )
            snapshot_id = await connection.scalar(
                text("SELECT id FROM test_point_snapshots ORDER BY created_at, id LIMIT 1")
            )
            if case_id is None or snapshot_id is None:
                pytest.skip("The isolated PostgreSQL database has no persisted G7 rows")

            with pytest.raises(DBAPIError, match="test case source identity is immutable"):
                async with connection.begin_nested():
                    await connection.execute(
                        text("UPDATE test_cases SET module_id=gen_random_uuid() WHERE id=:id"),
                        {"id": case_id},
                    )
            with pytest.raises(DBAPIError, match="test case source identity is immutable"):
                async with connection.begin_nested():
                    await connection.execute(
                        text("UPDATE test_cases SET case_no=case_no+1 WHERE id=:id"),
                        {"id": case_id},
                    )
            with pytest.raises(DBAPIError, match="test point snapshots are immutable"):
                async with connection.begin_nested():
                    await connection.execute(
                        text("UPDATE test_point_snapshots SET created_at=created_at WHERE id=:id"),
                        {"id": snapshot_id},
                    )
    finally:
        await engine.dispose()


async def test_g7_m02_postgresql_installs_module_constraints_and_guards() -> None:
    """PostgreSQL schema must contain the complete module chain and immutable guards."""
    engine = create_engine(_settings())
    try:
        async with engine.connect() as connection:
            rows = await connection.execute(
                text(
                    """
                    SELECT conname
                      FROM pg_constraint
                     WHERE conname IN (
                       'uq_test_case_generation_batches_module_source_scope',
                       'uq_test_points_module_source_scope',
                       'uq_test_point_snapshots_module_scope',
                       'fk_test_point_snapshots_case_batch_analysis_scope',
                       'fk_test_point_snapshots_source_point_module_scope',
                       'fk_test_point_snapshots_module_scope',
                       'fk_test_cases_snapshot_module_scope'
                     )
                    """
                )
            )
            installed = {row.conname for row in rows}
            assert installed == {
                "uq_test_case_generation_batches_module_source_scope",
                "uq_test_points_module_source_scope",
                "uq_test_point_snapshots_module_scope",
                "fk_test_point_snapshots_case_batch_analysis_scope",
                "fk_test_point_snapshots_source_point_module_scope",
                "fk_test_point_snapshots_module_scope",
                "fk_test_cases_snapshot_module_scope",
            }
            version_num_length = await connection.scalar(
                text(
                    """
                    SELECT character_maximum_length
                      FROM information_schema.columns
                     WHERE table_name='alembic_version' AND column_name='version_num'
                    """
                )
            )
            assert version_num_length == 64
            identity_function = await connection.scalar(
                text("SELECT pg_get_functiondef('protect_test_case_identity()'::regprocedure)")
            )
            assert "NEW.module_id" in identity_function
            append_only_trigger = await connection.scalar(
                text(
                    """
                    SELECT count(*)
                      FROM pg_trigger AS trg
                      JOIN pg_class AS rel ON rel.oid=trg.tgrelid
                     WHERE NOT trg.tgisinternal
                       AND rel.relname='test_point_snapshots'
                       AND trg.tgname='trg_test_point_snapshots_append_only'
                    """
                )
            )
            assert append_only_trigger == 1
    finally:
        await engine.dispose()


def test_g8_10_migration_drops_legacy_case_key_constraint_before_renumbering() -> None:
    """Batch renumbering must not run while the Item-scoped legacy key is enforced."""
    migration_path = Path("alembic/versions/0021_batch_case_numbering.py")
    migration_source = migration_path.read_text(encoding="utf-8")
    legacy_constraint_drop = migration_source.index(
        'op.drop_constraint("uq_test_cases_item_case_key", "test_cases", type_="unique")'
    )
    case_renumbering = migration_source.index("UPDATE test_cases c")
    batch_constraint_creation = migration_source.index(
        'op.create_unique_constraint(\n        "uq_test_cases_batch_case_no"'
    )
    assert legacy_constraint_drop < case_renumbering < batch_constraint_creation
    assert (
        migration_source.count(
            'op.drop_constraint("uq_test_cases_item_case_key", "test_cases", type_="unique")'
        )
        == 1
    )
