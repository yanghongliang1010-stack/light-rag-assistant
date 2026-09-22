# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0032_knowledge_persisted_vector_index.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist publish-time knowledge chunks and local sparse TF-IDF vectors.

Revision ID: 0032_knowledge_persisted_vector_index
Revises: 0031_knowledge_base_chunking_config
Create Date: 2026-09-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0032_knowledge_persisted_vector_index"
down_revision = "0031_knowledge_base_chunking_config"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create immutable publication chunks and their local sparse vector metadata."""
    op.create_table(
        "knowledge_parent_chunk",
        sa.Column("knowledge_base_version_id", sa.Uuid(), nullable=False),
        sa.Column("parent_chunk_id", sa.String(length=256), nullable=False),
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column("block_position", sa.Integer(), nullable=False),
        sa.Column("parent_position", sa.Integer(), nullable=False),
        sa.Column("content_kind", sa.String(length=16), nullable=False),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["knowledge_base_version_id"],
            ["knowledge_base_version.knowledge_base_version_id"],
        ),
        sa.ForeignKeyConstraint(
            ["document_version_id"],
            ["knowledge_document_version.document_version_id"],
        ),
        sa.PrimaryKeyConstraint("knowledge_base_version_id", "parent_chunk_id"),
    )
    op.create_index(
        "ix_knowledge_parent_chunk_base_document",
        "knowledge_parent_chunk",
        ["knowledge_base_version_id", "document_version_id"],
    )
    op.create_table(
        "knowledge_child_chunk",
        sa.Column("knowledge_base_version_id", sa.Uuid(), nullable=False),
        sa.Column("child_chunk_id", sa.String(length=280), nullable=False),
        sa.Column("parent_chunk_id", sa.String(length=256), nullable=False),
        sa.Column("document_version_id", sa.Uuid(), nullable=False),
        sa.Column("child_position", sa.Integer(), nullable=False),
        sa.Column("content_kind", sa.String(length=16), nullable=False),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.Column("vector_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_version_id"],
            ["knowledge_document_version.document_version_id"],
        ),
        sa.ForeignKeyConstraint(
            ["knowledge_base_version_id", "parent_chunk_id"],
            [
                "knowledge_parent_chunk.knowledge_base_version_id",
                "knowledge_parent_chunk.parent_chunk_id",
            ],
            name="fk_knowledge_child_chunk_parent",
        ),
        sa.PrimaryKeyConstraint("knowledge_base_version_id", "child_chunk_id"),
    )
    op.create_index(
        "ix_knowledge_child_chunk_base_document",
        "knowledge_child_chunk",
        ["knowledge_base_version_id", "document_version_id"],
    )
    op.create_table(
        "knowledge_vector_index",
        sa.Column("knowledge_base_version_id", sa.Uuid(), nullable=False),
        sa.Column("vectorizer_contract_version", sa.String(length=64), nullable=False),
        sa.Column("document_count", sa.Integer(), nullable=False),
        sa.Column("document_frequency_json", sa.JSON(), nullable=False),
        sa.CheckConstraint("document_count > 0", name="ck_knowledge_vector_index_document_count"),
        sa.ForeignKeyConstraint(
            ["knowledge_base_version_id"],
            ["knowledge_base_version.knowledge_base_version_id"],
        ),
        sa.PrimaryKeyConstraint("knowledge_base_version_id"),
    )


def downgrade() -> None:
    """Remove only derived vectors and chunks; original versioned documents remain."""
    op.drop_table("knowledge_vector_index")
    op.drop_index("ix_knowledge_child_chunk_base_document", table_name="knowledge_child_chunk")
    op.drop_table("knowledge_child_chunk")
    op.drop_index("ix_knowledge_parent_chunk_base_document", table_name="knowledge_parent_chunk")
    op.drop_table("knowledge_parent_chunk")
