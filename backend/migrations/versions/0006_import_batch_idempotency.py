# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0006_import_batch_idempotency.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Add database-enforced import admission idempotency.

Revision ID: 0006_import_batch_idempotency
Revises: 0005_import_checkpoints
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_import_batch_idempotency"
down_revision = "0005_import_checkpoints"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("import_batch") as batch:
        batch.add_column(sa.Column("idempotency_key", sa.String(length=64), nullable=False))
        batch.create_unique_constraint("uq_import_batch_idempotency_key", ["idempotency_key"])


def downgrade() -> None:
    with op.batch_alter_table("import_batch") as batch:
        batch.drop_constraint("uq_import_batch_idempotency_key", type_="unique")
        batch.drop_column("idempotency_key")
