# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0010_question_execution_versions.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist version evidence for each formal question execution.

Revision ID: 0010_question_execution_versions
Revises: 0009_current_published_version_guard
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010_question_execution_versions"
down_revision = "0009_current_published_version_guard"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "question_execution",
        sa.Column("execution_id", sa.String(length=36), nullable=False),
        sa.Column("route_decision", sa.String(length=32), nullable=False),
        sa.Column("outcome_code", sa.String(length=64), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column("data_version_id", sa.Uuid(as_uuid=False), nullable=True),
        sa.Column("knowledge_base_version_id", sa.String(length=36), nullable=True),
        sa.Column("metric_contract_version", sa.String(length=64), nullable=True),
        sa.Column("prompt_contract_version", sa.String(length=64), nullable=True),
        sa.Column("retrieval_contract_version", sa.String(length=64), nullable=True),
        sa.Column("model_runtime_ref", sa.String(length=128), nullable=True),
        sa.Column("model_runtime_mode", sa.String(length=32), nullable=False),
        sa.Column("answer_mode", sa.String(length=64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.CheckConstraint("latency_ms >= 0", name="ck_question_execution_latency_nonnegative"),
        sa.CheckConstraint(
            "model_runtime_mode IN ('NO_MODEL_POLICY', 'LOCAL_MODEL_APPROVED', "
            "'EXTERNAL_MODEL_APPROVED', 'TEMPLATE_ONLY')",
            name="ck_question_execution_model_mode",
        ),
        sa.ForeignKeyConstraint(["data_version_id"], ["data_version.data_version_id"]),
        sa.PrimaryKeyConstraint("execution_id"),
    )


def downgrade() -> None:
    op.drop_table("question_execution")
