"""Persist the safe correlation ID for execution and import task chains.

Revision ID: 0011_correlation_ids
Revises: 0010_question_execution_versions
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011_correlation_ids"
down_revision = "0010_question_execution_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("question_execution", sa.Column("correlation_id", sa.String(length=36)))
    op.add_column("import_task", sa.Column("correlation_id", sa.String(length=36)))


def downgrade() -> None:
    op.drop_column("import_task", "correlation_id")
    op.drop_column("question_execution", "correlation_id")
