# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0022_feedback_execution_fk.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Enforce feedback to execution-record referential integrity.

Revision ID: 0022_feedback_execution_fk
Revises: 0021_agent_run_trace_metadata
"""

from __future__ import annotations

from alembic import op

revision = "0022_feedback_execution_fk"
down_revision = "0021_agent_run_trace_metadata"
branch_labels = None
depends_on = None

_CONSTRAINT_NAME = "fk_assistant_feedback_execution"


def upgrade() -> None:
    """Add the missing database constraint without changing feedback contents."""
    with op.batch_alter_table("assistant_feedback") as batch_op:
        batch_op.create_foreign_key(
            _CONSTRAINT_NAME,
            "question_execution",
            ["execution_id"],
            ["execution_id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("assistant_feedback") as batch_op:
        batch_op.drop_constraint(_CONSTRAINT_NAME, type_="foreignkey")
