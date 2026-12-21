"""Persist source module order and continuous batch-level TestCase numbers.

Revision ID: 0021_batch_case_numbering
Revises: 0020_test_case_module_inheritance
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021_batch_case_numbering"
down_revision: str | None = "0020_test_case_module_inheritance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _preflight(connection: sa.Connection) -> None:
    missing_order = connection.execute(sa.text("""
        SELECT m.id::text
          FROM requirement_analysis_modules m
          JOIN requirement_analyses a ON a.id=m.analysis_id
         WHERE jsonb_typeof(a.analysis_result -> 'modules') = 'array'
           AND m.module_order IS NULL
         ORDER BY m.analysis_id, m.id
         LIMIT 1
    """)).scalar_one_or_none()
    if missing_order:
        raise RuntimeError(
            f"G8-10 cannot recover source module order for module: {missing_order}"
        )

    missing_case_order = connection.execute(sa.text("""
        SELECT c.id::text
          FROM test_cases c
          JOIN test_point_snapshots s
            ON s.id=c.test_point_snapshot_id
           AND s.test_case_generation_batch_id=c.test_case_generation_batch_id
           AND s.organization_id=c.organization_id
           AND s.project_id=c.project_id
          JOIN requirement_analysis_modules m
            ON m.id=s.module_id
           AND m.analysis_id=s.analysis_id
           AND m.organization_id=s.organization_id
           AND m.project_id=s.project_id
         WHERE m.module_order IS NULL
         ORDER BY c.id
         LIMIT 1
    """)).scalar_one_or_none()
    if missing_case_order:
        raise RuntimeError(
            f"G8-10 cannot number a Case whose source module has no order: {missing_case_order}"
        )

    malformed_key = connection.execute(sa.text("""
        SELECT id::text
          FROM test_cases
         WHERE case_key !~ '^TC-[0-9]+$'
         ORDER BY id
         LIMIT 1
    """)).scalar_one_or_none()
    if malformed_key:
        raise RuntimeError(
            f"G8-10 cannot preserve candidate order for malformed Case key: {malformed_key}"
        )


def upgrade() -> None:
    op.execute("ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(64)")
    op.execute("""
        LOCK TABLE requirement_analyses, requirement_analysis_modules,
          test_case_generation_batches, test_point_snapshots,
          test_case_generation_items, test_cases IN ACCESS EXCLUSIVE MODE
    """)
    op.add_column(
        "requirement_analysis_modules",
        sa.Column("module_order", sa.Integer(), nullable=True),
    )
    op.add_column("test_cases", sa.Column("case_no", sa.Integer(), nullable=True))

    # Module rows are immutable. Replace the guard with a one-time assignment
    # rule so the early OTHER placeholder can receive its payload array position.
    op.execute(
        "DROP TRIGGER trg_requirement_analysis_modules_immutable "
        "ON requirement_analysis_modules"
    )
    op.execute("""
        UPDATE requirement_analysis_modules m
           SET module_order = (entry.ordinality - 1)::integer
          FROM requirement_analyses a,
               LATERAL jsonb_array_elements(
                   CASE
                     WHEN jsonb_typeof(a.analysis_result -> 'modules')='array'
                     THEN a.analysis_result -> 'modules'
                     ELSE '[]'::jsonb
                   END
               ) WITH ORDINALITY AS entry(value, ordinality)
         WHERE a.id=m.analysis_id
           AND jsonb_typeof(a.analysis_result -> 'modules')='array'
           AND entry.value ->> 'module_id'=m.id::text
    """)
    # Pre-G6 module records have no ordered module array. Preserve their known
    # single-module semantics and place the synthetic OTHER module last.
    op.execute("""
        UPDATE requirement_analysis_modules m
           SET module_order = CASE
               WHEN m.module_key='LEGACY_MAIN' THEN 0
               WHEN EXISTS (
                   SELECT 1 FROM requirement_analysis_modules legacy
                    WHERE legacy.analysis_id=m.analysis_id
                      AND legacy.module_key='LEGACY_MAIN'
               ) THEN 1
               ELSE 0
           END
          FROM requirement_analyses a
         WHERE a.id=m.analysis_id
           AND jsonb_typeof(a.analysis_result -> 'modules') IS DISTINCT FROM 'array'
           AND m.module_order IS NULL
    """)
    _preflight(op.get_bind())

    op.create_check_constraint(
        "ck_requirement_analysis_modules_module_order_nonnegative",
        "requirement_analysis_modules",
        "module_order IS NULL OR module_order >= 0",
    )
    op.create_index(
        "uq_requirement_analysis_modules_analysis_order",
        "requirement_analysis_modules",
        ["analysis_id", "module_order"],
        unique=True,
        postgresql_where=sa.text("module_order IS NOT NULL"),
    )
    op.execute("""
        CREATE OR REPLACE FUNCTION protect_requirement_analysis_module_order()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='DELETE' THEN
            RAISE EXCEPTION 'requirement analysis modules are immutable'
              USING ERRCODE='55000';
          END IF;
          IF ROW(NEW.id,NEW.organization_id,NEW.project_id,NEW.analysis_id,
                 NEW.module_key,NEW.module_name,NEW.is_other,NEW.created_at)
             IS DISTINCT FROM
             ROW(OLD.id,OLD.organization_id,OLD.project_id,OLD.analysis_id,
                 OLD.module_key,OLD.module_name,OLD.is_other,OLD.created_at)
          THEN
            RAISE EXCEPTION 'requirement analysis module identity is immutable'
              USING ERRCODE='55000';
          END IF;
          IF OLD.module_order IS NOT NULL
             AND NEW.module_order IS DISTINCT FROM OLD.module_order
          THEN
            RAISE EXCEPTION 'requirement analysis module order is immutable'
              USING ERRCODE='55000';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER trg_requirement_analysis_modules_immutable
        BEFORE UPDATE OR DELETE ON requirement_analysis_modules
        FOR EACH ROW EXECUTE FUNCTION protect_requirement_analysis_module_order()
    """)

    # Existing Case identity guard protects case_key; temporarily remove it
    # while assigning the stable batch sequence, then restore it with case_no.
    op.execute("DROP TRIGGER IF EXISTS trg_test_cases_identity_immutable ON test_cases")
    op.execute("""
        CREATE TEMP TABLE _g8_case_numbering ON COMMIT DROP AS
        WITH numbered AS (
            SELECT c.id,
                   c.generation_item_id,
                   c.case_key AS old_case_key,
                   row_number() OVER (
                       PARTITION BY c.test_case_generation_batch_id
                       ORDER BY m.module_order,
                                s.point_key,
                                substring(c.case_key FROM 4)::bigint,
                                c.created_at,
                                c.id
                   )::integer AS assigned_no
              FROM test_cases c
              JOIN test_point_snapshots s
                ON s.id=c.test_point_snapshot_id
               AND s.test_case_generation_batch_id=c.test_case_generation_batch_id
               AND s.organization_id=c.organization_id
               AND s.project_id=c.project_id
              JOIN requirement_analysis_modules m
                ON m.id=s.module_id
               AND m.analysis_id=s.analysis_id
               AND m.organization_id=s.organization_id
               AND m.project_id=s.project_id
        )
        SELECT id, generation_item_id, old_case_key, assigned_no,
               'TC-' || CASE
                   WHEN assigned_no < 10000
                   THEN lpad(assigned_no::text, 4, '0')
                   ELSE assigned_no::text
               END AS new_case_key
          FROM numbered
    """)
    # The legacy unique key is scoped to a Generation Item. Batch-level
    # renumbering can temporarily reuse another Case's old key, so remove the
    # obsolete constraint before the UPDATE; the batch constraints are added
    # after every Case has received its final number.
    op.drop_constraint("uq_test_cases_item_case_key", "test_cases", type_="unique")
    op.execute("""
        UPDATE test_cases c
           SET case_no=n.assigned_no,
               case_key=n.new_case_key
          FROM _g8_case_numbering n
         WHERE n.id=c.id
    """)
    # Keep persisted Item validation summaries in sync with the renumbered
    # Case rows. Both the convenience array and nested validator report carry
    # candidate keys and are part of the durable generation result.
    op.execute("""
        UPDATE test_case_generation_items i
           SET validation_summary = jsonb_set(
               jsonb_set(
                   COALESCE(i.validation_summary, '{}'::jsonb),
                   '{validated_cases}',
                   CASE
                     WHEN jsonb_typeof(i.validation_summary -> 'validated_cases')='array'
                     THEN (
                       SELECT COALESCE(jsonb_agg(
                         CASE WHEN n.new_case_key IS NULL THEN candidate.value
                              ELSE jsonb_set(
                                candidate.value,
                                '{case_key}',
                                to_jsonb(n.new_case_key),
                                true
                              )
                         END ORDER BY candidate.ordinality
                       ), '[]'::jsonb)
                       FROM jsonb_array_elements(i.validation_summary -> 'validated_cases')
                         WITH ORDINALITY AS candidate(value, ordinality)
                       LEFT JOIN _g8_case_numbering n
                         ON n.generation_item_id=i.id
                        AND n.old_case_key=candidate.value ->> 'case_key'
                     )
                     ELSE COALESCE(i.validation_summary -> 'validated_cases', 'null'::jsonb)
                   END,
                   true
               ),
               '{validation,validated_cases}',
               CASE
                 WHEN jsonb_typeof(
                   i.validation_summary #> '{validation,validated_cases}'
                 )='array'
                 THEN (
                   SELECT COALESCE(jsonb_agg(
                     CASE WHEN n.new_case_key IS NULL THEN candidate.value
                          ELSE jsonb_set(
                            candidate.value,
                            '{case_key}',
                            to_jsonb(n.new_case_key),
                            true
                          )
                     END ORDER BY candidate.ordinality
                   ), '[]'::jsonb)
                   FROM jsonb_array_elements(
                     i.validation_summary #> '{validation,validated_cases}'
                   ) WITH ORDINALITY AS candidate(value, ordinality)
                   LEFT JOIN _g8_case_numbering n
                     ON n.generation_item_id=i.id
                    AND n.old_case_key=candidate.value ->> 'case_key'
                 )
                 ELSE COALESCE(
                   i.validation_summary #> '{validation,validated_cases}',
                   'null'::jsonb
                 )
               END,
               true
           )
         WHERE EXISTS (
             SELECT 1 FROM _g8_case_numbering n
              WHERE n.generation_item_id=i.id
         )
    """)
    op.execute("""
        WITH batch_counts AS (
            SELECT b.id, count(c.id)::integer AS generated_count
              FROM test_case_generation_batches b
              LEFT JOIN test_cases c ON c.test_case_generation_batch_id=b.id
             GROUP BY b.id
        )
        UPDATE test_case_generation_batches b
           SET result_summary = jsonb_set(
               jsonb_set(
                   COALESCE(b.result_summary, '{}'::jsonb),
                   '{generated_count}',
                   to_jsonb(batch_counts.generated_count),
                   true
               ),
               '{case_numbering}',
               jsonb_build_object(
                   'start', CASE
                     WHEN batch_counts.generated_count > 0 THEN 'TC-0001'
                     ELSE NULL
                   END,
                   'end', CASE
                     WHEN batch_counts.generated_count > 0 THEN
                       'TC-' || CASE
                         WHEN batch_counts.generated_count < 10000
                         THEN lpad(batch_counts.generated_count::text, 4, '0')
                         ELSE batch_counts.generated_count::text
                       END
                     ELSE NULL
                   END
               ),
               true
           )
          FROM batch_counts
         WHERE batch_counts.id=b.id
    """)
    unnumbered = op.get_bind().execute(
        sa.text("SELECT count(*) FROM test_cases WHERE case_no IS NULL")
    ).scalar_one()
    if unnumbered:
        raise RuntimeError(f"G8-10 left {unnumbered} TestCase rows without a batch number")

    # Flush deferred FK/unique trigger events before the subsequent ALTER TABLE
    # operations. The historical Case and Version scope must be valid first.
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    op.create_unique_constraint(
        "uq_test_cases_batch_case_no",
        "test_cases",
        ["test_case_generation_batch_id", "case_no"],
    )
    op.create_unique_constraint(
        "uq_test_cases_batch_case_key",
        "test_cases",
        ["test_case_generation_batch_id", "case_key"],
    )
    op.create_check_constraint(
        "ck_test_cases_case_no_positive", "test_cases", "case_no >= 1"
    )
    op.alter_column("test_cases", "case_no", nullable=False)
    op.create_index(
        "ix_test_cases_batch_case_no",
        "test_cases",
        ["test_case_generation_batch_id", "case_no"],
    )
    op.execute("""
        CREATE OR REPLACE FUNCTION protect_test_case_identity() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='DELETE' THEN
            RAISE EXCEPTION 'test cases must be soft deleted' USING ERRCODE='55000';
          END IF;
          IF ROW(NEW.id,NEW.organization_id,NEW.project_id,NEW.test_case_generation_batch_id,
                 NEW.generation_item_id,NEW.test_point_snapshot_id,NEW.module_id,
                 NEW.case_no,NEW.case_key,NEW.created_at)
             IS DISTINCT FROM
             ROW(OLD.id,OLD.organization_id,OLD.project_id,OLD.test_case_generation_batch_id,
                 OLD.generation_item_id,OLD.test_point_snapshot_id,OLD.module_id,
                 OLD.case_no,OLD.case_key,OLD.created_at)
          THEN
            RAISE EXCEPTION 'test case source identity is immutable' USING ERRCODE='55000';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER trg_test_cases_identity_immutable
        BEFORE UPDATE OR DELETE ON test_cases
        FOR EACH ROW EXECUTE FUNCTION protect_test_case_identity()
    """)


def downgrade() -> None:
    count = op.get_bind().execute(sa.text("SELECT count(*) FROM test_cases")).scalar_one()
    if count:
        raise RuntimeError(
            "G8-10 numbering downgrade is allowed only when the TestCase table is empty"
        )
    op.execute("DROP TRIGGER IF EXISTS trg_test_cases_identity_immutable ON test_cases")
    op.execute("""
        CREATE OR REPLACE FUNCTION protect_test_case_identity() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='DELETE' THEN
            RAISE EXCEPTION 'test cases must be soft deleted' USING ERRCODE='55000';
          END IF;
          IF ROW(NEW.id,NEW.organization_id,NEW.project_id,NEW.test_case_generation_batch_id,
                 NEW.generation_item_id,NEW.test_point_snapshot_id,NEW.module_id,
                 NEW.case_key,NEW.created_at)
             IS DISTINCT FROM
             ROW(OLD.id,OLD.organization_id,OLD.project_id,OLD.test_case_generation_batch_id,
                 OLD.generation_item_id,OLD.test_point_snapshot_id,OLD.module_id,
                 OLD.case_key,OLD.created_at)
          THEN
            RAISE EXCEPTION 'test case source identity is immutable' USING ERRCODE='55000';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER trg_test_cases_identity_immutable
        BEFORE UPDATE OR DELETE ON test_cases
        FOR EACH ROW EXECUTE FUNCTION protect_test_case_identity()
    """)
    op.drop_index("ix_test_cases_batch_case_no", table_name="test_cases")
    op.drop_constraint("ck_test_cases_case_no_positive", "test_cases", type_="check")
    op.drop_constraint("uq_test_cases_batch_case_key", "test_cases", type_="unique")
    op.drop_constraint("uq_test_cases_batch_case_no", "test_cases", type_="unique")
    op.create_unique_constraint(
        "uq_test_cases_item_case_key",
        "test_cases",
        ["generation_item_id", "case_key"],
    )
    op.drop_column("test_cases", "case_no")

    op.execute(
        "DROP TRIGGER IF EXISTS trg_requirement_analysis_modules_immutable "
        "ON requirement_analysis_modules"
    )
    op.execute("DROP FUNCTION IF EXISTS protect_requirement_analysis_module_order()")
    op.drop_index(
        "uq_requirement_analysis_modules_analysis_order",
        table_name="requirement_analysis_modules",
    )
    op.drop_constraint(
        "ck_requirement_analysis_modules_module_order_nonnegative",
        "requirement_analysis_modules",
        type_="check",
    )
    op.drop_column("requirement_analysis_modules", "module_order")
    op.execute("""
        CREATE TRIGGER trg_requirement_analysis_modules_immutable
        BEFORE UPDATE OR DELETE ON requirement_analysis_modules
        FOR EACH ROW EXECUTE FUNCTION reject_requirement_history_mutation()
    """)
