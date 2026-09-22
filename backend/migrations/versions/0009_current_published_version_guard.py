# =============================================================================
# QA Core 模块说明：backend/migrations/versions/0009_current_published_version_guard.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Guard current formal query versions from unfinished imports.

Revision ID: 0009_current_published_version_guard
Revises: 0008_import_quarantine_reports
Create Date: 2026-08-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_current_published_version_guard"
down_revision = "0008_import_quarantine_reports"
branch_labels = None
depends_on = None

_CURRENT_PUBLISHED_VERSION_PREDICATE = "visibility_state = 'published' AND retired_at IS NULL"
_PUBLISHED_TIMESTAMP_PREDICATE = (
    "(visibility_state = 'published' AND published_at IS NOT NULL) "
    "OR (visibility_state != 'published' AND published_at IS NULL)"
)


def upgrade() -> None:
    # Alembic 默认创建的版本列只有 VARCHAR(32)，但本迁移的 revision ID
    # 更长。必须在 Alembic 把当前行写成此 revision 前扩容，否则从旧备份
    # 升级会在版本表更新时失败。SQLite 不强制 VARCHAR 长度，且不支持该
    # ALTER COLUMN 语法，因此仅在正式 PostgreSQL 路径执行。
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column(
            "alembic_version",
            "version_num",
            existing_type=sa.String(length=32),
            type_=sa.String(length=64),
        )
    with op.batch_alter_table("data_version") as batch:
        batch.create_check_constraint(
            "ck_data_version_published_timestamp", _PUBLISHED_TIMESTAMP_PREDICATE
        )
    op.create_index(
        "uq_data_version_one_current_published_source",
        "data_version",
        ["source_system"],
        unique=True,
        postgresql_where=sa.text(_CURRENT_PUBLISHED_VERSION_PREDICATE),
        sqlite_where=sa.text(_CURRENT_PUBLISHED_VERSION_PREDICATE),
    )


def downgrade() -> None:
    op.drop_index("uq_data_version_one_current_published_source", table_name="data_version")
    with op.batch_alter_table("data_version") as batch:
        batch.drop_constraint("ck_data_version_published_timestamp", type_="check")
