# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0023_agent_definition_skill_names.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist Agent Skill bindings with versioned definitions.

Revision ID: 0023_agent_definition_skill_names
Revises: 0022_feedback_execution_fk
Create Date: 2026-09-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0023_agent_definition_skill_names"
down_revision = "0022_feedback_execution_fk"
branch_labels = None
depends_on = None


_SKILL_ASSIGNMENTS = {
    "coordinator": ["route-selection", "delegation-budget"],
    "product-evidence": ["product-fact-boundary", "product-performance-scope"],
    "metric-evidence": ["metric-allowlist", "metric-date-scope"],
    "knowledge-evidence": ["authorized-retrieval", "source-citation"],
    "evidence-guard": ["evidence-completeness", "evidence-conflict"],
    "explanation-composer": ["evidence-only-composition", "approved-model-boundary"],
    "output-guard": ["output-contract", "safe-refusal"],
    "finance-metric-evidence": ["finance-metric-allowlist", "finance-date-currency"],
    "finance-evidence": ["expense-snapshot-fields", "expense-missing-data"],
    "crm-metric-evidence": ["crm-metric-allowlist", "crm-period-evidence"],
    "crm-evidence": ["lead-snapshot-fields", "lead-missing-record"],
    "refund-evidence": ["refund-snapshot-fields", "refund-aggregation-refusal"],
    "data-analysis-evidence": ["trend-window-limit", "trend-source-evidence"],
}


def upgrade() -> None:
    with op.batch_alter_table("agent_definition") as batch_op:
        batch_op.add_column(sa.Column("skill_names", sa.JSON(), nullable=True))

    definitions = sa.table(
        "agent_definition",
        sa.column("agent_key", sa.String()),
        sa.column("skill_names", sa.JSON()),
    )
    connection = op.get_bind()
    for agent_key, skill_names in _SKILL_ASSIGNMENTS.items():
        connection.execute(
            definitions.update()
            .where(definitions.c.agent_key == agent_key)
            .values(skill_names=skill_names)
        )
    # 未登记的旧自定义 Agent 也必须显式表现为无 Skill；控制面会据此拒绝
    # 它被放进需要两个 Skill 的受控 Agent 工作流，而不是静默套用代码默认值。
    connection.execute(
        definitions.update()
        .where(definitions.c.skill_names.is_(None))
        .values(skill_names=[])
    )
    with op.batch_alter_table("agent_definition") as batch_op:
        batch_op.alter_column("skill_names", existing_type=sa.JSON(), nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("agent_definition") as batch_op:
        batch_op.drop_column("skill_names")
