"""Run migration 0017 against an isolated, real PostgreSQL database.

This deliberately starts at revision 0016 with a representative legacy
requirement_questions table and a pre-existing row. It exercises only the
0017 delta, avoiding unrelated application seed data while still executing
the actual Alembic revision and PostgreSQL DDL.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import uuid
from pathlib import Path

import asyncpg
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
BASE_DATABASE_URL = os.environ["DATABASE_URL"]
BASE_URL = make_url(BASE_DATABASE_URL)
REVISION_0016 = "0016_auth_refresh_sessions"
REVISION_0017 = "0017_requirement_question_v2"


def _database_url(database_name: str) -> str:
    return BASE_URL.set(database=database_name).render_as_string(hide_password=False)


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


async def _verify_columns(connection: asyncpg.Connection, expected: set[str]) -> None:
    rows = await connection.fetch(
        """
        SELECT column_name
          FROM information_schema.columns
         WHERE table_schema = 'public'
           AND table_name = 'requirement_questions'
        """
    )
    actual = {row["column_name"] for row in rows}
    metadata = {
        "question_type",
        "related_rule_ids",
        "impact",
        "suggested_resolution",
    }
    if (metadata <= actual) != (expected == metadata):
        raise AssertionError(
            f"Unexpected 0017 metadata column state: expected {expected}, actual {actual}"
        )


async def main() -> None:
    database_name = f"gametest_ai_0017_{uuid.uuid4().hex[:12]}"
    admin_url = BASE_URL.set(drivername="postgresql", database="postgres")
    admin = await asyncpg.connect(admin_url.render_as_string(hide_password=False))
    created = False
    try:
        await admin.execute(f'CREATE DATABASE "{database_name}"')
        created = True
        connection = await asyncpg.connect(_database_url(database_name))
        try:
            # Minimal pre-0017 shape: the old columns and one historical row
            # are real PostgreSQL objects/data, not a mocked migration context.
            await connection.execute(
                """
                CREATE TABLE alembic_version (
                    version_num VARCHAR(32) NOT NULL PRIMARY KEY
                )
                """
            )
            await connection.execute(
                "INSERT INTO alembic_version (version_num) VALUES ($1)",
                REVISION_0016,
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
                );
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

        _run_alembic(database_name, "upgrade", "head")
        _run_alembic(database_name, "upgrade", "head")

        connection = await asyncpg.connect(_database_url(database_name))
        try:
            revision = await connection.fetchval("SELECT version_num FROM alembic_version")
            assert revision == REVISION_0017, revision
            await _verify_columns(
                connection,
                {"question_type", "related_rule_ids", "impact", "suggested_resolution"},
            )

            legacy = await connection.fetchrow(
                """
                SELECT question_key, question_text, source_text,
                       question_type, related_rule_ids, impact, suggested_resolution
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
            print("PASS: 0016 legacy row preserved; nullable metadata and JSONB [] default verified")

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

        _run_alembic(database_name, "downgrade", REVISION_0016)
        connection = await asyncpg.connect(_database_url(database_name))
        try:
            revision = await connection.fetchval("SELECT version_num FROM alembic_version")
            assert revision == REVISION_0016, revision
            await _verify_columns(connection, set())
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
            print("PASS: downgrade removed only V2 columns; legacy Question fields survived")
        finally:
            await connection.close()

        _run_alembic(database_name, "upgrade", "head")
        connection = await asyncpg.connect(_database_url(database_name))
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
            print(
                "PASS: re-upgrade is repeatable; removed V2 metadata is not recoverable "
                "and defaults are reapplied"
            )
        finally:
            await connection.close()

        print(
            "G2 migration 0017 PostgreSQL acceptance PASSED "
            "(upgrade, historical row compatibility, constraints, downgrade, re-upgrade)."
        )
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
