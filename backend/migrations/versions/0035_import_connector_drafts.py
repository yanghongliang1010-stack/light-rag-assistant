# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0035_import_connector_drafts.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist non-sensitive external import connector drafts.

Revision ID: 0035_import_connector_drafts
Revises: 0034_manual_inventory_snapshot_import
Create Date: 2026-09-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0035_import_connector_drafts"
down_revision = "0034_manual_inventory_snapshot_import"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Save connection plans only; no credentials, endpoints or source records are migrated."""
    op.create_table(
        "import_connector_draft",
        sa.Column("connector_draft_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("connector_key", sa.String(length=64), nullable=False),
        sa.Column("connection_name", sa.String(length=128), nullable=False),
        sa.Column("upload_profile_key", sa.String(length=64), nullable=False),
        sa.Column("sync_mode", sa.String(length=32), nullable=False),
        sa.Column("authorization_method", sa.String(length=32), nullable=False),
        sa.Column("resource_reference", sa.String(length=128), nullable=False),
        sa.Column("authorization_scope_ref", sa.String(length=128), nullable=False),
        sa.Column("schedule_key", sa.String(length=32), nullable=False),
        sa.Column("connection_state", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "sync_mode IN ('manual_export_csv', 'api_poll', 'webhook')",
            name="ck_import_connector_draft_sync_mode",
        ),
        sa.CheckConstraint(
            "schedule_key IN ('manual', 'daily', 'hourly')",
            name="ck_import_connector_draft_schedule",
        ),
        sa.CheckConstraint(
            "connection_state IN ('manual_export_ready', 'authorization_required')",
            name="ck_import_connector_draft_state",
        ),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["app_user.user_id"]),
        sa.PrimaryKeyConstraint("connector_draft_id"),
    )
    op.create_index(
        "ix_import_connector_draft_owner_updated",
        "import_connector_draft",
        ["created_by_user_id", "updated_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_import_connector_draft_owner_updated", table_name="import_connector_draft")
    op.drop_table("import_connector_draft")
