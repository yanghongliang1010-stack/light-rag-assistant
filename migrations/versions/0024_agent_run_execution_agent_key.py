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
