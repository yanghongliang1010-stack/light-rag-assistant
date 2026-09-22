# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0017_persistent_conversation_context.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist safe conversation context across Pilot process restarts.

Revision ID: 0017_persistent_conversation_context
Revises: 0016_multi_domain_fusion
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0017_persistent_conversation_context"
down_revision = "0016_multi_domain_fusion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chat_session_context",
        sa.Column("session_id", sa.String(length=80), primary_key=True),
        sa.Column("facts", sa.JSON(), nullable=False),
        sa.Column("recent_turn_count", sa.SmallInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("recent_turn_count >= 0 AND recent_turn_count <= 8", name="ck_chat_context_turns"),
    )
    op.create_index("ix_chat_session_context_expires_at", "chat_session_context", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_chat_session_context_expires_at", table_name="chat_session_context")
    op.drop_table("chat_session_context")
