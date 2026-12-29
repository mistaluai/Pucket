"""Add request_hash column to run_idempotency_keys.

Revision ID: 0007_run_idem_request_hash
Revises: 0006_run_idempotency_keys
"""

import sqlalchemy as sa
from alembic import op

revision = "0007_run_idem_request_hash"
down_revision = "0006_run_idempotency_keys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "run_idempotency_keys",
        sa.Column("request_hash", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("run_idempotency_keys", "request_hash")
