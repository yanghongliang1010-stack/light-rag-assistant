# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0029_product_inventory_tool_registration.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Upgrade the persisted product evidence baseline with inventory list access.

Revision ID: 0029_product_inventory_tool_registration
Revises: 0028_operational_observability
Create Date: 2026-09-14
"""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "0029_product_inventory_tool_registration"
down_revision = "0028_operational_observability"
branch_labels = None
depends_on = None

_PRODUCT_EVIDENCE_TOOLS = [
    "get_product",
    "list_inventory",
    "get_product_performance",
    "get_order_snapshot",
]


def upgrade() -> None:
    """Migrate only the source-controlled v1 bootstrap definition.

    The registered v1 definition predates the two read-only product tools.  It
    is a seeded baseline (not a user-authored draft), so this versioned data
    migration updates its capability contract atomically and keeps all other
    Agent versions untouched.
    """
    definitions = sa.table(
        "agent_definition",
        sa.column("agent_key", sa.String()),
        sa.column("version", sa.String()),
        sa.column("state", sa.String()),
        sa.column("tool_names", sa.JSON()),
        sa.column("row_version", sa.Integer()),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    connection = op.get_bind()
    row = connection.execute(
        sa.select(definitions.c.tool_names).where(
            definitions.c.agent_key == "product-evidence",
            definitions.c.version == "v1",
            definitions.c.state == "registered",
        )
    ).first()
    if row is None:
        return
    current_tools = [str(item) for item in (row.tool_names or [])]
    if current_tools == _PRODUCT_EVIDENCE_TOOLS:
        return
    connection.execute(
        definitions.update()
        .where(
            definitions.c.agent_key == "product-evidence",
            definitions.c.version == "v1",
            definitions.c.state == "registered",
        )
        .values(
            tool_names=_PRODUCT_EVIDENCE_TOOLS,
            row_version=definitions.c.row_version + 1,
            updated_at=datetime.now(UTC),
        )
    )


def downgrade() -> None:
    """Restore the previous v1 bootstrap capability list when rolling back."""
    definitions = sa.table(
        "agent_definition",
        sa.column("agent_key", sa.String()),
        sa.column("version", sa.String()),
        sa.column("state", sa.String()),
        sa.column("tool_names", sa.JSON()),
        sa.column("row_version", sa.Integer()),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    connection = op.get_bind()
    connection.execute(
        definitions.update()
        .where(
            definitions.c.agent_key == "product-evidence",
            definitions.c.version == "v1",
            definitions.c.state == "registered",
            definitions.c.tool_names == _PRODUCT_EVIDENCE_TOOLS,
        )
        .values(
            tool_names=["get_product", "get_product_performance"],
            row_version=definitions.c.row_version + 1,
            updated_at=datetime.now(UTC),
        )
    )
