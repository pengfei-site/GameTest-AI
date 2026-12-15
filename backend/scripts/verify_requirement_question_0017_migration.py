"""Run migrations 0017-0021 against an isolated, real PostgreSQL database.

Starts at revision 0016 with a representative legacy requirement_questions
table and row, then exercises both actual Alembic revisions and their PostgreSQL DDL.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import uuid
from pathlib import Path

import asyncpg
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
BASE_URL = make_url(os.environ["DATABASE_URL"])
REVISION_0016 = "0016_auth_refresh_sessions"
REVISION_0017 = "0017_requirement_question_v2"
REVISION_0018 = "0018_question_clarify_rev"
REVISION_0019 = "0019_ai_task_snapshot_immutable"
REVISION_0021 = "0021_ra1_question_payload"


def _database_url(database_name: str) -> str:
    return BASE_URL.set(database=database_name).render_as_string(hide_password=False)


async def _connect(database_name: str) -> asyncpg.Connection:
    connection = await asyncpg.connect(
        BASE_URL.set(drivername="postgresql", database=database_name).render_as_string(
            hide_password=False
        )
    )
    await connection.set_type_codec(
        "jsonb", schema="pg_catalog", encoder=json.dumps, decoder=json.loads, format="text"
    )
    return connection


def _run_alembic(database_name: str, *arguments: str) -> str:
    environment = os.environ.copy()
    environment["DATABASE_URL"] = _database_url(database_name)
    result = subprocess.run(
        ["uv", "run", "alembic", *arguments],
        cwd=BACKEND_DIR,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stdout + result.stderr
    if result.returncode != 0:
        raise RuntimeError(f"Alembic {' '.join(arguments)} failed:\\n{output}")
    return output


async def _assert_rejected(
    connection: asyncpg.Connection,
    statement: str,
    expected_exception: type[Exception],
    label: str,
) -> None:
    try:
        await connection.execute(statement)
    except expected_exception:
        print(f"PASS: PostgreSQL rejected {label}")
    else:
        raise AssertionError(f"PostgreSQL unexpectedly accepted {label}")


async def _verify_columns(connection: asyncpg.Connection, upgraded: bool) -> None:
    rows = await connection.fetch(
        """
        SELECT column_name
          FROM information_schema.columns
         WHERE table_schema = 'public'
           AND table_name = 'requirement_questions'
        """
    )
    actual = {row["column_name"] for row in rows}
    metadata = {"question_type", "related_rule_ids", "impact", "suggested_resolution"}
    if (metadata <= actual) != upgraded:
        raise AssertionError(
            f"Unexpected 0017 metadata column state: upgraded={upgraded}, actual={actual}"
        )


async def main() -> None:
    database_name = f"gametest_ai_0017_{uuid.uuid4().hex[:12]}"
    admin_url = BASE_URL.set(drivername="postgresql", database="postgres")
    admin = await asyncpg.connect(admin_url.render_as_string(hide_password=False))
    created = False
    try:
        await admin.execute(f'CREATE DATABASE "{database_name}"')
        created = True
        connection = await _connect(database_name)
        try:
            # A legacy schema at 0016 with one pre-existing question row.
            await connection.execute(
                """
                CREATE TABLE alembic_version (
                    version_num VARCHAR(32) NOT NULL PRIMARY KEY
                )
                """
            )
            await connection.execute(
                "INSERT INTO alembic_version (version_num) VALUES ($1)", REVISION_0016
            )
            await connection.execute(
                """
                CREATE TABLE requirement_questions (
                    id UUID PRIMARY KEY,
                    organization_id UUID NOT NULL,
                    project_id UUID NOT NULL,
                    analysis_id UUID NOT NULL,
                    question_no INTEGER NOT NULL,
                    question_key VARCHAR(100) NOT NULL,
                    question_text TEXT NOT NULL,
                    source_text TEXT,
                    question_fingerprint CHAR(64) NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
            await connection.execute(
                """
                INSERT INTO requirement_questions (
                    id, organization_id, project_id, analysis_id,
                    question_no, question_key, question_text, source_text,
                    question_fingerprint
                ) VALUES (
                    '10000000-0000-4000-8000-000000000001',
                    '20000000-0000-4000-8000-000000000001',
                    '30000000-0000-4000-8000-000000000001',
                    '40000000-0000-4000-8000-000000000001',
                    1, 'legacy-question-1', 'Legacy question text',
                    'Legacy source evidence', repeat('a', 64)
                )
                """
            )
        finally:
            await connection.close()

        _run_alembic(database_name, "upgrade", REVISION_0017)
        _run_alembic(database_name, "upgrade", REVISION_0017)

        connection = await _connect(database_name)
        try:
            revision = await connection.fetchval("SELECT version_num FROM alembic_version")
            assert revision == REVISION_0017, revision
            await _verify_columns(connection, upgraded=True)
            legacy = await connection.fetchrow(
                """
                SELECT question_text, source_text, question_type, related_rule_ids,
                       impact, suggested_resolution
                  FROM requirement_questions
                 WHERE question_key = 'legacy-question-1'
                """
            )
            assert legacy is not None
            assert legacy["question_text"] == "Legacy question text"
            assert legacy["source_text"] == "Legacy source evidence"
            assert legacy["question_type"] is None
            assert legacy["related_rule_ids"] == []
            assert legacy["impact"] is None
            assert legacy["suggested_resolution"] is None
            print("PASS: legacy row preserved; nullable metadata and JSONB [] default verified")

            await _assert_rejected(
                connection,
                "UPDATE requirement_questions SET question_type = 'invalid' "
                "WHERE question_key = 'legacy-question-1'",
                asyncpg.CheckViolationError,
                "invalid question_type",
            )
            await _assert_rejected(
                connection,
                "UPDATE requirement_questions SET impact = 'critical' "
                "WHERE question_key = 'legacy-question-1'",
                asyncpg.CheckViolationError,
                "invalid impact",
            )
            await _assert_rejected(
                connection,
                "UPDATE requirement_questions SET related_rule_ids = '{}'::jsonb "
                "WHERE question_key = 'legacy-question-1'",
                asyncpg.CheckViolationError,
                "non-array related_rule_ids",
            )
            await _assert_rejected(
                connection,
                "UPDATE requirement_questions SET related_rule_ids = NULL "
                "WHERE question_key = 'legacy-question-1'",
                asyncpg.NotNullViolationError,
                "NULL related_rule_ids",
            )

            await connection.execute(
                """
                UPDATE requirement_questions
                   SET question_type = 'ambiguity',
                       related_rule_ids = '["RULE-1", "RULE-2"]'::jsonb,
                       impact = 'high',
                       suggested_resolution = 'Confirm the expected behavior.'
                 WHERE question_key = 'legacy-question-1'
                """
            )
            v2 = await connection.fetchrow(
                """
                SELECT question_type, related_rule_ids, impact, suggested_resolution
                  FROM requirement_questions
                 WHERE question_key = 'legacy-question-1'
                """
            )
            assert v2 is not None
            assert v2["question_type"] == "ambiguity"
            assert v2["related_rule_ids"] == ["RULE-1", "RULE-2"]
            assert v2["impact"] == "high"
            assert v2["suggested_resolution"] == "Confirm the expected behavior."
            print("PASS: valid V2 metadata persisted in PostgreSQL")
        finally:
            await connection.close()

        # Exercise migration 0018 against legacy analysis-wide event revisions.
        connection = await _connect(database_name)
        try:
            analysis_id = "40000000-0000-4000-8000-000000000001"
            question_a_id = "10000000-0000-4000-8000-000000000001"
            question_b_id = "10000000-0000-4000-8000-000000000002"
            await connection.execute(
                """
                INSERT INTO requirement_questions (
                    id, organization_id, project_id, analysis_id,
                    question_no, question_key, question_text, source_text,
                    question_fingerprint
                ) VALUES (
                    $1, '20000000-0000-4000-8000-000000000001',
                    '30000000-0000-4000-8000-000000000001', $2,
                    2, 'legacy-question-2', 'Second legacy question',
                    'Second source evidence', repeat('b', 64)
                )
                """,
                question_b_id,
                analysis_id,
            )
            await connection.execute(
                """
                CREATE TABLE requirement_analyses (
                    id UUID PRIMARY KEY,
                    clarification_revision INTEGER NOT NULL DEFAULT 0,
                    CONSTRAINT ck_requirement_analyses_clarification_revision_nonnegative
                        CHECK (clarification_revision >= 0)
                )
                """
            )
            await connection.execute(
                "INSERT INTO requirement_analyses (id, clarification_revision) VALUES ($1, 4)",
                analysis_id,
            )
            await connection.execute(
                """
                CREATE TABLE question_resolution_events (
                    id UUID PRIMARY KEY,
                    analysis_id UUID NOT NULL,
                    question_id UUID NOT NULL,
                    revision_no INTEGER NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL,
                    CONSTRAINT uq_question_resolution_events_analysis_revision
                        UNIQUE (analysis_id, revision_no)
                )
                """
            )
            await connection.execute(
                """
                CREATE INDEX ix_question_resolution_events_question_revision
                    ON question_resolution_events (question_id, revision_no)
                """
            )
            await connection.execute(
                """
                CREATE FUNCTION reject_requirement_history_mutation() RETURNS trigger
                LANGUAGE plpgsql AS 'BEGIN
                    RAISE EXCEPTION ''requirement history rows are immutable''
                        USING ERRCODE = ''55000'';
                END;'
                """
            )
            await connection.execute(
                """
                CREATE TRIGGER trg_question_resolution_events_immutable
                BEFORE UPDATE OR DELETE ON question_resolution_events
                FOR EACH ROW EXECUTE FUNCTION reject_requirement_history_mutation()
                """
            )
            await connection.execute(
                """
                INSERT INTO question_resolution_events
                    (id, analysis_id, question_id, revision_no, created_at)
                VALUES
                    ('50000000-0000-4000-8000-000000000001', $1, $2, 1, '2026-01-01T00:00:01Z'),
                    ('50000000-0000-4000-8000-000000000002', $1, $3, 2, '2026-01-01T00:00:02Z'),
                    ('50000000-0000-4000-8000-000000000003', $1, $2, 3, '2026-01-01T00:00:03Z'),
                    ('50000000-0000-4000-8000-000000000004', $1, $3, 4, '2026-01-01T00:00:04Z')
                """,
                analysis_id,
                question_a_id,
                question_b_id,
            )
            # Minimal task table fixture for migration 0019. Earlier migration
            # checks intentionally use a reduced legacy schema.
            await connection.execute(
                """
                CREATE TABLE ai_tasks (
                    id UUID PRIMARY KEY,
                    execution_snapshot JSONB NOT NULL
                )
                """
            )
        finally:
            await connection.close()

        _run_alembic(database_name, "upgrade", "head")
        connection = await _connect(database_name)
        try:
            revision = await connection.fetchval("SELECT version_num FROM alembic_version")
            assert revision == REVISION_0021, revision
            contract_column = await connection.fetchrow(
                """
                SELECT is_nullable, column_default, character_maximum_length
                  FROM information_schema.columns
                 WHERE table_schema = 'public'
                   AND table_name = 'requirement_analyses'
                   AND column_name = 'analysis_contract_version'
                """
            )
            assert contract_column is not None
            assert contract_column["is_nullable"] == "YES"
            assert contract_column["column_default"] is None
            assert contract_column["character_maximum_length"] == 80
            legacy_contract = await connection.fetchval(
                "SELECT analysis_contract_version FROM requirement_analyses WHERE id = $1",
                analysis_id,
            )
            assert legacy_contract is None
            print("PASS: 0020 added nullable contract identity without default or legacy backfill")
            ra1_columns = await connection.fetch(
                """
                SELECT column_name, is_nullable, data_type, character_maximum_length
                  FROM information_schema.columns
                 WHERE table_schema = 'public'
                   AND table_name = 'requirement_questions'
                   AND column_name IN ('contract_payload', 'question_key')
                """
            )
            ra1_metadata = {row["column_name"]: row for row in ra1_columns}
            assert ra1_metadata["contract_payload"]["is_nullable"] == "YES"
            assert ra1_metadata["contract_payload"]["data_type"] == "jsonb"
            assert ra1_metadata["question_key"]["data_type"] == "text"
            assert ra1_metadata["question_key"]["character_maximum_length"] is None
            await connection.execute(
                """
                UPDATE requirement_questions
                   SET question_type = 'requirement_clarification',
                       contract_payload = '{"question_id":"Q001","question_text":"Confirm timezone"}'::jsonb
                 WHERE question_key = 'legacy-question-1'
                """
            )
            ra1_question = await connection.fetchrow(
                """
                SELECT question_type, contract_payload
                  FROM requirement_questions
                 WHERE question_key = 'legacy-question-1'
                """
            )
            assert ra1_question is not None
            assert ra1_question["question_type"] == "requirement_clarification"
            assert ra1_question["contract_payload"] == {
                "question_id": "Q001",
                "question_text": "Confirm timezone",
            }
            await connection.execute(
                """
                UPDATE requirement_questions
                   SET question_type = 'ambiguity', contract_payload = NULL
                 WHERE question_key = 'legacy-question-1'
                """
            )
            print("PASS: 0021 persists full RA 1.0 Question JSONB and allows formal question types")
            question_revisions = await connection.fetch(
                """
                SELECT question_id, array_agg(revision_no ORDER BY revision_no) AS revisions
                  FROM question_resolution_events
                 GROUP BY question_id
                 ORDER BY question_id
                """
            )
            actual_revisions = {
                str(row["question_id"]): row["revisions"] for row in question_revisions
            }
            assert actual_revisions == {
                question_a_id: [1, 2],
                question_b_id: [1, 2],
            }, actual_revisions
            aggregate_epoch = await connection.fetchval(
                "SELECT clarification_revision FROM requirement_analyses WHERE id = $1",
                analysis_id,
            )
            assert aggregate_epoch == 4, aggregate_epoch
            print(
                "PASS: 0018 backfilled independent per-question revisions "
                "and preserved the analysis aggregate epoch"
            )
            await _assert_rejected(
                connection,
                "UPDATE question_resolution_events SET revision_no = 9 "
                "WHERE id = '50000000-0000-4000-8000-000000000001'",
                asyncpg.PostgresError,
                "mutation of migrated append-only clarification history",
            )
            await connection.execute(
                """
                INSERT INTO ai_tasks (id, execution_snapshot)
                VALUES ('60000000-0000-4000-8000-000000000001', '{"frozen": true}'::jsonb)
                """
            )
            await _assert_rejected(
                connection,
                "UPDATE ai_tasks SET execution_snapshot = '{\"tampered\": true}'::jsonb "
                "WHERE id = '60000000-0000-4000-8000-000000000001'",
                asyncpg.PostgresError,
                "mutation of AITask execution_snapshot",
            )
            trigger_exists = await connection.fetchval(
                """
                SELECT EXISTS (
                    SELECT 1 FROM pg_trigger
                    WHERE tgname = 'trg_ai_tasks_execution_snapshot_immutable'
                      AND NOT tgisinternal
                )
                """
            )
            assert trigger_exists is True
        finally:
            await connection.close()

        _run_alembic(database_name, "downgrade", REVISION_0017)
        connection = await _connect(database_name)
        try:
            revision = await connection.fetchval("SELECT version_num FROM alembic_version")
            assert revision == REVISION_0017, revision
            contract_column_exists = await connection.fetchval(
                """
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'requirement_analyses'
                      AND column_name = 'analysis_contract_version'
                )
                """
            )
            assert contract_column_exists is False
            trigger_exists = await connection.fetchval(
                "SELECT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_ai_tasks_execution_snapshot_immutable' AND NOT tgisinternal)"
            )
            assert trigger_exists is False
            global_revisions = await connection.fetch(
                """
                SELECT revision_no
                  FROM question_resolution_events
                 ORDER BY created_at, revision_no, id
                """
            )
            assert [row["revision_no"] for row in global_revisions] == [1, 2, 3, 4]
            print("PASS: 0018 downgrade restored the analysis-wide event sequence")
        finally:
            await connection.close()

        _run_alembic(database_name, "downgrade", REVISION_0016)
        connection = await _connect(database_name)
        try:
            revision = await connection.fetchval("SELECT version_num FROM alembic_version")
            assert revision == REVISION_0016, revision
            await _verify_columns(connection, upgraded=False)
            legacy = await connection.fetchrow(
                """
                SELECT question_key, question_text, source_text
                  FROM requirement_questions
                 WHERE question_key = 'legacy-question-1'
                """
            )
            assert legacy is not None
            assert legacy["question_text"] == "Legacy question text"
            assert legacy["source_text"] == "Legacy source evidence"
            print("PASS: downgrade removed V2 columns; legacy Question fields survived")
        finally:
            await connection.close()

        _run_alembic(database_name, "upgrade", REVISION_0017)
        connection = await _connect(database_name)
        try:
            revision = await connection.fetchval("SELECT version_num FROM alembic_version")
            assert revision == REVISION_0017, revision
            legacy = await connection.fetchrow(
                """
                SELECT question_type, related_rule_ids, impact, suggested_resolution
                  FROM requirement_questions
                 WHERE question_key = 'legacy-question-1'
                """
            )
            assert legacy is not None
            assert legacy["question_type"] is None
            assert legacy["related_rule_ids"] == []
            assert legacy["impact"] is None
            assert legacy["suggested_resolution"] is None
            print("PASS: re-upgrade reapplied defaults; downgraded V2 metadata is not recoverable")


        finally:
            await connection.close()

    finally:
        if created:
            await admin.execute(
                """
                SELECT pg_terminate_backend(pid)
                  FROM pg_stat_activity
                 WHERE datname = $1 AND pid <> pg_backend_pid()
                """,
                database_name,
            )
            await admin.execute(f'DROP DATABASE IF EXISTS "{database_name}"')
        await admin.close()


if __name__ == "__main__":
    asyncio.run(main())
