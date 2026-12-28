"""Align check constraint names and add composite prompt ownership FKs.

Revision ID: 0005_constraints_fks
Revises: 0004_harden_schema
"""

from alembic import op

revision = "0005_constraints_fks"
down_revision = "0004_harden_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Rename unnamed CHECK constraints from 0001 to match app/db/models.py.
    op.execute(
        "ALTER TABLE project_members DROP CONSTRAINT IF EXISTS project_members_role_check"
    )
    op.execute(
        "ALTER TABLE project_members ADD CONSTRAINT ck_project_members_role "
        "CHECK (role IN ('owner', 'collaborator'))"
    )

    op.execute(
        "ALTER TABLE prompt_experiments DROP CONSTRAINT IF EXISTS prompt_experiments_status_check"
    )
    op.execute(
        "ALTER TABLE prompt_experiments ADD CONSTRAINT ck_prompt_experiments_status "
        "CHECK (status IN ('draft', 'running', 'paused', 'completed'))"
    )
    op.execute(
        "ALTER TABLE prompt_experiments DROP CONSTRAINT IF EXISTS prompt_experiments_fallback_type_check"
    )
    op.execute(
        "ALTER TABLE prompt_experiments ADD CONSTRAINT ck_prompt_experiments_fallback_type "
        "CHECK (fallback_type IN ('version', 'label'))"
    )

    op.execute("ALTER TABLE runs DROP CONSTRAINT IF EXISTS runs_source_check")
    op.execute(
        "ALTER TABLE runs ADD CONSTRAINT ck_runs_source "
        "CHECK (source IN ('playground', 'sdk'))"
    )
    op.execute("ALTER TABLE runs DROP CONSTRAINT IF EXISTS runs_status_check")
    op.execute(
        "ALTER TABLE runs ADD CONSTRAINT ck_runs_status "
        "CHECK (status IN ('success', 'error', 'timeout'))"
    )

    # 2. Enforce cross-project prompt ownership via composite foreign keys.
    op.execute(
        "ALTER TABLE prompts ADD CONSTRAINT uq_prompts_id_project UNIQUE (id, project_id)"
    )
    op.execute(
        "ALTER TABLE prompt_versions ADD CONSTRAINT fk_prompt_versions_prompt_id_project_id "
        "FOREIGN KEY (prompt_id, project_id) REFERENCES prompts (id, project_id) ON DELETE CASCADE"
    )
    op.execute(
        "ALTER TABLE prompt_experiments ADD CONSTRAINT fk_prompt_experiments_prompt_id_project_id "
        "FOREIGN KEY (prompt_id, project_id) REFERENCES prompts (id, project_id) ON DELETE RESTRICT"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE prompt_experiments DROP CONSTRAINT IF EXISTS fk_prompt_experiments_prompt_id_project_id"
    )
    op.execute(
        "ALTER TABLE prompt_versions DROP CONSTRAINT IF EXISTS fk_prompt_versions_prompt_id_project_id"
    )
    op.execute("ALTER TABLE prompts DROP CONSTRAINT IF EXISTS uq_prompts_id_project")

    op.execute("ALTER TABLE runs DROP CONSTRAINT IF EXISTS ck_runs_status")
    op.execute(
        "ALTER TABLE runs ADD CONSTRAINT runs_status_check "
        "CHECK (status IN ('success', 'error', 'timeout'))"
    )
    op.execute("ALTER TABLE runs DROP CONSTRAINT IF EXISTS ck_runs_source")
    op.execute(
        "ALTER TABLE runs ADD CONSTRAINT runs_source_check "
        "CHECK (source IN ('playground', 'sdk'))"
    )

    op.execute(
        "ALTER TABLE prompt_experiments DROP CONSTRAINT IF EXISTS ck_prompt_experiments_fallback_type"
    )
    op.execute(
        "ALTER TABLE prompt_experiments ADD CONSTRAINT prompt_experiments_fallback_type_check "
        "CHECK (fallback_type IN ('version', 'label'))"
    )
    op.execute(
        "ALTER TABLE prompt_experiments DROP CONSTRAINT IF EXISTS ck_prompt_experiments_status"
    )
    op.execute(
        "ALTER TABLE prompt_experiments ADD CONSTRAINT prompt_experiments_status_check "
        "CHECK (status IN ('draft', 'running', 'paused', 'completed'))"
    )

    op.execute(
        "ALTER TABLE project_members DROP CONSTRAINT IF EXISTS ck_project_members_role"
    )
    op.execute(
        "ALTER TABLE project_members ADD CONSTRAINT project_members_role_check "
        "CHECK (role IN ('owner', 'collaborator'))"
    )
