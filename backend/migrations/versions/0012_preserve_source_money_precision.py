# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0012_preserve_source_money_precision.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Preserve DataCo source money precision and recorded losses.

Revision ID: 0012_preserve_source_money_precision
Revises: 0011_correlation_ids
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012_preserve_source_money_precision"
down_revision = "0011_correlation_ids"
branch_labels = None
depends_on = None

_MONEY_COLUMNS = (
    "original_unit_price",
    "gross_sales_amount",
    "discount_amount",
    "recorded_sales_amount",
    "recorded_profit_amount",
)


def upgrade() -> None:
    with op.batch_alter_table("product_snapshot") as batch:
        batch.alter_column(
            "listed_price", existing_type=sa.Numeric(precision=18, scale=2), type_=sa.Numeric(18, 4)
        )
    with op.batch_alter_table("order_detail_fact") as batch:
        for column in _MONEY_COLUMNS:
            batch.alter_column(
                column, existing_type=sa.Numeric(precision=18, scale=2), type_=sa.Numeric(18, 4)
            )


def downgrade() -> None:
    with op.batch_alter_table("order_detail_fact") as batch:
        for column in _MONEY_COLUMNS:
            batch.alter_column(
                column, existing_type=sa.Numeric(precision=18, scale=4), type_=sa.Numeric(18, 2)
            )
    with op.batch_alter_table("product_snapshot") as batch:
        batch.alter_column(
            "listed_price", existing_type=sa.Numeric(precision=18, scale=4), type_=sa.Numeric(18, 2)
        )
