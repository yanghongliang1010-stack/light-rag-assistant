# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0001_auth_foundation.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Create the minimum persisted administrator identity table.

Revision ID: 0001_auth_foundation
Revises:
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_auth_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_user",
        sa.Column("user_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("login_name", sa.String(length=64), nullable=False),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column("account_state", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("account_state IN ('active', 'disabled')", name="ck_app_user_account_state"),
        sa.PrimaryKeyConstraint("user_id"),
        sa.UniqueConstraint("login_name"),
    )


def downgrade() -> None:
    op.drop_table("app_user")
