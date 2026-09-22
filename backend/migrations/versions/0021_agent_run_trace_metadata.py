# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0021_agent_run_trace_metadata.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist safe multi-Agent trace dimensions for replay and diagnostics.

Revision ID: 0021_agent_run_trace_metadata
Revises: 0020_release_candidate_workflow_lock
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0021_agent_run_trace_metadata"
down_revision = "0020_release_candidate_workflow_lock"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add only bounded metadata; historical rows receive explicit unknown/default values."""
    op.add_column("agent_run", sa.Column("parent_run_id", sa.Uuid(as_uuid=False), nullable=True))
    op.add_column("agent_run", sa.Column("release_ref", sa.String(length=64), nullable=True))
    op.add_column("agent_run", sa.Column("policy_ref", sa.String(length=64), nullable=True))
    op.add_column(
        "agent_run",
        sa.Column("skill_revisions", sa.JSON(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "agent_run",
        sa.Column("tool_elapsed_ms", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "agent_run",
        sa.Column("retry_count", sa.SmallInteger(), nullable=False, server_default="0"),
    )
    op.add_column("agent_run", sa.Column("model_latency_ms", sa.Integer(), nullable=True))
    op.add_column(
        "agent_run",
        sa.Column("token_status", sa.String(length=16), nullable=False, server_default="unknown"),
    )
    op.add_column(
        "agent_run",
        sa.Column("cost_status", sa.String(length=16), nullable=False, server_default="unknown"),
    )
    op.add_column("agent_run", sa.Column("degraded_path", sa.String(length=96), nullable=True))
    op.add_column("agent_run_step", sa.Column("tool_name", sa.String(length=64), nullable=True))
    op.add_column(
        "agent_run_step",
        sa.Column("retry_count", sa.SmallInteger(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("agent_run_step", "retry_count")
    op.drop_column("agent_run_step", "tool_name")
    op.drop_column("agent_run", "degraded_path")
    op.drop_column("agent_run", "cost_status")
    op.drop_column("agent_run", "token_status")
    op.drop_column("agent_run", "model_latency_ms")
    op.drop_column("agent_run", "retry_count")
    op.drop_column("agent_run", "tool_elapsed_ms")
    op.drop_column("agent_run", "skill_revisions")
    op.drop_column("agent_run", "policy_ref")
    op.drop_column("agent_run", "release_ref")
    op.drop_column("agent_run", "parent_run_id")
