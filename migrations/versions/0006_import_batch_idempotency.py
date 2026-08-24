"""Add database-enforced import admission idempotency.

Revision ID: 0006_import_batch_idempotency
Revises: 0005_import_checkpoints
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_import_batch_idempotency"
down_revision = "0005_import_checkpoints"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("import_batch") as batch:
        batch.add_column(sa.Column("idempotency_key", sa.String(length=64), nullable=False))
        batch.create_unique_constraint("uq_import_batch_idempotency_key", ["idempotency_key"])


def downgrade() -> None:
    with op.batch_alter_table("import_batch") as batch:
        batch.drop_constraint("uq_import_batch_idempotency_key", type_="unique")
        batch.drop_column("idempotency_key")
