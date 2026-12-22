"""Exercise DB-14 and project-restore upgrades against non-empty PostgreSQL data.

The source database is the fully migrated CI database after the integration
suite has inserted valid G6 history. The DB-14 clones cover the non-empty G6
history migration. Separate G7-M02 clones exercise a non-empty Snapshot / Case
module and batch-number backfill from 0019 through 0021 and a malformed Snapshot that must
fail closed with transactional rollback. Legacy project-restore behavior is
covered separately by `test_project_restore.py`. The source database is never
changed.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import asyncpg

BACKEND_DIR = Path(__file__).resolve().parents[1]
ADMIN_DSN = "postgresql://gametest:gametest@localhost:5432/postgres"
SOURCE_DATABASE = os.environ.get("DB14_SOURCE_DATABASE", "gametest_ai")
REVISION_G6_BASE = "0018_requirement_modules"
REVISION_G7_BASE = "0019_test_point_modules"
REVISION_HEAD = "0023_ai_task_execution_snapshot_immutable"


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
        # Remove the composite source-chain FK only in this disposable clone.
        # This simulates invalid pre-constraint history so the 0019 migration
        # preflight, rather than the already-installed 0018 FK, must reject it.
        await connection.execute(
            """
            ALTER TABLE test_point_generation_batches
            DROP CONSTRAINT IF EXISTS fk_test_point_generation_batches_analysis_source_chain
            """
        )
        await connection.execute(
            """
            ALTER TABLE test_case_generation_batches
            DROP CONSTRAINT IF EXISTS fk_test_case_generation_batches_source_chain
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
        revisions = {
            row["version_num"]
            for row in await connection.fetch("SELECT version_num FROM alembic_version")
        }
        expected_revisions = (
            {expected_revision, "0010_ai_configuration_audit"}
            if expected_revision in {REVISION_G6_BASE, REVISION_G7_BASE}
            else {expected_revision}
        )
        if revisions != expected_revisions:
            raise AssertionError(
                f"{database_name}: expected revisions {sorted(expected_revisions)}, "
                f"got {sorted(revisions)}"
            )
        has_g7_tables = await connection.fetchval(
            """
            SELECT to_regclass('public.test_case_generation_batches') IS NOT NULL
            """
        )
        expected_g7_tables = expected_revision in {REVISION_G6_BASE, REVISION_G7_BASE, REVISION_HEAD}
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
            if expected_revision == REVISION_HEAD:
                unassigned_snapshots = await connection.fetchval(
                    "SELECT count(*) FROM test_point_snapshots WHERE analysis_id IS NULL OR module_id IS NULL"
                )
                unassigned_cases = await connection.fetchval(
                    "SELECT count(*) FROM test_cases WHERE module_id IS NULL"
                )
                invalid_snapshot_modules = await connection.fetchval(
                    """
                    SELECT count(*) FROM test_point_snapshots snapshot
                    JOIN test_points point ON point.id=snapshot.source_test_point_id
                    JOIN test_case_generation_batches batch ON batch.id=snapshot.test_case_generation_batch_id
                    WHERE snapshot.analysis_id<>point.analysis_id
                       OR snapshot.module_id<>point.module_id
                       OR batch.analysis_id<>snapshot.analysis_id
                    """
                )
                invalid_case_modules = await connection.fetchval(
                    """
                    SELECT count(*) FROM test_cases test_case
                    JOIN test_point_snapshots snapshot ON snapshot.id=test_case.test_point_snapshot_id
                    WHERE test_case.module_id<>snapshot.module_id
                    """
                )
                if unassigned_snapshots or unassigned_cases or invalid_snapshot_modules or invalid_case_modules:
                    raise AssertionError(
                        f"{database_name}: G7 module inheritance integrity failed: "
                        f"snapshots={unassigned_snapshots}, cases={unassigned_cases}, "
                        f"snapshot_mismatch={invalid_snapshot_modules}, case_mismatch={invalid_case_modules}"
                    )
            case_constraint_names = await connection.fetch(
                """
                SELECT conname
                  FROM pg_constraint
                 WHERE conrelid='test_cases'::regclass
                   AND conname IN (
                     'uq_test_cases_item_case_key',
                     'uq_test_cases_batch_case_no',
                     'uq_test_cases_batch_case_key'
                   )
                """
            )
            installed_case_constraints = {row["conname"] for row in case_constraint_names}
            if installed_case_constraints != {
                "uq_test_cases_batch_case_no",
                "uq_test_cases_batch_case_key",
            }:
                raise AssertionError(
                    f"{database_name}: unexpected Case numbering constraints: "
                    f"{sorted(installed_case_constraints)}"
                )
            case_no_nullable = await connection.fetchval(
                """
                SELECT is_nullable
                  FROM information_schema.columns
                 WHERE table_schema='public'
                   AND table_name='test_cases'
                   AND column_name='case_no'
                """
            )
            if case_no_nullable != "NO":
                raise AssertionError(f"{database_name}: TestCase.case_no is nullable")
            invalid_batch_numbering = await connection.fetchval(
                """
                SELECT count(*)
                  FROM (
                    SELECT test_case_generation_batch_id,
                           count(*)::integer AS case_count,
                           min(case_no) AS first_no,
                           max(case_no) AS last_no,
                           count(DISTINCT case_no)::integer AS distinct_count
                      FROM test_cases
                     GROUP BY test_case_generation_batch_id
                    HAVING min(case_no) <> 1
                        OR max(case_no) <> count(*)
                        OR count(DISTINCT case_no) <> count(*)
                  ) AS invalid_batches
                """
            )
            if invalid_batch_numbering:
                raise AssertionError(
                    f"{database_name}: {invalid_batch_numbering} batches have non-contiguous Case numbers"
                )
            identity_trigger_count = await connection.fetchval(
                """
                SELECT count(*)
                  FROM pg_trigger AS trg
                  JOIN pg_class AS relation ON relation.oid=trg.tgrelid
                 WHERE NOT trg.tgisinternal
                   AND relation.relname='test_cases'
                   AND trg.tgname='trg_test_cases_identity_immutable'
                """
            )
            if identity_trigger_count != 1:
                raise AssertionError(
                    f"{database_name}: TestCase identity trigger was not restored"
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


async def _clear_g7_rows_for_disposable_migration_clone(database_name: str) -> None:
    """Remove only G7 rows in a disposable clone so its data can be seeded at 0019."""
    connection = await asyncpg.connect(
        f"postgresql://gametest:gametest@localhost:5432/{database_name}"
    )
    try:
        await connection.execute("SET session_replication_role = replica")
        await connection.execute("DELETE FROM test_case_versions")
        await connection.execute("DELETE FROM test_cases")
        await connection.execute("DELETE FROM test_case_generation_items")
        await connection.execute("DELETE FROM test_point_snapshots")
        await connection.execute("SET session_replication_role = origin")
    finally:
        await connection.close()


async def _seed_valid_g7_module_history(database_name: str) -> tuple[object, object, object]:
    """Create source-consistent historical Snapshot and Case rows before 0020."""
    connection = await asyncpg.connect(
        f"postgresql://gametest:gametest@localhost:5432/{database_name}"
    )
    try:
        source = await connection.fetchrow(
            """
            SELECT point.id AS point_id,
                   point.generation_batch_id AS source_batch_id,
                   point.analysis_id,
                   point.module_id,
                   point.organization_id,
                   point.project_id,
                   point.point_key,
                   point.current_version_id,
                   version.content_sha256,
                   version.content AS source_content,
                   batch.document_id,
                   batch.document_version_id
              FROM test_points AS point
              JOIN test_point_versions AS version
                ON version.id = point.current_version_id
               AND version.test_point_id = point.id
              JOIN test_point_generation_batches AS batch
                ON batch.id = point.generation_batch_id
             WHERE point.status = 'active'
               AND point.module_id IS NOT NULL
             ORDER BY point.created_at, point.id
             LIMIT 1
            """
        )
        if source is None:
            raise AssertionError(
                f"{database_name}: G7-M02 fixture requires an active modular TestPoint"
            )

        batch_id, snapshot_id, case_id, version_id = (
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
        )
        generation_item_id = uuid4()
        batch_no = await connection.fetchval(
            """
            SELECT COALESCE(MAX(batch_no), 0) + 1
              FROM test_case_generation_batches
             WHERE source_test_point_batch_id = $1
            """,
            source["source_batch_id"],
        )
        await connection.execute("SET session_replication_role = replica")
        await connection.execute(
            """
            INSERT INTO test_case_generation_batches (
                id, organization_id, project_id, document_id, document_version_id,
                analysis_id, source_test_point_batch_id, ai_task_id, batch_no,
                status, prompt_version_id, model_config_id, requested_by
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,'queued',$10,$11,$12)
            """,
            batch_id,
            source["organization_id"],
            source["project_id"],
            source["document_id"],
            source["document_version_id"],
            source["analysis_id"],
            source["source_batch_id"],
            uuid4(),
            batch_no,
            uuid4(),
            uuid4(),
            uuid4(),
        )
        await connection.execute(
            """
            INSERT INTO test_point_snapshots (
                id, organization_id, project_id, test_case_generation_batch_id,
                source_test_point_batch_id, source_test_point_id,
                source_test_point_version_id, point_key, content_snapshot, content_sha256
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb,$10)
            """,
            snapshot_id,
            source["organization_id"],
            source["project_id"],
            batch_id,
            source["source_batch_id"],
            source["point_id"],
            source["current_version_id"],
            source["point_key"],
            source["source_content"],
            source["content_sha256"],
        )
        legacy_summary = {
            "validated_cases": [{"case_key": "TC-0007", "content": {}}],
            "validation": {
                "validated_cases": [{"case_key": "TC-0007", "content": {}}]
            },
        }
        await connection.execute(
            """
            INSERT INTO test_case_generation_items (
                id, organization_id, project_id, test_case_generation_batch_id,
                test_point_snapshot_id, status, generated_count, validation_summary
            ) VALUES ($1,$2,$3,$4,$5,'succeeded',1,$6::jsonb)
            """,
            generation_item_id,
            source["organization_id"],
            source["project_id"],
            batch_id,
            snapshot_id,
            json.dumps(legacy_summary),
        )
        await connection.execute(
            """
            INSERT INTO test_cases (
                id, organization_id, project_id, test_case_generation_batch_id,
                generation_item_id, test_point_snapshot_id, case_key,
                current_version_id, current_version_no, current_content
            ) VALUES ($1,$2,$3,$4,$5,$6,'TC-0007',$7,1,'{}'::jsonb)
            """,
            case_id,
            source["organization_id"],
            source["project_id"],
            batch_id,
            generation_item_id,
            snapshot_id,
            version_id,
        )
        await connection.execute(
            """
            INSERT INTO test_case_versions (
                id, organization_id, project_id, test_case_id, version_no,
                content, content_sha256, change_source
            ) VALUES ($1,$2,$3,$4,1,'{}'::jsonb,repeat('0',64),'generated')
            """,
            version_id,
            source["organization_id"],
            source["project_id"],
            case_id,
        )
        await connection.execute("SET session_replication_role = origin")
        return snapshot_id, case_id, source["point_id"]
    finally:
        await connection.close()


async def _seed_g8_10_case_numbering_collision_history(database_name: str) -> object:
    """Seed historical keys whose batch renumbering collides under the legacy Item constraint."""
    connection = await asyncpg.connect(
        f"postgresql://gametest:gametest@localhost:5432/{database_name}"
    )
    try:
        source = await connection.fetchrow(
            """
            SELECT point.id AS point_id,
                   point.generation_batch_id AS source_batch_id,
                   point.analysis_id,
                   point.module_id,
                   point.organization_id,
                   point.project_id,
                   point.point_key,
                   point.current_version_id,
                   version.content_sha256,
                   version.content AS source_content,
                   batch.document_id,
                   batch.document_version_id
              FROM test_points AS point
              JOIN test_point_versions AS version
                ON version.id=point.current_version_id
               AND version.test_point_id=point.id
              JOIN test_point_generation_batches AS batch
                ON batch.id=point.generation_batch_id
             WHERE point.status='active'
               AND point.module_id IS NOT NULL
             ORDER BY point.created_at, point.id
             LIMIT 1
            """
        )
        if source is None:
            raise AssertionError(
                f"{database_name}: G8-10 collision fixture requires one active modular TestPoint"
            )

        first = dict(source)
        second = dict(source)
        second_point_id, second_version_id = uuid4(), uuid4()
        second_point_key = f"{source['point_key']}-G8-10-{second_point_id.hex[:8]}"
        second.update(
            point_id=second_point_id,
            current_version_id=second_version_id,
            point_key=second_point_key,
        )
        await connection.execute("SET session_replication_role = replica")
        await connection.execute(
            """
            INSERT INTO test_points (
                id, organization_id, project_id, generation_batch_id, analysis_id,
                module_id, point_key, current_version_id, current_version_no,
                current_content, status
            )
            SELECT $1, organization_id, project_id, generation_batch_id, analysis_id,
                   module_id, $2, $3, 1, current_content, 'active'
              FROM test_points
             WHERE id=$4
            """,
            second_point_id, second_point_key, second_version_id, source["point_id"],
        )
        await connection.execute(
            """
            INSERT INTO test_point_versions (
                id, organization_id, project_id, test_point_id, version_no,
                content, content_sha256, change_source, change_summary, created_by
            )
            SELECT $1, organization_id, project_id, $2, 1,
                   content, content_sha256, change_source, change_summary, created_by
              FROM test_point_versions
             WHERE id=$3
            """,
            second_version_id, second_point_id, source["current_version_id"],
        )

        batch_id = uuid4()
        first_snapshot_id, second_snapshot_id = uuid4(), uuid4()
        first_item_id, second_item_id = uuid4(), uuid4()
        first_case_id = uuid4()
        collision_case_id, displaced_case_id = uuid4(), uuid4()
        first_version_id = uuid4()
        collision_version_id, displaced_version_id = uuid4(), uuid4()
        batch_no = await connection.fetchval(
            """
            SELECT COALESCE(MAX(batch_no), 0) + 1
              FROM test_case_generation_batches
             WHERE source_test_point_batch_id=$1
            """,
            first["source_batch_id"],
        )

        await connection.execute("SET session_replication_role = replica")
        await connection.execute(
            """
            INSERT INTO test_case_generation_batches (
                id, organization_id, project_id, document_id, document_version_id,
                analysis_id, source_test_point_batch_id, ai_task_id, batch_no,
                status, prompt_version_id, model_config_id, requested_by
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,'queued',$10,$11,$12)
            """,
            batch_id, first["organization_id"], first["project_id"],
            first["document_id"], first["document_version_id"], first["analysis_id"],
            first["source_batch_id"], uuid4(), batch_no, uuid4(), uuid4(), uuid4(),
        )

        for snapshot_id, source in (
            (first_snapshot_id, first),
            (second_snapshot_id, second),
        ):
            await connection.execute(
                """
                INSERT INTO test_point_snapshots (
                    id, organization_id, project_id, test_case_generation_batch_id,
                    source_test_point_batch_id, source_test_point_id,
                    source_test_point_version_id, point_key, content_snapshot, content_sha256
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb,$10)
                """,
                snapshot_id, source["organization_id"], source["project_id"], batch_id,
                source["source_batch_id"], source["point_id"], source["current_version_id"],
                source["point_key"], source["source_content"], source["content_sha256"],
            )

        first_summary = {
            "validated_cases": [{"case_key": "TC-0007", "content": {}}],
            "validation": {"validated_cases": [{"case_key": "TC-0007", "content": {}}]},
        }
        second_summary = {
            "validated_cases": [
                {"case_key": "TC-0001", "content": {}},
                {"case_key": "TC-0002", "content": {}},
            ],
            "validation": {
                "validated_cases": [
                    {"case_key": "TC-0001", "content": {}},
                    {"case_key": "TC-0002", "content": {}},
                ]
            },
        }
        for item_id, snapshot_id, summary, generated_count in (
            (first_item_id, first_snapshot_id, first_summary, 1),
            (second_item_id, second_snapshot_id, second_summary, 2),
        ):
            await connection.execute(
                """
                INSERT INTO test_case_generation_items (
                    id, organization_id, project_id, test_case_generation_batch_id,
                    test_point_snapshot_id, status, generated_count, validation_summary
                ) VALUES ($1,$2,$3,$4,$5,'succeeded',$6,$7::jsonb)
                """,
                item_id, first["organization_id"], first["project_id"], batch_id,
                snapshot_id, generated_count, json.dumps(summary),
            )

        # The first row in the second Item moves from TC-0001 to TC-0002,
        # while its sibling still owns TC-0002 under the legacy Item constraint.
        case_rows = (
            (first_case_id, first_item_id, first_snapshot_id, "TC-0007", first_version_id),
            (collision_case_id, second_item_id, second_snapshot_id, "TC-0001", collision_version_id),
            (displaced_case_id, second_item_id, second_snapshot_id, "TC-0002", displaced_version_id),
        )
        for case_id, item_id, snapshot_id, case_key, version_id in case_rows:
            await connection.execute(
                """
                INSERT INTO test_cases (
                    id, organization_id, project_id, test_case_generation_batch_id,
                    generation_item_id, test_point_snapshot_id, case_key,
                    current_version_id, current_version_no, current_content
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,1,'{}'::jsonb)
                """,
                case_id, first["organization_id"], first["project_id"], batch_id,
                item_id, snapshot_id, case_key, version_id,
            )
            await connection.execute(
                """
                INSERT INTO test_case_versions (
                    id, organization_id, project_id, test_case_id, version_no,
                    content, content_sha256, change_source
                ) VALUES ($1,$2,$3,$4,1,'{}'::jsonb,repeat('0',64),'generated')
                """,
                version_id, first["organization_id"], first["project_id"], case_id,
            )
        await connection.execute("SET session_replication_role = origin")
        return batch_id
    finally:
        await connection.close()


async def _verify_g8_10_case_numbering_collision_history(
    database_name: str, batch_id: object
) -> None:
    connection = await asyncpg.connect(
        f"postgresql://gametest:gametest@localhost:5432/{database_name}"
    )
    try:
        rows = await connection.fetch(
            """
            SELECT test_case.case_no, test_case.case_key,
                   item.validation_summary -> 'validated_cases' AS validated_cases,
                   item.validation_summary #> '{validation,validated_cases}' AS nested_cases,
                   batch.result_summary ->> 'generated_count' AS generated_count,
                   batch.result_summary #>> '{case_numbering,start}' AS numbering_start,
                   batch.result_summary #>> '{case_numbering,end}' AS numbering_end
              FROM test_cases AS test_case
              JOIN test_case_generation_items AS item ON item.id=test_case.generation_item_id
              JOIN test_case_generation_batches AS batch
                ON batch.id=test_case.test_case_generation_batch_id
             WHERE batch.id=$1
             ORDER BY test_case.case_no
            """,
            batch_id,
        )
        expected = [(1, "TC-0001"), (2, "TC-0002"), (3, "TC-0003")]
        actual = [(row["case_no"], row["case_key"]) for row in rows]
        if actual != expected:
            raise AssertionError(
                f"{database_name}: G8-10 collision migration produced {actual}, "
                f"expected {expected}"
            )
        first_validated = json.loads(rows[0]["validated_cases"])
        first_nested = json.loads(rows[0]["nested_cases"])
        second_validated = json.loads(rows[1]["validated_cases"])
        second_nested = json.loads(rows[1]["nested_cases"])
        if (
            first_validated[0]["case_key"] != "TC-0001"
            or first_nested[0]["case_key"] != "TC-0001"
            or [item["case_key"] for item in second_validated]
            != ["TC-0002", "TC-0003"]
            or [item["case_key"] for item in second_nested]
            != ["TC-0002", "TC-0003"]
            or any(row["generated_count"] != "3" for row in rows)
            or any(row["numbering_start"] != "TC-0001" for row in rows)
            or any(row["numbering_end"] != "TC-0003" for row in rows)
        ):
            raise AssertionError(
                f"{database_name}: G8-10 collision fixture summaries were not synchronized"
            )
    finally:
        await connection.close()


async def _verify_valid_g7_module_backfill(
    database_name: str,
    snapshot_id: object,
    case_id: object,
    point_id: object,
) -> None:
    connection = await asyncpg.connect(
        f"postgresql://gametest:gametest@localhost:5432/{database_name}"
    )
    try:
        row = await connection.fetchrow(
            """
            SELECT snapshot.analysis_id,
                   snapshot.module_id,
                   point.analysis_id AS source_analysis_id,
                   point.module_id AS source_module_id,
                   test_case.module_id AS case_module_id,
                   test_case.case_no,
                   test_case.case_key,
                   module.module_order,
                   batch.result_summary ->> 'generated_count' AS generated_count,
                   batch.result_summary #>> '{case_numbering,start}' AS numbering_start,
                   batch.result_summary #>> '{case_numbering,end}' AS numbering_end,
                   item.validation_summary #>> '{validated_cases,0,case_key}' AS item_case_key,
                   item.validation_summary #>> '{validation,validated_cases,0,case_key}' AS nested_item_case_key
              FROM test_point_snapshots AS snapshot
              JOIN test_points AS point ON point.id = snapshot.source_test_point_id
              JOIN test_cases AS test_case
                ON test_case.test_point_snapshot_id = snapshot.id
              JOIN requirement_analysis_modules AS module
                ON module.id=snapshot.module_id
               AND module.analysis_id=snapshot.analysis_id
              JOIN test_case_generation_batches AS batch
                ON batch.id=snapshot.test_case_generation_batch_id
              JOIN test_case_generation_items AS item
                ON item.id=test_case.generation_item_id
             WHERE snapshot.id = $1
               AND test_case.id = $2
               AND point.id = $3
            """,
            snapshot_id,
            case_id,
            point_id,
        )
        if row is None or (
            row["analysis_id"] != row["source_analysis_id"]
            or row["module_id"] != row["source_module_id"]
            or row["case_module_id"] != row["module_id"]
            or row["case_no"] != 1
            or row["case_key"] != "TC-0001"
            or row["module_order"] is None
            or row["generated_count"] != "1"
            or row["numbering_start"] != "TC-0001"
            or row["numbering_end"] != "TC-0001"
            or row["item_case_key"] != "TC-0001"
            or row["nested_item_case_key"] != "TC-0001"
        ):
            raise AssertionError(
                f"{database_name}: G7-M02 historical Snapshot/Case backfill mismatch"
            )

        try:
            async with connection.transaction():
                await connection.execute(
                    """
                    INSERT INTO test_cases (
                        id, organization_id, project_id, test_case_generation_batch_id,
                        generation_item_id, test_point_snapshot_id, module_id, case_no, case_key,
                        current_version_id, current_version_no, current_content
                    )
                    SELECT $1, organization_id, project_id, test_case_generation_batch_id,
                           generation_item_id, test_point_snapshot_id, $2, 2,
                           'TC-DB14-MODULE-MISMATCH', $3, 1, '{}'::jsonb
                      FROM test_cases WHERE id=$4
                    """,
                    uuid4(),
                    uuid4(),
                    uuid4(),
                    case_id,
                )
        except asyncpg.ForeignKeyViolationError as error:
            if "fk_test_cases_snapshot_module_scope" not in str(error):
                raise
        else:
            raise AssertionError(
                f"{database_name}: PostgreSQL accepted a Case with a mismatched Snapshot module"
            )

        try:
            await connection.execute(
                "UPDATE test_cases SET module_id=$1 WHERE id=$2", uuid4(), case_id
            )
        except asyncpg.PostgresError as error:
            if "test case source identity is immutable" not in str(error):
                raise
        else:
            raise AssertionError(f"{database_name}: Case module identity was mutable")

        try:
            await connection.execute(
                "UPDATE test_point_snapshots SET created_at=created_at WHERE id=$1",
                snapshot_id,
            )
        except asyncpg.PostgresError as error:
            if "test point snapshots are immutable" not in str(error):
                raise
        else:
            raise AssertionError(f"{database_name}: Snapshot append-only guard was bypassed")
    finally:
        await connection.close()


async def main() -> None:
    suffix = uuid4().hex[:8]
    valid_database = f"db14_valid_{suffix}"
    invalid_database = f"db14_invalid_{suffix}"
    m02_valid_database = f"g7m02_valid_{suffix}"
    m02_invalid_database = f"g7m02_invalid_{suffix}"
    g8m10_collision_database = f"g8m10_collision_{suffix}"
    admin = await asyncpg.connect(ADMIN_DSN)
    try:
        await _create_clone(admin, valid_database)
        await _create_clone(admin, invalid_database)
        await _create_clone(admin, m02_valid_database)
        await _create_clone(admin, m02_invalid_database)
        await _create_clone(admin, g8m10_collision_database)

        for database_name in (valid_database, invalid_database):
            await _clear_g7_rows_for_disposable_migration_clone(database_name)
            renamed_prompts = await _prepare_legacy_prompt_code_scope(database_name)
            print(
                f"{database_name}: normalized {renamed_prompts} prompt codes "
                "in disposable clone for legacy downgrade."
            )
            _run_alembic(database_name, "downgrade", REVISION_G6_BASE)
            await _verify_database_state(database_name, REVISION_G6_BASE)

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

        await _seed_invalid_legacy_chain(invalid_database)
        failure_output = _run_alembic(invalid_database, "upgrade", "head", expect_success=False)
        if "DB-14 preflight failed" not in failure_output:
            raise AssertionError(
                "Invalid historical upgrade failed for an unexpected reason:\\n" + failure_output
            )
        await _verify_database_state(invalid_database, REVISION_G6_BASE)

        # Exercise 0019 -> 0021 independently on disposable clones.
        for database_name in (m02_valid_database, m02_invalid_database):
            await _clear_g7_rows_for_disposable_migration_clone(database_name)
            _run_alembic(database_name, "downgrade", REVISION_G7_BASE)
            await _verify_database_state(database_name, REVISION_G7_BASE)

        await _clear_g7_rows_for_disposable_migration_clone(g8m10_collision_database)
        _run_alembic(g8m10_collision_database, "downgrade", REVISION_G7_BASE)
        await _verify_database_state(g8m10_collision_database, REVISION_G7_BASE)

        snapshot_id, case_id, point_id = await _seed_valid_g7_module_history(
            m02_valid_database
        )
        collision_batch_id = await _seed_g8_10_case_numbering_collision_history(
            g8m10_collision_database
        )
        _run_alembic(m02_valid_database, "upgrade", "head")
        await _verify_database_state(m02_valid_database, REVISION_HEAD)
        await _verify_valid_g7_module_backfill(
            m02_valid_database, snapshot_id, case_id, point_id
        )
        _run_alembic(g8m10_collision_database, "upgrade", "head")
        await _verify_database_state(g8m10_collision_database, REVISION_HEAD)
        await _verify_g8_10_case_numbering_collision_history(
            g8m10_collision_database, collision_batch_id
        )

        # Insert deliberately orphaned historical Snapshot data in a disposable
        # clone. The migration must fail closed and roll back columns and trigger DDL.
        invalid_connection = await asyncpg.connect(
            f"postgresql://gametest:gametest@localhost:5432/{m02_invalid_database}"
        )
        try:
            await invalid_connection.execute(
                """
                DO $$
                DECLARE item record;
                BEGIN
                  FOR item IN
                    SELECT conname FROM pg_constraint
                     WHERE conrelid='test_point_snapshots'::regclass AND contype='f'
                  LOOP
                    EXECUTE format('ALTER TABLE test_point_snapshots DROP CONSTRAINT %I', item.conname);
                  END LOOP;
                END
                $$
                """
            )
            await invalid_connection.execute(
                """
                INSERT INTO test_point_snapshots (
                    id, organization_id, project_id, test_case_generation_batch_id,
                    source_test_point_batch_id, source_test_point_id,
                    source_test_point_version_id, point_key, content_snapshot, content_sha256
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,'DB14-ORPHAN','{}'::jsonb,repeat('a',64))
                """,
                uuid4(), uuid4(), uuid4(), uuid4(), uuid4(), uuid4(), uuid4(),
            )
        finally:
            await invalid_connection.close()

        failed_output = _run_alembic(
            m02_invalid_database, "upgrade", "head", expect_success=False
        )
        if "G7-M02 invalid Snapshot source chain" not in failed_output:
            raise AssertionError(
                "G7-M02 invalid history failed for an unexpected reason:\\n" + failed_output
            )
        await _verify_database_state(m02_invalid_database, REVISION_G7_BASE)
        rollback_connection = await asyncpg.connect(
            f"postgresql://gametest:gametest@localhost:5432/{m02_invalid_database}"
        )
        try:
            partial_columns = await rollback_connection.fetch(
                """
                SELECT column_name FROM information_schema.columns
                 WHERE table_name='test_point_snapshots'
                   AND column_name IN ('analysis_id','module_id')
                """
            )
            if partial_columns:
                raise AssertionError("G7-M02 failed migration left partial Snapshot columns")
            restored_trigger = await rollback_connection.fetchval(
                """
                SELECT count(*) FROM pg_trigger t
                JOIN pg_class c ON c.oid=t.tgrelid
                WHERE NOT t.tgisinternal AND c.relname='test_point_snapshots'
                  AND t.tgname='trg_test_point_snapshots_append_only'
                """
            )
            if restored_trigger != 1:
                raise AssertionError("G7-M02 rollback did not restore Snapshot append-only")
        finally:
            await rollback_connection.close()
        print(
            "G7-M02 PostgreSQL migration matrix passed: non-empty Snapshot/Case backfill, "
            "negative module FK/immutability checks and invalid-history rollback."
        )
        print(
            "G8-10 PostgreSQL collision regression passed: historical Item keys overlap "
            "the new batch sequence and validation summaries were synchronized."
        )
        print(
            "DB-14 non-empty PostgreSQL migration matrix passed: "
            "valid G6 history upgraded from 0018; mismatched history was rejected and rolled back."
        )
    finally:
        await _drop_database(admin, valid_database)
        await _drop_database(admin, invalid_database)
        await _drop_database(admin, m02_valid_database)
        await _drop_database(admin, m02_invalid_database)
        await _drop_database(admin, g8m10_collision_database)
        await admin.close()


if __name__ == "__main__":
    asyncio.run(main())
