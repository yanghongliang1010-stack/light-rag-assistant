# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0037_import_delivery_leases.py
# 模块职责：为导入任务增加持久化投递状态和 Worker 租约，防止消息丢失与重复覆盖。
# 主要流程：旧任务标记为已投递；新任务由应用显式写入 pending 并通过租约投递。
# 使用边界：只改变任务控制元数据，不读取或迁移任何业务数据正文。
# =============================================================================
"""Add durable dispatch state and worker claim leases.

Revision ID: 0037_import_delivery_leases
Revises: 0036_user_profile_preferences
Create Date: 2026-09-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0037_import_delivery_leases"
down_revision = "0036_user_profile_preferences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("import_task") as batch:
        batch.add_column(sa.Column("claim_token", sa.Uuid(as_uuid=False), nullable=True))
        batch.add_column(sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(
            sa.Column(
                "dispatch_state",
                sa.String(length=16),
                nullable=False,
                server_default="queued",
            )
        )
        batch.add_column(
            sa.Column("dispatch_attempts", sa.Integer(), nullable=False, server_default="0")
        )
        batch.add_column(sa.Column("last_dispatch_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_check_constraint(
            "ck_import_task_dispatch_state",
            "dispatch_state IN ('pending', 'dispatching', 'queued')",
        )
        batch.create_check_constraint(
            "ck_import_task_dispatch_attempts",
            "dispatch_attempts >= 0",
        )


def downgrade() -> None:
    with op.batch_alter_table("import_task") as batch:
        batch.drop_constraint("ck_import_task_dispatch_attempts", type_="check")
        batch.drop_constraint("ck_import_task_dispatch_state", type_="check")
        batch.drop_column("dispatched_at")
        batch.drop_column("last_dispatch_at")
        batch.drop_column("dispatch_attempts")
        batch.drop_column("dispatch_state")
        batch.drop_column("claim_expires_at")
        batch.drop_column("claim_token")
