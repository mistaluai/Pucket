"""Relax run error_code check, allow polymorphic version creators, drop duplicate FK.

Revision ID: 0004_harden_schema
Revises: 0003_run_partition
"""

from alembic import op
import sqlalchemy as sa

revision = "0004_harden_schema"
down_revision = "0003_run_partition"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Allow optional error_code on error/timeout runs while forbidding it on success.
    op.execute("ALTER TABLE runs DROP CONSTRAINT IF EXISTS ck_runs_error_shape")
    op.execute("""
        ALTER TABLE runs ADD CONSTRAINT ck_runs_error_shape CHECK (
            (status = 'success' AND error_code IS NULL) OR
            (status IN ('error', 'timeout') AND
             (error_code IS NULL OR length(btrim(error_code)) > 0))
        )
        """)

    # 2. Remove duplicate foreign key on prompt_versions.prompt_id.
    op.execute(
        "ALTER TABLE prompt_versions DROP CONSTRAINT IF EXISTS fk_prompt_versions_prompt_project"
    )

    # 3. Allow polymorphic created_by / created_by_type across user, api_key, agent, worker.
    op.execute(
        "ALTER TABLE prompt_versions DROP CONSTRAINT IF EXISTS prompt_versions_created_by_fkey"
    )
    op.execute(
        "ALTER TABLE prompt_versions DROP CONSTRAINT IF EXISTS ck_prompt_versions_creator_user"
    )
    op.execute(
        "ALTER TABLE prompt_versions DROP CONSTRAINT IF EXISTS prompt_versions_created_by_type_check"
    )
    op.execute("ALTER TABLE prompt_versions ALTER COLUMN created_by_type DROP NOT NULL")
    op.execute("ALTER TABLE prompt_versions ALTER COLUMN created_by_type DROP DEFAULT")
    op.execute(
        "UPDATE prompt_versions SET created_by_type = NULL WHERE created_by IS NULL"
    )
    op.execute("""
        ALTER TABLE prompt_versions ADD CONSTRAINT ck_prompt_versions_creator_type CHECK (
            created_by_type IS NULL OR
            created_by_type IN ('user', 'api_key', 'agent', 'worker')
        )
        """)
    op.execute("""
        ALTER TABLE prompt_versions ADD CONSTRAINT ck_prompt_versions_creator_pair CHECK (
            (created_by IS NULL) = (created_by_type IS NULL)
        )
        """)


def downgrade() -> None:
    non_user_count = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT COUNT(*) FROM prompt_versions "
                "WHERE created_by IS NOT NULL AND created_by_type <> 'user'"
            )
        )
        .scalar_one()
    )
    if non_user_count:
        raise RuntimeError(
            f"Cannot downgrade 0004_harden_schema: {non_user_count} row(s) in "
            "prompt_versions have created_by IS NOT NULL with created_by_type <> 'user'. "
            "Downgrading would violate ck_prompt_versions_creator_user and "
            "prompt_versions_created_by_fkey without losing attribution data."
        )

    op.execute(
        "ALTER TABLE prompt_versions DROP CONSTRAINT IF EXISTS ck_prompt_versions_creator_pair"
    )
    op.execute(
        "ALTER TABLE prompt_versions DROP CONSTRAINT IF EXISTS ck_prompt_versions_creator_type"
    )
    op.execute(
        "UPDATE prompt_versions SET created_by_type = 'user' WHERE created_by_type IS NULL"
    )
    op.execute(
        "ALTER TABLE prompt_versions ALTER COLUMN created_by_type SET DEFAULT 'user'"
    )
    op.execute("ALTER TABLE prompt_versions ALTER COLUMN created_by_type SET NOT NULL")
    op.execute("""
        ALTER TABLE prompt_versions ADD CONSTRAINT prompt_versions_created_by_type_check CHECK (
            created_by_type IN ('user', 'api_key', 'agent', 'worker')
        )
        """)
    op.execute("""
        ALTER TABLE prompt_versions ADD CONSTRAINT ck_prompt_versions_creator_user CHECK (
            created_by IS NULL OR created_by_type = 'user'
        )
        """)
    op.execute("""
        ALTER TABLE prompt_versions ADD CONSTRAINT prompt_versions_created_by_fkey
            FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
        """)
    op.execute("""
        ALTER TABLE prompt_versions ADD CONSTRAINT fk_prompt_versions_prompt_project
            FOREIGN KEY (prompt_id) REFERENCES prompts(id) ON DELETE CASCADE
        """)

    op.execute(
        "UPDATE runs SET error_code = 'UNSPECIFIED' "
        "WHERE status IN ('error', 'timeout') AND error_code IS NULL"
    )
    op.execute("ALTER TABLE runs DROP CONSTRAINT IF EXISTS ck_runs_error_shape")
    op.execute("""
        ALTER TABLE runs ADD CONSTRAINT ck_runs_error_shape CHECK (
            (status = 'success' AND error_code IS NULL) OR
            (status IN ('error', 'timeout') AND error_code IS NOT NULL)
        )
        """)
