"""Exercise DB-14 and project-restore upgrades against non-empty PostgreSQL data.

The source database is the fully migrated CI database after the integration
suite has inserted valid G6 history. Two isolated clones are downgraded to
0013: one must upgrade through the current head, including the legacy
deleted-project fallback; the other receives a mismatched legacy source
reference and must fail the DB-14 preflight transactionally. Before downgrade,
the disposable clones normalize prompt-code collisions that are valid under
0017 business-type scoping but cannot exist under the older 0016 uniqueness
rule. The source database is never changed.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg

BACKEND_DIR = Path(__file__).resolve().parents[1]
ADMIN_DSN = "postgresql://gametest:gametest@localhost:5432/postgres"
SOURCE_DATABASE = os.environ.get("DB14_SOURCE_DATABASE", "gametest_ai")
REVISION_0013 = "0013_test_points"
REVISION_HEAD = "0019_test_point_modules"


def _run_alembic(database_name: str, *arguments: str, expect_success: bool = True) -> str:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = (
        f"postgresql+asyncpg://gametest:gametest@localhost:5432/{database_name}"
    )
    result = subprocess.run(
        ["uv", "run", "alembic", *arguments],
        cwd=BACKEND_DIR,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stdout + result.stderr
    if expect_success and result.returncode != 0:
        raise RuntimeError(f"Alembic {' '.join(arguments)} failed:\\n{output}")
    if not expect_success and result.returncode == 0:
        raise AssertionError(f"Alembic {' '.join(arguments)} unexpectedly succeeded")
    return output


async def _create_clone(admin: asyncpg.Connection, database_name: str) -> None:
    await admin.execute(f'CREATE DATABASE "{database_name}" TEMPLATE "{SOURCE_DATABASE}"')


async def _drop_database(admin: asyncpg.Connection, database_name: str) -> None:
    await admin.execute(
        """
        SELECT pg_terminate_backend(pid)
          FROM pg_stat_activity
         WHERE datname = $1 AND pid <> pg_backend_pid()
        """,
        database_name,
    )
    await admin.execute(f'DROP DATABASE IF EXISTS "{database_name}"')


async def _prepare_legacy_prompt_code_scope(database_name: str) -> int:
    """Make a disposable clone representable by the older org+code unique index.

    0017 intentionally allows the same code in different business types. The
    legacy 0016 index did not. Rename only duplicate codes in this disposable
    clone; prompt-version and analysis references use immutable row IDs.
    """
    connection = await asyncpg.connect(
        f"postgresql://gametest:gametest@localhost:5432/{database_name}"
    )
    try:
        rows = await connection.fetch(
            """
            WITH ranked AS (
                SELECT
                    id,
                    row_number() OVER (
                        PARTITION BY organization_id, code
                        ORDER BY business_type, id
                    ) AS scope_rank
                FROM prompt_templates
            )
            UPDATE prompt_templates AS template
               SET code = 'db14-legacy-' || replace(template.id::text, '-', '')
              FROM ranked
             WHERE ranked.id = template.id
               AND ranked.scope_rank > 1
            RETURNING template.id
            """
        )
        remaining = await connection.fetchval(
            """
            SELECT count(*)
              FROM (
                  SELECT organization_id, code
                    FROM prompt_templates
                   GROUP BY organization_id, code
                  HAVING count(*) > 1
              ) AS duplicate_scopes
            """
        )
        if remaining:
            raise AssertionError(
                f"{database_name}: legacy prompt-code collisions remain: {remaining}"
            )
        return len(rows)
    finally:
        await connection.close()


async def _seed_legacy_deleted_project(database_name: str) -> UUID:
    connection = await asyncpg.connect(
        f"postgresql://gametest:gametest@localhost:5432/{database_name}"
    )
    try:
        project_id = await connection.fetchval(
            "SELECT id FROM projects ORDER BY created_at, id LIMIT 1"
        )
        if project_id is None:
            raise AssertionError("The non-empty migration fixture has no project")
        # Simulate a pre-0015 soft delete: legacy code had already overwritten
        # status to archived and did not preserve the former status.
        await connection.execute(
            """
            UPDATE projects
               SET status = 'archived', deleted_at = now()
             WHERE id = $1
            """,
            project_id,
        )
        return project_id
    finally:
        await connection.close()


async def _verify_legacy_deleted_project_default(database_name: str, project_id: UUID) -> None:
    connection = await asyncpg.connect(
        f"postgresql://gametest:gametest@localhost:5432/{database_name}"
    )
    try:
        restored_status = await connection.fetchval(
            "SELECT deleted_previous_status FROM projects WHERE id = $1",
            project_id,
        )
        if restored_status != "active":
            raise AssertionError(
                "Legacy deleted project must receive active compatibility default; "
                f"got {restored_status!r}"
            )
    finally:
        await connection.close()


async def _seed_invalid_legacy_chain(database_name: str) -> None:
    connection = await asyncpg.connect(
        f"postgresql://gametest:gametest@localhost:5432/{database_name}"
    )
    try:
        source = await connection.fetchrow(
            """
            SELECT batch.id, batch.document_version_id
              FROM test_point_generation_batches AS batch
              JOIN requirement_analyses AS analysis
                ON analysis.id = batch.analysis_id
               AND analysis.document_version_id = batch.document_version_id
               AND analysis.requirement_document_id = batch.document_id
               AND analysis.organization_id = batch.organization_id
               AND analysis.project_id = batch.project_id
             ORDER BY batch.created_at, batch.id
             LIMIT 1
            """
        )
        if source is None:
            raise AssertionError("The non-empty migration fixture has no valid G6 source batch")

        alternate_version_id = uuid4()
        await connection.execute(
            """
            INSERT INTO requirement_document_versions (
                id, organization_id, project_id, requirement_document_id,
                version_no, extracted_text, content_sha256, parse_status, created_by
            )
            SELECT $1, organization_id, project_id, requirement_document_id,
                   (SELECT COALESCE(MAX(version_no), 0) + 1
                      FROM requirement_document_versions
                     WHERE requirement_document_id = versions.requirement_document_id),
                   'DB-14 invalid legacy-chain fixture',
                   repeat('a', 64), 'succeeded', created_by
              FROM requirement_document_versions AS versions
             WHERE id = $2
            """,
            alternate_version_id,
            source["document_version_id"],
        )
        # The G6 batch snapshot trigger correctly protects normal writes. Drop
        # it only in this disposable clone to simulate pre-existing bad history.
        await connection.execute(
            """
            DROP TRIGGER IF EXISTS trg_test_point_generation_batches_snapshot_immutable
            ON test_point_generation_batches
            """
        )
        await connection.execute(
            """
            UPDATE test_point_generation_batches
               SET document_version_id = $1
             WHERE id = $2
            """,
            alternate_version_id,
            source["id"],
        )
        mismatch = await connection.fetchval(
            """
            SELECT COUNT(*)
              FROM test_point_generation_batches AS batch
              LEFT JOIN requirement_analyses AS analysis
                ON analysis.id = batch.analysis_id
               AND analysis.document_version_id = batch.document_version_id
               AND analysis.requirement_document_id = batch.document_id
               AND analysis.organization_id = batch.organization_id
               AND analysis.project_id = batch.project_id
             WHERE analysis.id IS NULL AND batch.id = $1
            """,
            source["id"],
        )
        if mismatch != 1:
            raise AssertionError("The invalid legacy fixture did not violate the source chain")
    finally:
        await connection.close()


async def _verify_database_state(database_name: str, expected_revision: str) -> None:
    connection = await asyncpg.connect(
        f"postgresql://gametest:gametest@localhost:5432/{database_name}"
    )
    try:
        revision = await connection.fetchval("SELECT version_num FROM alembic_version")
        if revision != expected_revision:
            raise AssertionError(
                f"{database_name}: expected revision {expected_revision}, got {revision}"
            )
        has_g7_tables = await connection.fetchval(
            """
            SELECT to_regclass('public.test_case_generation_batches') IS NOT NULL
            """
        )
        expected_g7_tables = expected_revision != REVISION_0013
        if has_g7_tables != expected_g7_tables:
            raise AssertionError(
                f"{database_name}: G7 table presence {has_g7_tables} "
                f"does not match revision {expected_revision}"
            )
        if expected_revision == REVISION_HEAD:
            analyses_without_one_other = await connection.fetchval(
                """
                SELECT count(*)
                  FROM requirement_analyses AS analysis
                 WHERE (
                     SELECT count(*)
                       FROM requirement_analysis_modules AS module
                      WHERE module.analysis_id = analysis.id
                        AND module.organization_id = analysis.organization_id
                        AND module.project_id = analysis.project_id
                        AND module.is_other
                 ) <> 1
                """
            )
            invalid_question_modules = await connection.fetchval(
                """
                SELECT count(*)
                  FROM requirement_questions AS question
                  LEFT JOIN requirement_analysis_modules AS module
                    ON module.id = question.module_id
                   AND module.analysis_id = question.analysis_id
                   AND module.organization_id = question.organization_id
                   AND module.project_id = question.project_id
                 WHERE module.id IS NULL
                """
            )
            invalid_event_modules = await connection.fetchval(
                """
                SELECT count(*)
                  FROM question_resolution_events AS event
                  LEFT JOIN requirement_questions AS question
                    ON question.id = event.question_id
                   AND question.module_id = event.module_id
                   AND question.analysis_id = event.analysis_id
                   AND question.organization_id = event.organization_id
                   AND question.project_id = event.project_id
                 WHERE question.id IS NULL
                """
            )
            unassigned_test_points = await connection.fetchval(
                """
                SELECT count(*)
                  FROM test_points
                 WHERE analysis_id IS NULL OR module_id IS NULL
                """
            )
            invalid_test_point_modules = await connection.fetchval(
                """
                SELECT count(*)
                  FROM test_points AS point
                  JOIN test_point_generation_batches AS batch
                    ON batch.id = point.generation_batch_id
                   AND batch.analysis_id = point.analysis_id
                   AND batch.organization_id = point.organization_id
                   AND batch.project_id = point.project_id
                  LEFT JOIN requirement_analysis_modules AS module
                    ON module.id = point.module_id
                   AND module.analysis_id = point.analysis_id
                   AND module.organization_id = point.organization_id
                   AND module.project_id = point.project_id
                 WHERE module.id IS NULL
                """
            )
            invalid_test_point_sources = await connection.fetchval(
                """
                SELECT count(*)
                  FROM (
                    SELECT point.id
                      FROM test_points AS point
                      JOIN test_point_generation_batches AS batch
                        ON batch.id = point.generation_batch_id
                     CROSS JOIN LATERAL jsonb_array_elements(
                       CASE
                         WHEN jsonb_typeof(batch.context_snapshot -> 'business_rules') = 'array'
                         THEN batch.context_snapshot -> 'business_rules'
                         ELSE COALESCE(batch.context_snapshot #> '{analysis_result,business_rules}', '[]'::jsonb)
                       END
                     ) AS rule_item(value)
                     WHERE rule_item.value ->> 'rule_id'
                           = point.current_content ->> 'requirement_id'
                     GROUP BY point.id
                    HAVING count(*) <> 1
                  ) AS invalid_sources
                """
            )
            if (
                analyses_without_one_other
                or invalid_question_modules
                or invalid_event_modules
                or unassigned_test_points
                or invalid_test_point_modules
                or invalid_test_point_sources
            ):
                raise AssertionError(
                    f"{database_name}: module backfill integrity failed: "
                    f"analyses={analyses_without_one_other}, "
                    f"questions={invalid_question_modules}, events={invalid_event_modules}, "
                    f"unassigned_test_points={unassigned_test_points}, "
                    f"invalid_test_point_modules={invalid_test_point_modules}, "
                    f"invalid_test_point_sources={invalid_test_point_sources}"
                )
    finally:
        await connection.close()


async def _verify_test_point_module_assignment_immutable(database_name: str) -> None:
    connection = await asyncpg.connect(
        f"postgresql://gametest:gametest@localhost:5432/{database_name}"
    )
    try:
        source = await connection.fetchrow(
            """
            SELECT id, module_id, analysis_id, organization_id, project_id
              FROM test_points
             ORDER BY created_at, id
             LIMIT 1
            """
        )
        if source is None:
            raise AssertionError(
                f"{database_name}: no TestPoint for immutability verification"
            )
        alternate_module_id = uuid4()
        transaction = connection.transaction()
        await transaction.start()
        try:
            await connection.execute(
                """
                INSERT INTO requirement_analysis_modules (
                    id, organization_id, project_id, analysis_id,
                    module_key, module_name, is_other
                ) VALUES ($1, $2, $3, $4, $5, 'DB14 immutable assignment probe', false)
                """,
                alternate_module_id, source["organization_id"], source["project_id"],
                source["analysis_id"], f"DB14-{alternate_module_id.hex[:12].upper()}",
            )
            try:
                await connection.execute(
                    "UPDATE test_points SET module_id = $1 WHERE id = $2",
                    alternate_module_id, source["id"],
                )
            except asyncpg.PostgresError as error:
                if "test point module assignment is immutable" not in str(error):
                    raise
            else:
                raise AssertionError(
                    f"{database_name}: TestPoint module update was not rejected"
                )
        finally:
            await transaction.rollback()
        current_module_id = await connection.fetchval(
            "SELECT module_id FROM test_points WHERE id = $1", source["id"]
        )
        if current_module_id != source["module_id"]:
            raise AssertionError(
                f"{database_name}: rejected update changed module assignment"
            )
    finally:
        await connection.close()


async def main() -> None:
    suffix = uuid4().hex[:8]
    valid_database = f"db14_valid_{suffix}"
    invalid_database = f"db14_invalid_{suffix}"
    admin = await asyncpg.connect(ADMIN_DSN)
    try:
        await _create_clone(admin, valid_database)
        await _create_clone(admin, invalid_database)

        for database_name in (valid_database, invalid_database):
            renamed_prompts = await _prepare_legacy_prompt_code_scope(database_name)
            print(
                f"{database_name}: normalized {renamed_prompts} prompt codes "
                "in disposable clone for legacy downgrade."
            )
            _run_alembic(database_name, "downgrade", REVISION_0013)
            await _verify_database_state(database_name, REVISION_0013)

        # Seed a legacy deleted project after downgrading so 0015 must backfill
        # its compatibility status from the pre-restore schema.
        legacy_project_id = await _seed_legacy_deleted_project(valid_database)

        # Existing G6 history is non-empty and source-consistent in this clone.
        valid_connection = await asyncpg.connect(
            f"postgresql://gametest:gametest@localhost:5432/{valid_database}"
        )
        try:
            valid_count = await valid_connection.fetchval(
                "SELECT COUNT(*) FROM test_point_generation_batches"
            )
            if valid_count < 1:
                raise AssertionError("Valid migration matrix requires non-empty G6 history")
        finally:
            await valid_connection.close()

        _run_alembic(valid_database, "upgrade", "head")
        await _verify_database_state(valid_database, REVISION_HEAD)
        await _verify_test_point_module_assignment_immutable(valid_database)
        await _verify_legacy_deleted_project_default(valid_database, legacy_project_id)

        await _seed_invalid_legacy_chain(invalid_database)
        failure_output = _run_alembic(invalid_database, "upgrade", "head", expect_success=False)
        if "DB-14 preflight failed" not in failure_output:
            raise AssertionError(
                "Invalid historical upgrade failed for an unexpected reason:\\n" + failure_output
            )
        await _verify_database_state(invalid_database, REVISION_0013)
        print(
            "DB-14 non-empty PostgreSQL migration matrix passed: "
            "valid history upgraded; mismatched history was rejected and rolled back."
        )
    finally:
        await _drop_database(admin, valid_database)
        await _drop_database(admin, invalid_database)
        await admin.close()


if __name__ == "__main__":
    asyncio.run(main())
