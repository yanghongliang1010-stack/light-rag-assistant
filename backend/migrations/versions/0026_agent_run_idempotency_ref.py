# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0026_agent_run_idempotency_ref.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist the opaque per-run idempotency reference used by fixed graph retries.

Revision ID: 0026_agent_run_idempotency_ref
Revises: 0025_release_candidate_reviewed_contract_ref
Create Date: 2026-09-14
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0026_agent_run_idempotency_ref"
down_revision = "0025_release_candidate_reviewed_contract_ref"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 历史运行没有可信原始轮次键，保持 NULL；不从会话或正文反推。
    op.add_column("agent_run", sa.Column("idempotency_ref", sa.String(length=24), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_run", "idempotency_ref")
