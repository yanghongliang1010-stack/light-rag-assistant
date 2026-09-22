# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0015_agent_run_records.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist agent run traces and step summaries.

Revision ID: 0015_agent_run_records
Revises: 0014_multi_agent_registry
Create Date: 2026-09-09
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0015_agent_run_records"
down_revision = "0014_multi_agent_registry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_run",
        sa.Column("run_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("correlation_id", sa.String(length=64), nullable=False),
        sa.Column("workflow_key", sa.String(length=64), nullable=False),
        sa.Column("workflow_version", sa.String(length=16), nullable=False),
        sa.Column("route_intent", sa.String(length=48), nullable=False),
        sa.Column("execution_mode", sa.String(length=32), nullable=False),
        sa.Column("answer_mode", sa.String(length=48), nullable=False),
        sa.Column("reason_code", sa.String(length=96)),
        sa.Column("run_state", sa.String(length=16), nullable=False),
        sa.Column("total_elapsed_ms", sa.Integer(), nullable=False),
        sa.Column("model_called", sa.Boolean(), nullable=False),
        sa.Column("prompt_tokens", sa.Integer()),
        sa.Column("completion_tokens", sa.Integer()),
        sa.Column("runtime_ref", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "agent_run_step",
        sa.Column("step_run_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column(
            "run_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("agent_run.run_id"),
            nullable=False,
        ),
        sa.Column("step_key", sa.String(length=64), nullable=False),
        sa.Column("agent_key", sa.String(length=64), nullable=False),
        sa.Column("step_state", sa.String(length=16), nullable=False),
        sa.Column("elapsed_ms", sa.Integer(), nullable=False),
        sa.Column("reason_code", sa.String(length=96)),
        sa.Column("position_no", sa.Integer(), nullable=False),
        sa.UniqueConstraint("run_id", "position_no", name="uq_agent_run_step_position"),
    )


def downgrade() -> None:
    op.drop_table("agent_run_step")
    op.drop_table("agent_run")
