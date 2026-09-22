# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0019_assistant_feedback.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist safe assistant feedback categories and handling state.

Revision ID: 0019_assistant_feedback
Revises: 0018_agent_release_governance
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0019_assistant_feedback"
down_revision = "0018_agent_release_governance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_feedback",
        sa.Column("feedback_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("session_id", sa.String(length=80), nullable=False),
        sa.Column("agent_run_id", sa.Uuid(as_uuid=False), sa.ForeignKey("agent_run.run_id"), nullable=True),
        sa.Column("execution_id", sa.String(length=36), nullable=True),
        sa.Column("feedback_kind", sa.String(length=24), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_by_username", sa.String(length=64), nullable=False),
        sa.Column("assigned_to_username", sa.String(length=64), nullable=True),
        sa.Column("resolution_code", sa.String(length=64), nullable=True),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("feedback_kind IN ('helpful', 'needs_improvement')", name="ck_assistant_feedback_kind"),
        sa.CheckConstraint("category IN ('answer_quality', 'routing', 'evidence', 'data_freshness', 'ui', 'other')", name="ck_assistant_feedback_category"),
        sa.CheckConstraint("status IN ('open', 'in_review', 'resolved', 'dismissed')", name="ck_assistant_feedback_status"),
    )
    op.create_index("ix_assistant_feedback_status_updated", "assistant_feedback", ["status", "updated_at"])
    op.create_index("ix_assistant_feedback_session", "assistant_feedback", ["session_id"])


def downgrade() -> None:
    op.drop_index("ix_assistant_feedback_session", table_name="assistant_feedback")
    op.drop_index("ix_assistant_feedback_status_updated", table_name="assistant_feedback")
    op.drop_table("assistant_feedback")
