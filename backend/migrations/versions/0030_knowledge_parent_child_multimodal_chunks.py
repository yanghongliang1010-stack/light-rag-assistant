# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0030_knowledge_parent_child_multimodal_chunks.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist authorized multimodal content-block metadata for local parent-child retrieval.

Revision ID: 0030_knowledge_parent_child_multimodal_chunks
Revises: 0029_product_inventory_tool_registration
Create Date: 2026-09-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0030_knowledge_parent_child_multimodal_chunks"
down_revision = "0029_product_inventory_tool_registration"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add optional block metadata; existing pure-text versions remain readable."""
    op.add_column(
        "knowledge_document_version",
        sa.Column("content_blocks_json", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    """Remove only derived optional metadata; original content_text remains intact."""
    op.drop_column("knowledge_document_version", "content_blocks_json")
