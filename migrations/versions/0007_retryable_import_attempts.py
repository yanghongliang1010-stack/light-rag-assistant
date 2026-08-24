"""Enforce bounded, single-active import recovery attempts.

Revision ID: 0007_retryable_import_attempts
Revises: 0006_import_batch_idempotency
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_retryable_import_attempts"
down_revision = "0006_import_batch_idempotency"
branch_labels = None
depends_on = None

_ACTIVE_TASK_PREDICATE = "state IN ('pending', 'validating', 'processing', 'indexing')"


def upgrade() -> None:
    with op.batch_alter_table("import_task") as batch:
        batch.create_check_constraint("ck_import_task_attempt_no_upper", "attempt_no <= 3")
    op.create_index(
        "uq_import_task_one_active_batch",
        "import_task",
        ["batch_id"],
        unique=True,
        postgresql_where=sa.text(_ACTIVE_TASK_PREDICATE),
        sqlite_where=sa.text(_ACTIVE_TASK_PREDICATE),
    )


def downgrade() -> None:
    op.drop_index("uq_import_task_one_active_batch", table_name="import_task")
    with op.batch_alter_table("import_task") as batch:
        batch.drop_constraint("ck_import_task_attempt_no_upper", type_="check")
