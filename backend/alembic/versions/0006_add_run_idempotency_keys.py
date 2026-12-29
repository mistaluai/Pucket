"""Add run_idempotency_keys table for idempotent POST /runs ingestion.

Revision ID: 0006_run_idempotency_keys
Revises: 0005_constraints_fks
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006_run_idempotency_keys"
down_revision = "0005_constraints_fks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "run_idempotency_keys",
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint(
            "project_id",
            "idempotency_key",
            name="pk_run_idempotency_keys",
        ),
        sa.CheckConstraint(
            "length(btrim(idempotency_key)) > 0",
            name="ck_run_idempotency_keys_not_blank",
        ),
        sa.CheckConstraint(
            "length(idempotency_key) <= 128",
            name="ck_run_idempotency_keys_length",
        ),
    )
    op.create_index(
        "ix_run_idempotency_keys_created_at",
        "run_idempotency_keys",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_run_idempotency_keys_created_at",
        table_name="run_idempotency_keys",
    )
    op.drop_table("run_idempotency_keys")
