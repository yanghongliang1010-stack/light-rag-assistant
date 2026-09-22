# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0020_release_candidate_workflow_lock.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Lock release candidates to the reviewed workflow definition revision.

Revision ID: 0020_release_candidate_workflow_lock
Revises: 0019_assistant_feedback
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0020_release_candidate_workflow_lock"
down_revision = "0019_assistant_feedback"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Keep already-applied release-governance migrations immutable."""
    op.add_column(
        "agent_release_candidate",
        sa.Column("workflow_row_version", sa.Integer(), nullable=False, server_default="1"),
    )


def downgrade() -> None:
    op.drop_column("agent_release_candidate", "workflow_row_version")
