# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0018_agent_release_governance.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist local Agent release gates, approval, canary and rollback events.

Revision ID: 0018_agent_release_governance
Revises: 0017_persistent_conversation_context
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0018_agent_release_governance"
down_revision = "0017_persistent_conversation_context"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_release_candidate",
        sa.Column("release_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("workflow_key", sa.String(length=64), nullable=False),
        sa.Column("workflow_version", sa.String(length=16), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("baseline_ref", sa.String(length=96), nullable=False),
        sa.Column("gate_summary", sa.JSON(), nullable=False),
        sa.Column("approved_by_username", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rollout_percent", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("stable_release_id", sa.Uuid(as_uuid=False), nullable=True),
        sa.Column("rollback_reason", sa.String(length=96), nullable=True),
        sa.Column("health_failure_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "state IN ('draft', 'evaluated', 'tool_checked', 'security_checked', "
            "'regression_checked', 'awaiting_approval', 'approved', 'canary', 'active', "
            "'superseded', 'rejected', 'rolled_back')",
            name="ck_agent_release_candidate_state",
        ),
        sa.CheckConstraint("rollout_percent IN (0, 10, 25, 50, 100)", name="ck_agent_release_rollout"),
        sa.CheckConstraint("health_failure_count >= 0", name="ck_agent_release_failure_count"),
        sa.UniqueConstraint("workflow_key", "workflow_version", name="uq_agent_release_workflow_version"),
    )
    op.create_index(
        "ix_agent_release_workflow_state",
        "agent_release_candidate",
        ["workflow_key", "state"],
    )
    op.create_table(
        "agent_release_event",
        sa.Column("event_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column(
            "release_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("agent_release_candidate.release_id"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("reason_code", sa.String(length=96), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "event_type IN ('candidate_created', 'baseline_bootstrapped', 'agent_evaluated', "
            "'tool_permission_checked', 'security_checked', "
            "'regression_checked', 'approval_requested', 'approved', 'canary_started', "
            "'rollout_changed', 'promoted', 'health_passed', 'health_failed', 'rolled_back', 'rejected')",
            name="ck_agent_release_event_type",
        ),
    )
    op.create_index(
        "ix_agent_release_event_release_created",
        "agent_release_event",
        ["release_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_agent_release_event_release_created", table_name="agent_release_event")
    op.drop_table("agent_release_event")
    op.drop_index("ix_agent_release_workflow_state", table_name="agent_release_candidate")
    op.drop_table("agent_release_candidate")
