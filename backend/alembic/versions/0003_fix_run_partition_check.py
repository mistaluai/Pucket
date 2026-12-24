"""Align the existing default run partition with the nullable score check."""

from alembic import op


revision = "0003_run_partition"
down_revision = "0002_pg_compat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE runs DETACH PARTITION runs_default")
    op.execute("ALTER TABLE runs_default DROP CONSTRAINT IF EXISTS ck_runs_scores_object")
    op.execute(
        """
        ALTER TABLE runs_default ADD CONSTRAINT ck_runs_scores_object CHECK
            (eval_scores IS NULL OR jsonb_typeof(eval_scores) = 'object')
        """
    )
    op.execute("ALTER TABLE runs ATTACH PARTITION runs_default DEFAULT")


def downgrade() -> None:
    # The parent constraint remains the source of truth on downgrade.
    pass
