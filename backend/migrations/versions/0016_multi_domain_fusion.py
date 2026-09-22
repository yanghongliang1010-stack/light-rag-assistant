# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0016_multi_domain_fusion.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Add multi-domain fact tables and definition domain columns.

Revision ID: 0016_multi_domain_fusion
Revises: 0015_agent_run_records
Create Date: 2026-09-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0016_multi_domain_fusion"
down_revision = "0015_agent_run_records"
branch_labels = None
depends_on = None

_DOMAIN_BACKFILL = "retail_ops"


def upgrade() -> None:
    with op.batch_alter_table("agent_definition") as batch:
        batch.add_column(sa.Column("domain", sa.String(length=32), nullable=True))
    with op.batch_alter_table("workflow_definition") as batch:
        batch.add_column(sa.Column("domain", sa.String(length=32), nullable=True))
    op.execute(
        f"UPDATE agent_definition SET domain = '{_DOMAIN_BACKFILL}' WHERE domain IS NULL"
    )
    op.execute(
        f"UPDATE workflow_definition SET domain = '{_DOMAIN_BACKFILL}' WHERE domain IS NULL"
    )
    with op.batch_alter_table("agent_definition") as batch:
        batch.alter_column(
            "domain", existing_type=sa.String(length=32), nullable=False
        )
    with op.batch_alter_table("workflow_definition") as batch:
        batch.alter_column(
            "domain", existing_type=sa.String(length=32), nullable=False
        )

    op.create_table(
        "expense_detail_fact",
        sa.Column("expense_detail_fact_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column(
            "data_version_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("data_version.data_version_id"),
            nullable=False,
        ),
        sa.Column("source_expense_id", sa.String(length=128), nullable=False),
        sa.Column("expense_category", sa.String(length=64), nullable=False),
        sa.Column("department_name", sa.String(length=128), nullable=False),
        sa.Column("expense_status", sa.String(length=64), nullable=False),
        sa.Column("is_formal_expense_status", sa.Boolean(), nullable=False),
        sa.Column("applied_at_local", sa.DateTime(timezone=False), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("recorded_expense_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "data_version_id", "source_expense_id", name="uq_expense_fact_version_source_id"
        ),
    )
    op.create_table(
        "lead_pipeline_fact",
        sa.Column("lead_pipeline_fact_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column(
            "data_version_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("data_version.data_version_id"),
            nullable=False,
        ),
        sa.Column("source_lead_id", sa.String(length=128), nullable=False),
        sa.Column("lead_stage", sa.String(length=64), nullable=False),
        sa.Column("source_channel", sa.String(length=64), nullable=False),
        sa.Column("owner_region", sa.String(length=64), nullable=False),
        sa.Column("lead_status", sa.String(length=64), nullable=False),
        sa.Column("is_formal_lead_status", sa.Boolean(), nullable=False),
        sa.Column("created_at_local", sa.DateTime(timezone=False), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("pipeline_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "data_version_id", "source_lead_id", name="uq_lead_fact_version_source_id"
        ),
    )
    op.create_table(
        "refund_detail_fact",
        sa.Column("refund_detail_fact_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column(
            "data_version_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("data_version.data_version_id"),
            nullable=False,
        ),
        sa.Column("source_refund_id", sa.String(length=128), nullable=False),
        sa.Column("source_order_id", sa.String(length=128), nullable=False),
        sa.Column("refund_status", sa.String(length=64), nullable=False),
        sa.Column("refund_reason_code", sa.String(length=64), nullable=False),
        sa.Column("applied_at_local", sa.DateTime(timezone=False), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("refund_amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "data_version_id", "source_refund_id", name="uq_refund_fact_version_source_id"
        ),
    )


def downgrade() -> None:
    op.drop_table("refund_detail_fact")
    op.drop_table("lead_pipeline_fact")
    op.drop_table("expense_detail_fact")
    with op.batch_alter_table("workflow_definition") as batch:
        batch.drop_column("domain")
    with op.batch_alter_table("agent_definition") as batch:
        batch.drop_column("domain")
