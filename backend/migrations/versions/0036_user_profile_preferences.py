# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0036_user_profile_preferences.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：为已登录账号保存低风险的语言与主题偏好。
# 使用边界：不存储邮箱、手机号、微信、密码、令牌或业务资料。
# =============================================================================
"""Persist low-risk account display preferences.

Revision ID: 0036_user_profile_preferences
Revises: 0035_import_connector_drafts
Create Date: 2026-09-22
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0036_user_profile_preferences"
down_revision = "0035_import_connector_drafts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add one preference row per account; personal contact fields remain out of scope."""
    op.create_table(
        "app_user_preference",
        sa.Column("user_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False, server_default="system"),
        sa.Column("theme", sa.String(length=16), nullable=False, server_default="system"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "language IN ('system', 'zh-CN')", name="ck_app_user_preference_language"
        ),
        sa.CheckConstraint(
            "theme IN ('system', 'light', 'dark')", name="ck_app_user_preference_theme"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.user_id"]),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade() -> None:
    op.drop_table("app_user_preference")
