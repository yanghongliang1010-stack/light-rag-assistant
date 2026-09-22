# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0031_knowledge_base_chunking_config.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist parent-child chunking settings with each knowledge-base version.

Revision ID: 0031_knowledge_base_chunking_config
Revises: 0030_knowledge_parent_child_multimodal_chunks
Create Date: 2026-09-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0031_knowledge_base_chunking_config"
down_revision = "0030_knowledge_parent_child_multimodal_chunks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add optional version-scoped settings; old versions retain the default profile."""
    op.add_column("knowledge_base_version", sa.Column("chunking_config_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    """Remove only optional settings; documents and published versions remain intact."""
    op.drop_column("knowledge_base_version", "chunking_config_json")
