# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0005_import_checkpoints.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Create import task checkpoint records.

Revision ID: 0005_import_checkpoints
Revises: 0004_candidate_facts
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005_import_checkpoints"
down_revision = "0004_candidate_facts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "import_task_checkpoint",
        sa.Column("checkpoint_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("task_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("checkpoint_key", sa.String(length=64), nullable=False),
        sa.Column("sequence_no", sa.SmallInteger(), nullable=False),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("handler_version", sa.String(length=64), nullable=False),
        sa.Column("summary_json", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["task_id"], ["import_task.task_id"]),
        sa.PrimaryKeyConstraint("checkpoint_id"),
        sa.UniqueConstraint("task_id", "checkpoint_key", name="uq_import_checkpoint_task_key"),
        sa.UniqueConstraint("task_id", "sequence_no", name="uq_import_checkpoint_task_sequence"),
    )


def downgrade() -> None:
    op.drop_table("import_task_checkpoint")
