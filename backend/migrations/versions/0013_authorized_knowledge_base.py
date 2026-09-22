# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0013_authorized_knowledge_base.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Persist and publish authorized knowledge-base versions.

Revision ID: 0013_authorized_knowledge_base
Revises: 0012_preserve_source_money_precision
Create Date: 2026-08-25
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0013_authorized_knowledge_base"
down_revision = "0012_preserve_source_money_precision"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_document",
        sa.Column("knowledge_document_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("source_name", sa.String(length=256), nullable=False, unique=True),
        sa.Column("document_kind", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retired_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "document_kind IN ('PRODUCT_MATERIAL', 'POLICY', 'FAQ', 'SOP', 'METRIC_DEFINITION')",
            name="ck_knowledge_document_kind",
        ),
    )
    op.create_table(
        "knowledge_document_version",
        sa.Column("document_version_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column(
            "knowledge_document_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("knowledge_document.knowledge_document_id"),
            nullable=False,
        ),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("authorization_scope_ref", sa.String(length=128), nullable=False),
        sa.Column("authorization_state", sa.String(length=16), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_until", sa.DateTime(timezone=True)),
        sa.Column(
            "external_processing_allowed", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retired_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "authorization_state IN ('authorized', 'revoked')",
            name="ck_knowledge_document_version_authorization",
        ),
        sa.UniqueConstraint(
            "knowledge_document_id",
            "content_sha256",
            name="uq_knowledge_document_version_content",
        ),
    )
    op.create_table(
        "knowledge_base_version",
        sa.Column("knowledge_base_version_id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("version_key", sa.String(length=128), nullable=False, unique=True),
        sa.Column("retrieval_contract_version", sa.String(length=64), nullable=False),
        sa.Column("index_manifest_sha256", sa.String(length=64), nullable=False),
        sa.Column("visibility_state", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("retired_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "visibility_state IN ('candidate', 'published', 'rejected')",
            name="ck_knowledge_base_version_visibility",
        ),
        sa.CheckConstraint(
            "(visibility_state = 'published' AND published_at IS NOT NULL) "
            "OR (visibility_state != 'published' AND published_at IS NULL)",
            name="ck_knowledge_base_version_published_timestamp",
        ),
    )
    op.create_index(
        "uq_knowledge_base_version_one_current_published",
        "knowledge_base_version",
        ["visibility_state"],
        unique=True,
        postgresql_where=sa.text("visibility_state = 'published' AND retired_at IS NULL"),
        sqlite_where=sa.text("visibility_state = 'published' AND retired_at IS NULL"),
    )
    op.create_table(
        "knowledge_base_member",
        sa.Column(
            "knowledge_base_version_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("knowledge_base_version.knowledge_base_version_id"),
            primary_key=True,
        ),
        sa.Column(
            "document_version_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("knowledge_document_version.document_version_id"),
            primary_key=True,
        ),
        sa.Column("member_position", sa.SmallInteger(), nullable=False),
        sa.UniqueConstraint(
            "knowledge_base_version_id",
            "member_position",
            name="uq_knowledge_base_member_position",
        ),
    )


def downgrade() -> None:
    op.drop_table("knowledge_base_member")
    op.drop_index(
        "uq_knowledge_base_version_one_current_published", table_name="knowledge_base_version"
    )
    op.drop_table("knowledge_base_version")
    op.drop_table("knowledge_document_version")
    op.drop_table("knowledge_document")
