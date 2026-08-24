"""Add private-file quarantine state and safe failure reports.

Revision ID: 0008_import_quarantine_reports
Revises: 0007_retryable_import_attempts
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008_import_quarantine_reports"
down_revision = "0007_retryable_import_attempts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("import_file") as batch:
        batch.add_column(
            sa.Column(
                "storage_state",
                sa.String(length=16),
                nullable=False,
                server_default=sa.text("'incoming'"),
            )
        )
        batch.add_column(sa.Column("quarantined_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_check_constraint(
            "ck_import_file_storage_state", "storage_state IN ('incoming', 'quarantined')"
        )
    op.create_table(
        "import_failure_report",
        sa.Column("failure_report_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("task_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("failure_code", sa.String(length=64), nullable=False),
        sa.Column("error_category", sa.String(length=32), nullable=False),
        sa.Column("user_message", sa.String(length=256), nullable=False),
        sa.Column("recommended_action", sa.String(length=256), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "error_category IN ('data_privacy', 'input_integrity', 'data_format', "
            "'data_quality', 'import_contract')",
            name="ck_import_failure_report_category",
        ),
        sa.ForeignKeyConstraint(["task_id"], ["import_task.task_id"]),
        sa.PrimaryKeyConstraint("failure_report_id"),
        sa.UniqueConstraint("task_id", name="uq_import_failure_report_task"),
    )


def downgrade() -> None:
    op.drop_table("import_failure_report")
    with op.batch_alter_table("import_file") as batch:
        batch.drop_constraint("ck_import_file_storage_state", type_="check")
        batch.drop_column("quarantined_at")
        batch.drop_column("storage_state")
