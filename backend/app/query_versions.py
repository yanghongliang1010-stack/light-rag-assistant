# =============================================================================
# QA Core 模块说明：backend/app/query_versions.py
# 模块职责：提供 QA Core 后端 API、领域服务、数据访问或运行时能力。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""结构化查询只能解析已正式发布的数据版本。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.import_models import data_version


class PublishedDataVersionInvariantError(RuntimeError):
    """旧库或绕过迁移的写入破坏当前正式版本唯一性时抛出。"""


def resolve_current_published_data_version(
    engine: Engine, *, source_system: str
) -> dict[str, object] | None:
    """返回唯一的当前正式版本；候选、失败和退役版本永不作为查询输入。"""
    normalized_source_system = source_system.strip()
    if not normalized_source_system:
        raise ValueError("source_system 不能为空")
    with engine.connect() as connection:
        versions = (
            connection.execute(
                select(data_version)
                .where(
                    data_version.c.source_system == normalized_source_system,
                    data_version.c.visibility_state == "published",
                    data_version.c.published_at.is_not(None),
                    data_version.c.retired_at.is_(None),
                )
                .order_by(data_version.c.published_at.desc())
            )
            .mappings()
            .all()
        )
    if len(versions) > 1:
        raise PublishedDataVersionInvariantError("CURRENT_PUBLISHED_DATA_VERSION_NOT_UNIQUE")
    return dict(versions[0]) if versions else None
