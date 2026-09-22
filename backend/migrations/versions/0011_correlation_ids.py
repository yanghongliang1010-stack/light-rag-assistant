# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0011_correlation_ids.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist the safe correlation ID for execution and import task chains.

Revision ID: 0011_correlation_ids
Revises: 0010_question_execution_versions
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011_correlation_ids"
down_revision = "0010_question_execution_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("question_execution", sa.Column("correlation_id", sa.String(length=36)))
    op.add_column("import_task", sa.Column("correlation_id", sa.String(length=36)))


def downgrade() -> None:
    op.drop_column("import_task", "correlation_id")
    op.drop_column("question_execution", "correlation_id")
