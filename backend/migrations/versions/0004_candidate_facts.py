# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0004_candidate_facts.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Create candidate data-version product and order fact tables.

Revision ID: 0004_candidate_facts
Revises: 0003_import_admission
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_candidate_facts"
down_revision = "0003_import_admission"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "data_version",
        sa.Column("data_version_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("version_key", sa.String(length=128), nullable=False),
        sa.Column("origin_batch_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("schema_version", sa.String(length=64), nullable=False),
        sa.Column("source_system", sa.String(length=64), nullable=False),
        sa.Column("session_mode", sa.String(length=32), nullable=False),
        sa.Column("data_date_start", sa.Date(), nullable=True),
        sa.Column("data_date_end", sa.Date(), nullable=True),
        sa.Column("source_exported_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("visibility_state", sa.String(length=16), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "visibility_state IN ('candidate', 'published', 'rejected', 'quarantined')",
            name="ck_data_version_visibility",
        ),
        sa.ForeignKeyConstraint(["origin_batch_id"], ["import_batch.batch_id"]),
        sa.PrimaryKeyConstraint("data_version_id"),
        sa.UniqueConstraint("origin_batch_id"),
        sa.UniqueConstraint("version_key"),
    )
    op.create_table(
        "product",
        sa.Column("product_key", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("source_system", sa.String(length=64), nullable=False),
        sa.Column("source_product_id", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("product_key"),
        sa.UniqueConstraint(
            "source_system", "source_product_id", name="uq_product_source_identity"
        ),
    )
    op.create_table(
        "product_snapshot",
        sa.Column("product_snapshot_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("data_version_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("product_key", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("product_name", sa.String(length=256), nullable=False),
        sa.Column("category_name", sa.String(length=128), nullable=False),
        sa.Column("listed_price", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("product_status", sa.String(length=64), nullable=False),
        sa.Column("department_name", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["data_version_id"], ["data_version.data_version_id"]),
        sa.ForeignKeyConstraint(["product_key"], ["product.product_key"]),
        sa.PrimaryKeyConstraint("product_snapshot_id"),
        sa.UniqueConstraint(
            "data_version_id", "product_key", name="uq_product_snapshot_version_product"
        ),
    )
    op.create_table(
        "order_detail_fact",
        sa.Column("order_detail_fact_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("data_version_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("source_order_detail_id", sa.String(length=128), nullable=False),
        sa.Column("source_order_id", sa.String(length=128), nullable=False),
        sa.Column("product_key", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("ordered_at_local", sa.DateTime(timezone=False), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("order_status", sa.String(length=64), nullable=False),
        sa.Column("is_formal_sales_status", sa.Boolean(), nullable=False),
        sa.Column("item_quantity", sa.Integer(), nullable=False),
        sa.Column("original_unit_price", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("gross_sales_amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("discount_amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("recorded_sales_amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("recorded_profit_amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["data_version_id"], ["data_version.data_version_id"]),
        sa.ForeignKeyConstraint(["product_key"], ["product.product_key"]),
        sa.PrimaryKeyConstraint("order_detail_fact_id"),
        sa.UniqueConstraint(
            "data_version_id", "source_order_detail_id", name="uq_order_fact_version_source_detail"
        ),
    )


def downgrade() -> None:
    op.drop_table("order_detail_fact")
    op.drop_table("product_snapshot")
    op.drop_table("product")
    op.drop_table("data_version")
