# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0003_import_admission.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Create import batch, file manifest and pending task records.

Revision ID: 0003_import_admission
Revises: 0002_auth_sessions_lockout
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_import_admission"
down_revision = "0002_auth_sessions_lockout"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "import_batch",
        sa.Column("batch_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("submitted_by_user_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("batch_type", sa.String(length=32), nullable=False),
        sa.Column("source_system", sa.String(length=64), nullable=False),
        sa.Column("source_export_id", sa.String(length=128), nullable=False),
        sa.Column("schema_version", sa.String(length=64), nullable=False),
        sa.Column("source_exported_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("time_basis", sa.String(length=64), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=True),
        sa.Column("currency", sa.String(length=16), nullable=True),
        sa.Column("session_mode", sa.String(length=32), nullable=False),
        sa.Column("business_date_start", sa.Date(), nullable=True),
        sa.Column("business_date_end", sa.Date(), nullable=True),
        sa.Column("complete_snapshot", sa.Boolean(), nullable=False),
        sa.Column("previous_cursor", sa.String(length=256), nullable=True),
        sa.Column("current_cursor", sa.String(length=256), nullable=True),
        sa.Column("authorization_scope_ref", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "batch_type IN ('HISTORICAL_FULL', 'DAILY_CHANGESET', 'DAILY_PARTITION_SNAPSHOT')",
            name="ck_import_batch_type",
        ),
        sa.CheckConstraint("session_mode IN ('NO_SESSION', 'SESSION_LINKED')", name="ck_import_session_mode"),
        sa.ForeignKeyConstraint(["submitted_by_user_id"], ["app_user.user_id"]),
        sa.PrimaryKeyConstraint("batch_id"),
    )
    op.create_table(
        "import_file",
        sa.Column("import_file_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("batch_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("entity_kind", sa.String(length=32), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=256), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["batch_id"], ["import_batch.batch_id"]),
        sa.PrimaryKeyConstraint("import_file_id"),
        sa.UniqueConstraint("batch_id", "entity_kind", "file_sha256", name="uq_import_file_in_batch"),
        sa.UniqueConstraint("storage_key", name="uq_import_file_storage_key"),
    )
    op.create_table(
        "import_task",
        sa.Column("task_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("batch_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("recovered_from_task_id", sa.Uuid(as_uuid=False), nullable=True),
        sa.Column("manifest_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("task_type", sa.String(length=32), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state_changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_from_state", sa.String(length=16), nullable=True),
        sa.Column("failure_code", sa.String(length=64), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.CheckConstraint("state IN ('pending', 'validating', 'processing', 'indexing', 'completed', 'failed')", name="ck_import_task_state"),
        sa.CheckConstraint("task_type = 'INGEST_AND_PUBLISH'", name="ck_import_task_type"),
        sa.CheckConstraint("attempt_no >= 1", name="ck_import_task_attempt_no"),
        sa.ForeignKeyConstraint(["batch_id"], ["import_batch.batch_id"]),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["app_user.user_id"]),
        sa.ForeignKeyConstraint(["recovered_from_task_id"], ["import_task.task_id"]),
        sa.PrimaryKeyConstraint("task_id"),
        sa.UniqueConstraint("batch_id", "attempt_no", name="uq_import_task_batch_attempt"),
    )


def downgrade() -> None:
    op.drop_table("import_task")
    op.drop_table("import_file")
    op.drop_table("import_batch")
