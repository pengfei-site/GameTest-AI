"""Add immutable requirement-analysis modules and bind clarification history.

Revision ID: 0018_requirement_modules
Revises: 0017_prompt_business_type_scope
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0018_requirement_modules"
down_revision: str | None = "0017_prompt_business_type_scope"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Prevent concurrent writers from inserting clarification rows while the
    # immutable history triggers are temporarily replaced for the one-time backfill.
    op.execute(
        "LOCK TABLE requirement_analyses, requirement_questions, "
        "question_resolution_events IN ACCESS EXCLUSIVE MODE"
    )

    op.create_table(
        "requirement_analysis_modules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("module_key", sa.String(length=100), nullable=False),
        sa.Column("module_name", sa.String(length=200), nullable=False),
        sa.Column("is_other", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "btrim(module_key) <> ''",
            name="ck_requirement_analysis_modules_module_key_nonblank",
        ),
        sa.CheckConstraint(
            "btrim(module_name) <> ''",
            name="ck_requirement_analysis_modules_module_name_nonblank",
        ),
        sa.CheckConstraint(
            "(is_other AND module_key = 'OTHER' AND module_name = '其他模块') "
            "OR (NOT is_other AND module_key <> 'OTHER' AND btrim(module_name) <> '其他模块')",
            name="ck_requirement_analysis_modules_other_canonical",
        ),
        sa.ForeignKeyConstraint(
            ["analysis_id", "organization_id", "project_id"],
            [
                "requirement_analyses.id",
                "requirement_analyses.organization_id",
                "requirement_analyses.project_id",
            ],
            name="fk_requirement_analysis_modules_analysis_scope",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_requirement_analysis_modules"),
        sa.UniqueConstraint(
            "id",
            "analysis_id",
            "organization_id",
            "project_id",
            name="uq_requirement_analysis_modules_scope",
        ),
        sa.UniqueConstraint(
            "analysis_id",
            "module_key",
            name="uq_requirement_analysis_modules_analysis_key",
        ),
    )
    op.create_index(
        "ix_requirement_analysis_modules_analysis",
        "requirement_analysis_modules",
        ["analysis_id"],
    )
    op.create_index(
        "uq_requirement_analysis_modules_single_other",
        "requirement_analysis_modules",
        ["analysis_id"],
        unique=True,
        postgresql_where=sa.text("is_other = true"),
    )

    op.add_column("requirement_questions", sa.Column("module_id", sa.Uuid(), nullable=True))
    op.add_column("question_resolution_events", sa.Column("module_id", sa.Uuid(), nullable=True))

    # Existing immutable triggers protect historical rows. Drop only the two
    # row triggers inside this migration transaction; restore them before commit.
    op.execute("DROP TRIGGER trg_requirement_questions_immutable ON requirement_questions")
    op.execute(
        "DROP TRIGGER trg_question_resolution_events_immutable ON question_resolution_events"
    )

    # Preserve legacy analysis JSON and its SHA256 exactly. The legacy single
    # module is mapped to LEGACY_MAIN; analyses with no reliable legacy module
    # use OTHER. Every analysis receives exactly one canonical OTHER module.
    op.execute(
        """
        INSERT INTO requirement_analysis_modules (
            id, organization_id, project_id, analysis_id,
            module_key, module_name, is_other
        )
        SELECT
            gen_random_uuid(), a.organization_id, a.project_id, a.id,
            'OTHER', '其他模块', true
        FROM requirement_analyses a
        """
    )
    op.execute(
        """
        INSERT INTO requirement_analysis_modules (
            id, organization_id, project_id, analysis_id,
            module_key, module_name, is_other
        )
        SELECT
            gen_random_uuid(), a.organization_id, a.project_id, a.id,
            'LEGACY_MAIN', left(btrim(a.analysis_result ->> 'module'), 200), false
        FROM requirement_analyses a
        WHERE jsonb_typeof(a.analysis_result -> 'module') = 'string'
          AND NULLIF(btrim(a.analysis_result ->> 'module'), '') IS NOT NULL
          AND btrim(a.analysis_result ->> 'module') <> '其他模块'
        """
    )

    op.execute(
        """
        UPDATE requirement_questions q
        SET module_id = m.id
        FROM requirement_analyses a
        JOIN requirement_analysis_modules m
          ON m.analysis_id = a.id
         AND m.module_key = CASE
             WHEN jsonb_typeof(a.analysis_result -> 'module') = 'string'
              AND NULLIF(btrim(a.analysis_result ->> 'module'), '') IS NOT NULL
              AND btrim(a.analysis_result ->> 'module') <> '其他模块'
             THEN 'LEGACY_MAIN'
             ELSE 'OTHER'
         END
        WHERE q.analysis_id = a.id
        """
    )
    op.execute(
        """
        UPDATE question_resolution_events e
        SET module_id = q.module_id
        FROM requirement_questions q
        WHERE e.question_id = q.id
          AND e.analysis_id = q.analysis_id
        """
    )

    op.alter_column("requirement_questions", "module_id", nullable=False)
    op.alter_column("question_resolution_events", "module_id", nullable=False)

    op.create_unique_constraint(
        "uq_requirement_questions_module_scope",
        "requirement_questions",
        ["id", "module_id", "analysis_id", "organization_id", "project_id"],
    )
    op.create_foreign_key(
        "fk_requirement_questions_module_scope",
        "requirement_questions",
        "requirement_analysis_modules",
        ["module_id", "analysis_id", "organization_id", "project_id"],
        ["id", "analysis_id", "organization_id", "project_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_question_resolution_events_question_module_scope",
        "question_resolution_events",
        "requirement_questions",
        ["question_id", "module_id", "analysis_id", "organization_id", "project_id"],
        ["id", "module_id", "analysis_id", "organization_id", "project_id"],
        ondelete="RESTRICT",
    )

    op.execute(
        """
        CREATE TRIGGER trg_requirement_questions_immutable
        BEFORE UPDATE OR DELETE ON requirement_questions
        FOR EACH ROW EXECUTE FUNCTION reject_requirement_history_mutation()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_question_resolution_events_immutable
        BEFORE UPDATE OR DELETE ON question_resolution_events
        FOR EACH ROW EXECUTE FUNCTION reject_requirement_history_mutation()
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_requirement_analysis_modules_immutable
        BEFORE UPDATE OR DELETE ON requirement_analysis_modules
        FOR EACH ROW EXECUTE FUNCTION reject_requirement_history_mutation()
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_requirement_analysis_modules_immutable "
        "ON requirement_analysis_modules"
    )
    op.drop_constraint(
        "fk_question_resolution_events_question_module_scope",
        "question_resolution_events",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_requirement_questions_module_scope",
        "requirement_questions",
        type_="foreignkey",
    )
    op.drop_constraint(
        "uq_requirement_questions_module_scope",
        "requirement_questions",
        type_="unique",
    )
    op.drop_column("question_resolution_events", "module_id")
    op.drop_column("requirement_questions", "module_id")
    op.drop_index(
        "uq_requirement_analysis_modules_single_other",
        table_name="requirement_analysis_modules",
    )
    op.drop_index(
        "ix_requirement_analysis_modules_analysis",
        table_name="requirement_analysis_modules",
    )
    op.drop_table("requirement_analysis_modules")
