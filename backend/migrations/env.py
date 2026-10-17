# =============================================================================
# QA Core 模块说明：backend/migrations/env.py
# 模块职责：声明 QA Core 数据库结构的可追踪升级或回退步骤。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""Alembic 环境：连接地址只从配置覆盖项或本机环境读取。"""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
# 原注册列表未包含新创作表；metadata 必须包含它们以支持迁移审计。
# from app import catalog_models, execution_records, external_models, import_models
from app import catalog_models, creative_models, execution_records, external_models, import_models  # noqa: F401
from app import account_history  # noqa: F401
from app.auth_bootstrap import metadata
from app.settings import load_dotenv
from sqlalchemy import engine_from_config, pool

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = metadata


def _database_url() -> str:
    load_dotenv()
    configured_url = config.get_main_option("sqlalchemy.url")
    return configured_url or os.getenv("QA_CORE_DATABASE_URL", "")


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    config.set_main_option("sqlalchemy.url", _database_url())
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
