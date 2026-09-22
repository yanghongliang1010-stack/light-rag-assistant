# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0033_knowledge_document_content_md5.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Add an indexed MD5 fingerprint for local knowledge-content deduplication.

Revision ID: 0033_knowledge_document_content_md5
Revises: 0032_knowledge_persisted_vector_index
Create Date: 2026-09-21
"""

from __future__ import annotations

import hashlib
import json

import sqlalchemy as sa
from alembic import op

revision = "0033_knowledge_document_content_md5"
down_revision = "0032_knowledge_persisted_vector_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Backfill a non-security MD5 fingerprint without changing existing document content."""
    op.add_column(
        "knowledge_document_version",
        sa.Column("content_md5", sa.String(length=32), nullable=True),
    )
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT document_version_id, content_text, content_blocks_json "
            "FROM knowledge_document_version"
        )
    ).mappings()
    for row in rows:
        fingerprint = _content_fingerprint(
            content_text=row["content_text"], content_blocks=row["content_blocks_json"]
        )
        bind.execute(
            sa.text(
                "UPDATE knowledge_document_version "
                "SET content_md5 = :content_md5 "
                "WHERE document_version_id = :document_version_id"
            ),
            {
                "content_md5": hashlib.md5(  # noqa: S324 -- non-security deduplication key.
                    fingerprint.encode("utf-8"), usedforsecurity=False
                ).hexdigest(),
                "document_version_id": row["document_version_id"],
            },
        )
    # SQLite 不支持直接 ALTER COLUMN；batch 也能在 PostgreSQL 保持同一合同。
    with op.batch_alter_table("knowledge_document_version") as batch_op:
        batch_op.alter_column(
            "content_md5",
            existing_type=sa.String(length=32),
            nullable=False,
        )
    op.create_index(
        "ix_knowledge_document_version_content_md5",
        "knowledge_document_version",
        ["content_md5"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_knowledge_document_version_content_md5", table_name="knowledge_document_version"
    )
    op.drop_column("knowledge_document_version", "content_md5")


def _content_fingerprint(*, content_text: object, content_blocks: object) -> str:
    """Match the application's normalized content representation for legacy rows."""
    blocks = content_blocks
    if isinstance(blocks, str):
        blocks = json.loads(blocks)
    if not isinstance(blocks, list):
        blocks = [
            {
                "kind": "text",
                "text": str(content_text).strip(),
                "title": None,
                "asset_ref": None,
            }
        ]
    return json.dumps(blocks, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
