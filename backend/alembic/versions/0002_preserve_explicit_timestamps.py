"""Preserve repository-supplied timestamps and allow null run scores."""

from alembic import op


revision = "0002_pg_compat"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.updated_at IS NOT DISTINCT FROM OLD.updated_at THEN
                NEW.updated_at = now();
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute("ALTER TABLE runs DROP CONSTRAINT IF EXISTS ck_runs_scores_object")
    op.execute(
        """
        ALTER TABLE runs ADD CONSTRAINT ck_runs_scores_object CHECK
            (eval_scores IS NULL OR jsonb_typeof(eval_scores) = 'object')
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE runs DROP CONSTRAINT IF EXISTS ck_runs_scores_object")
    op.execute(
        """
        ALTER TABLE runs ADD CONSTRAINT ck_runs_scores_object CHECK
            (jsonb_typeof(eval_scores) = 'object')
        """
    )
