"""Bind TestPoints to the module of their source business rule.

Revision ID: 0019_test_point_modules
Revises: 0018_requirement_modules
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0019_test_point_modules"
down_revision: str | None = "0018_requirement_modules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "LOCK TABLE requirement_analyses, requirement_analysis_modules, "
        "test_point_generation_batches, test_points IN ACCESS EXCLUSIVE MODE"
    )
    # Fail closed on a broken batch-to-analysis/document source chain before
    # deriving any TestPoint module ownership.
    op.execute(
        """
        DO $g6$
        DECLARE
            invalid_batch_id uuid;
        BEGIN
            SELECT batch.id
              INTO invalid_batch_id
              FROM test_point_generation_batches AS batch
              LEFT JOIN requirement_analyses AS analysis
                ON analysis.id = batch.analysis_id
               AND analysis.document_version_id = batch.document_version_id
               AND analysis.requirement_document_id = batch.document_id
               AND analysis.organization_id = batch.organization_id
               AND analysis.project_id = batch.project_id
             WHERE analysis.id IS NULL
             ORDER BY batch.id
             LIMIT 1;
            IF invalid_batch_id IS NOT NULL THEN
                RAISE EXCEPTION
                    'DB-14 preflight failed: G6-A batch % does not match its source analysis',
                    invalid_batch_id;
            END IF;
        END
        $g6$;
        """
    )
    op.create_unique_constraint(
        "uq_test_point_generation_batches_analysis_scope",
        "test_point_generation_batches",
        ["id", "analysis_id", "organization_id", "project_id"],
    )
    op.add_column("test_points", sa.Column("analysis_id", sa.Uuid(), nullable=True))
    op.add_column("test_points", sa.Column("module_id", sa.Uuid(), nullable=True))

    # Resolve each historical point from its immutable batch context. Ambiguous
    # or missing source data aborts the migration rather than guessing a module.
    op.execute(
        """
        DO $$
        DECLARE
            point_row record;
            batch_analysis_id uuid;
            batch_context jsonb;
            business_rules jsonb;
            source_rule jsonb;
            requirement_id text;
            source_rule_count integer;
            source_module_id text;
            source_module_key text;
            non_other_count integer;
            module_count integer;
            resolved_module_id uuid;
        BEGIN
            FOR point_row IN
                SELECT point.id, point.organization_id, point.project_id,
                       point.generation_batch_id, point.current_content
                  FROM test_points AS point
                 ORDER BY point.id
            LOOP
                SELECT batch.analysis_id, batch.context_snapshot
                  INTO batch_analysis_id, batch_context
                  FROM test_point_generation_batches AS batch
                 WHERE batch.id = point_row.generation_batch_id
                   AND batch.organization_id = point_row.organization_id
                   AND batch.project_id = point_row.project_id;
                IF NOT FOUND THEN
                    RAISE EXCEPTION
                        'G6-A module backfill: source batch missing for TestPoint %',
                        point_row.id;
                END IF;

                requirement_id := NULLIF(
                    btrim(point_row.current_content ->> 'requirement_id'), ''
                );
                IF requirement_id IS NULL THEN
                    RAISE EXCEPTION
                        'G6-A module backfill: TestPoint % has no source requirement_id',
                        point_row.id;
                END IF;

                IF jsonb_typeof(batch_context -> 'business_rules') = 'array' THEN
                    business_rules := batch_context -> 'business_rules';
                ELSE
                    business_rules := batch_context #> '{analysis_result,business_rules}';
                END IF;
                IF jsonb_typeof(business_rules) IS DISTINCT FROM 'array' THEN
                    RAISE EXCEPTION
                        'G6-A module backfill: no business_rules array for TestPoint %',
                        point_row.id;
                END IF;

                source_rule_count := 0;
                source_module_id := NULL;
                source_module_key := NULL;
                FOR source_rule IN
                    SELECT rule_item.value
                      FROM jsonb_array_elements(business_rules) AS rule_item(value)
                     WHERE rule_item.value ->> 'rule_id' = requirement_id
                LOOP
                    source_rule_count := source_rule_count + 1;
                    source_module_id := NULLIF(btrim(source_rule ->> 'module_id'), '');
                    source_module_key := NULLIF(btrim(source_rule ->> 'module_key'), '');
                END LOOP;
                IF source_rule_count <> 1 THEN
                    RAISE EXCEPTION
                        'G6-A module backfill: TestPoint % resolves to % source rules for requirement_id %',
                        point_row.id,
                        source_rule_count,
                        requirement_id;
                END IF;

                resolved_module_id := NULL;
                IF source_module_id IS NOT NULL THEN
                    SELECT module.id INTO resolved_module_id
                      FROM requirement_analysis_modules AS module
                     WHERE module.id::text = source_module_id
                       AND module.analysis_id = batch_analysis_id
                       AND module.organization_id = point_row.organization_id
                       AND module.project_id = point_row.project_id
                       AND (
                           source_module_key IS NULL
                           OR module.module_key = source_module_key
                       );
                ELSIF source_module_key IS NOT NULL THEN
                    SELECT module.id INTO resolved_module_id
                      FROM requirement_analysis_modules AS module
                     WHERE module.analysis_id = batch_analysis_id
                       AND module.organization_id = point_row.organization_id
                       AND module.project_id = point_row.project_id
                       AND module.module_key = source_module_key;
                ELSE
                    SELECT count(*) FILTER (WHERE NOT module.is_other), count(*)
                      INTO non_other_count, module_count
                      FROM requirement_analysis_modules AS module
                     WHERE module.analysis_id = batch_analysis_id
                       AND module.organization_id = point_row.organization_id
                       AND module.project_id = point_row.project_id;
                    IF non_other_count = 1 THEN
                        SELECT module.id INTO resolved_module_id
                          FROM requirement_analysis_modules AS module
                         WHERE module.analysis_id = batch_analysis_id
                           AND module.organization_id = point_row.organization_id
                           AND module.project_id = point_row.project_id
                           AND module.module_key = 'LEGACY_MAIN'
                           AND NOT module.is_other;
                    ELSIF non_other_count = 0 AND module_count = 1 THEN
                        SELECT module.id INTO resolved_module_id
                          FROM requirement_analysis_modules AS module
                         WHERE module.analysis_id = batch_analysis_id
                           AND module.organization_id = point_row.organization_id
                           AND module.project_id = point_row.project_id
                           AND module.is_other;
                    END IF;
                END IF;

                IF resolved_module_id IS NULL THEN
                    RAISE EXCEPTION
                        'G6-A module backfill: TestPoint % has no unambiguous module for requirement_id %',
                        point_row.id,
                        requirement_id;
                END IF;
                UPDATE test_points
                   SET analysis_id = batch_analysis_id, module_id = resolved_module_id
                 WHERE id = point_row.id;
            END LOOP;
        END
        $$;
        """
    )

    op.alter_column("test_points", "analysis_id", nullable=False)
    op.alter_column("test_points", "module_id", nullable=False)
    op.create_foreign_key(
        "fk_test_points_generation_batch_analysis_scope",
        "test_points", "test_point_generation_batches",
        ["generation_batch_id", "analysis_id", "organization_id", "project_id"],
        ["id", "analysis_id", "organization_id", "project_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_test_points_module_scope",
        "test_points", "requirement_analysis_modules",
        ["module_id", "analysis_id", "organization_id", "project_id"],
        ["id", "analysis_id", "organization_id", "project_id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_test_points_analysis_module", "test_points", ["analysis_id", "module_id"]
    )

    # Transitional DB-side inheritance keeps the existing ResultWriter working
    # until G6-B moves this derivation explicitly into the application writer.
    op.execute(
        """
        CREATE FUNCTION assign_and_protect_test_point_module() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            batch_analysis_id uuid;
            batch_context jsonb;
            business_rules jsonb;
            source_rule jsonb;
            requirement_id text;
            source_rule_count integer := 0;
            source_module_id text;
            source_module_key text;
            non_other_count integer;
            module_count integer;
            resolved_module_id uuid;
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                IF NEW.analysis_id IS DISTINCT FROM OLD.analysis_id
                   OR NEW.module_id IS DISTINCT FROM OLD.module_id THEN
                    RAISE EXCEPTION 'test point module assignment is immutable'
                        USING ERRCODE = '55000';
                END IF;
                RETURN NEW;
            END IF;

            SELECT batch.analysis_id, batch.context_snapshot
              INTO batch_analysis_id, batch_context
              FROM test_point_generation_batches AS batch
             WHERE batch.id = NEW.generation_batch_id
               AND batch.organization_id = NEW.organization_id
               AND batch.project_id = NEW.project_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'test point source generation batch was not found';
            END IF;
            IF NEW.analysis_id IS NOT NULL AND NEW.analysis_id <> batch_analysis_id THEN
                RAISE EXCEPTION
                    'test point analysis_id does not match its generation batch';
            END IF;

            requirement_id := NULLIF(btrim(NEW.current_content ->> 'requirement_id'), '');
            IF requirement_id IS NULL THEN
                RAISE EXCEPTION 'test point source requirement_id is required';
            END IF;
            IF jsonb_typeof(batch_context -> 'business_rules') = 'array' THEN
                business_rules := batch_context -> 'business_rules';
            ELSE
                business_rules := batch_context #> '{analysis_result,business_rules}';
            END IF;
            IF jsonb_typeof(business_rules) IS DISTINCT FROM 'array' THEN
                RAISE EXCEPTION 'test point batch context has no business_rules array';
            END IF;

            FOR source_rule IN
                SELECT rule_item.value
                  FROM jsonb_array_elements(business_rules) AS rule_item(value)
                 WHERE rule_item.value ->> 'rule_id' = requirement_id
            LOOP
                source_rule_count := source_rule_count + 1;
                source_module_id := NULLIF(btrim(source_rule ->> 'module_id'), '');
                source_module_key := NULLIF(btrim(source_rule ->> 'module_key'), '');
            END LOOP;
            IF source_rule_count <> 1 THEN
                RAISE EXCEPTION
                    'test point requirement_id % resolves to % source rules',
                    requirement_id, source_rule_count;
            END IF;

            resolved_module_id := NULL;
            IF source_module_id IS NOT NULL THEN
                SELECT module.id INTO resolved_module_id
                  FROM requirement_analysis_modules AS module
                 WHERE module.id::text = source_module_id
                   AND module.analysis_id = batch_analysis_id
                   AND module.organization_id = NEW.organization_id
                   AND module.project_id = NEW.project_id
                   AND (
                       source_module_key IS NULL
                       OR module.module_key = source_module_key
                   );
            ELSIF source_module_key IS NOT NULL THEN
                SELECT module.id INTO resolved_module_id
                  FROM requirement_analysis_modules AS module
                 WHERE module.analysis_id = batch_analysis_id
                   AND module.organization_id = NEW.organization_id
                   AND module.project_id = NEW.project_id
                   AND module.module_key = source_module_key;
            ELSE
                SELECT count(*) FILTER (WHERE NOT module.is_other), count(*)
                  INTO non_other_count, module_count
                  FROM requirement_analysis_modules AS module
                 WHERE module.analysis_id = batch_analysis_id
                   AND module.organization_id = NEW.organization_id
                   AND module.project_id = NEW.project_id;
                IF non_other_count = 1 THEN
                    SELECT module.id INTO resolved_module_id
                      FROM requirement_analysis_modules AS module
                     WHERE module.analysis_id = batch_analysis_id
                       AND module.organization_id = NEW.organization_id
                       AND module.project_id = NEW.project_id
                       AND module.module_key = 'LEGACY_MAIN'
                       AND NOT module.is_other;
                ELSIF non_other_count = 0 AND module_count = 1 THEN
                    SELECT module.id INTO resolved_module_id
                      FROM requirement_analysis_modules AS module
                     WHERE module.analysis_id = batch_analysis_id
                       AND module.organization_id = NEW.organization_id
                       AND module.project_id = NEW.project_id
                       AND module.is_other;
                END IF;
            END IF;

            IF resolved_module_id IS NULL THEN
                RAISE EXCEPTION
                    'test point has no unambiguous module for requirement_id %',
                    requirement_id;
            END IF;
            IF NEW.module_id IS NOT NULL AND NEW.module_id <> resolved_module_id THEN
                RAISE EXCEPTION
                    'test point module_id does not match its source business rule';
            END IF;

            NEW.analysis_id := batch_analysis_id;
            NEW.module_id := resolved_module_id;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_test_points_module_assignment
        BEFORE INSERT OR UPDATE OF analysis_id, module_id ON test_points
        FOR EACH ROW EXECUTE FUNCTION assign_and_protect_test_point_module()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_test_points_module_assignment ON test_points")
    op.execute("DROP FUNCTION IF EXISTS assign_and_protect_test_point_module()")
    op.drop_index("ix_test_points_analysis_module", table_name="test_points")
    op.drop_constraint("fk_test_points_module_scope", "test_points", type_="foreignkey")
    op.drop_constraint(
        "fk_test_points_generation_batch_analysis_scope",
        "test_points",
        type_="foreignkey"
    )
    op.drop_column("test_points", "module_id")
    op.drop_column("test_points", "analysis_id")
    op.drop_constraint(
        "uq_test_point_generation_batches_analysis_scope",
        "test_point_generation_batches",
        type_="unique",
    )
