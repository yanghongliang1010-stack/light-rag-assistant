# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0034_manual_inventory_snapshot_import.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Add the controlled manual inventory-snapshot fact table.

Revision ID: 0034_manual_inventory_snapshot_import
Revises: 0033_knowledge_document_content_md5
Create Date: 2026-09-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0034_manual_inventory_snapshot_import"
down_revision = "0033_knowledge_document_content_md5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Store published-version-scoped manual inventory snapshots without source rows."""
    op.create_table(
        "inventory_snapshot_fact",
        sa.Column("inventory_snapshot_fact_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("data_version_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("source_product_id", sa.String(length=128), nullable=False),
        sa.Column("snapshot_at_local", sa.DateTime(timezone=False), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("available_stock", sa.Integer(), nullable=False),
        sa.Column("locked_stock", sa.Integer(), nullable=False),
        sa.Column("in_transit_stock", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "available_stock >= 0", name="ck_inventory_available_stock_non_negative"
        ),
        sa.CheckConstraint("locked_stock >= 0", name="ck_inventory_locked_stock_non_negative"),
        sa.CheckConstraint(
            "in_transit_stock >= 0", name="ck_inventory_in_transit_stock_non_negative"
        ),
        sa.ForeignKeyConstraint(["data_version_id"], ["data_version.data_version_id"]),
        sa.PrimaryKeyConstraint("inventory_snapshot_fact_id"),
        sa.UniqueConstraint(
            "data_version_id", "source_product_id", name="uq_inventory_snapshot_version_product"
        ),
    )


def downgrade() -> None:
    op.drop_table("inventory_snapshot_fact")
