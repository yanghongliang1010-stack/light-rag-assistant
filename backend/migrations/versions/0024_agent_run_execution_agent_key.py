# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0024_agent_run_execution_agent_key.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist the actual Agent selected for a safe run trace.

Revision ID: 0024_agent_run_execution_agent_key
Revises: 0023_agent_definition_skill_names
Create Date: 2026-09-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0024_agent_run_execution_agent_key"
down_revision = "0023_agent_definition_skill_names"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 历史轨迹没有可靠的根调用 Agent，不以步骤或工具名反推；保持 NULL。
    op.add_column("agent_run", sa.Column("execution_agent_key", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_run", "execution_agent_key")
